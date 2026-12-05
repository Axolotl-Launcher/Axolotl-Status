"""Probe, episode, status bar and push ingestion endpoints."""

import difflib
import hashlib
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.db import connection
from django.db.models import Count, Prefetch, Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from api.errors import InvalidState
from apps.accounts.permissions import (
    AdminPermission,
    EditorPermission,
    ViewerPermission,
)
from apps.heartbeats.models import Heartbeat
from engine.availability import (
    availability_for_probes,
    heartbeat_availability,
    latency_series,
    resolve_window,
)
from engine.maintenance import is_in_maintenance
from engine.manual import set_manual_status
from engine.persist import record_beat
from engine.rdap import domain_expiry_days, domain_from_probe
from engine.state_machine import BeatOutcome

from .crypto import encrypt
from .enums import BlindSpotReason, EpisodeState, ProbeType, Status
from .models import (
    Artifact,
    BlindSpot,
    DomainExpiry,
    Episode,
    Maintenance,
    Probe,
    ProbeSecret,
    ScriptVersion,
    Tag,
    TestRun,
    WorkerHeartbeat,
)
from .serializers import (
    BulkActionSerializer,
    EpisodeSerializer,
    HealthResponseSerializer,
    HeartbeatPageSerializer,
    HeartbeatSerializer,
    MaintenanceSerializer,
    ManualStatusSerializer,
    ProbeSecretSerializer,
    ProbeSecretWriteSerializer,
    ProbeSerializer,
    PushIngestResponseSerializer,
    PushTokenRotatedSerializer,
    ScriptVersionCreateSerializer,
    ScriptVersionSerializer,
    StatusCountsSerializer,
    TagSerializer,
)
from .tokens import generate_push_token, hash_push_token

_STATUS_BY_NAME = {label: value for value, label in Status.choices}
_ORDERING_FIELDS = {"name", "status", "last_heartbeat_at", "created_at", "updated_at"}
_PUSH_PARAMETERS = [
    OpenApiParameter(
        "msg",
        OpenApiTypes.STR,
        OpenApiParameter.QUERY,
        description="Human readable status message.",
    ),
    OpenApiParameter(
        "ping",
        OpenApiTypes.FLOAT,
        OpenApiParameter.QUERY,
        description="Reported latency in milliseconds.",
    ),
    OpenApiParameter(
        "status",
        OpenApiTypes.STR,
        OpenApiParameter.QUERY,
        description='Any value other than "up" is treated as down.',
    ),
]


def _bool_param(request, name: str) -> bool | None:
    raw = request.query_params.get(name)
    if raw is None:
        return None
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _datetime_param(request, name: str):
    raw = request.query_params.get(name)
    if not raw:
        return None
    parsed = parse_datetime(raw)
    if parsed is None:
        raise ValidationError({name: ["Must be an ISO 8601 datetime."]})
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, timezone.utc)
    return parsed


class ProbeViewSet(viewsets.ModelViewSet):
    serializer_class = ProbeSerializer
    lookup_value_regex = r"\d+"

    _READ_ACTIONS = {
        "list",
        "retrieve",
        "heartbeats",
        "secrets",
        "certificates",
        "availability",
        "latency",
        "script_versions",
        "script_version_detail",
        "script_version_diff",
        "artifacts",
        "test_run_status",
    }
    _ADMIN_ACTIONS = {"create_script_version", "rollback_script_version"}

    def get_permissions(self):
        if self.action in self._ADMIN_ACTIONS:
            return [IsAuthenticated(), AdminPermission()]
        if self.action in self._READ_ACTIONS:
            return [IsAuthenticated(), ViewerPermission()]
        return [IsAuthenticated(), EditorPermission()]

    def get_queryset(self):
        queryset = Probe.objects.prefetch_related(
            "tags",
            Prefetch(
                "episodes",
                queryset=Episode.objects.filter(state=EpisodeState.OPEN),
                to_attr="open_episodes",
            ),
        )

        if not _bool_param(self.request, "include_archived"):
            queryset = queryset.filter(archived_at__isnull=True)

        status_name = self.request.query_params.get("status")
        if status_name:
            if status_name not in _STATUS_BY_NAME:
                raise ValidationError({"status": ["Unknown status filter."]})
            queryset = queryset.filter(status=_STATUS_BY_NAME[status_name])

        probe_type = self.request.query_params.get("type")
        if probe_type:
            if probe_type not in ProbeType.values:
                raise ValidationError({"type": ["Unknown probe type."]})
            queryset = queryset.filter(type=probe_type)

        tag = self.request.query_params.get("tag")
        if tag:
            queryset = queryset.filter(tags__name=tag)

        paused = _bool_param(self.request, "paused")
        if paused is not None:
            queryset = queryset.filter(paused=paused)

        search = self.request.query_params.get("q")
        if search:
            queryset = queryset.filter(name__icontains=search)

        ordering = self.request.query_params.get("ordering")
        if ordering:
            field = ordering.removeprefix("-")
            if field not in _ORDERING_FIELDS:
                raise ValidationError({"ordering": ["Unsupported ordering field."]})
            queryset = queryset.order_by(ordering, "id")
        return queryset

    def perform_create(self, serializer):
        probe = serializer.save(created_by=self.request.user)
        if probe.type == ProbeType.PUSH and not probe.push_token_hash:
            self._issue_push_token(probe)

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        if page is None:
            return super().list(request, *args, **kwargs)
        now = timezone.now()
        context = self.get_serializer_context()
        context["availability"] = availability_for_probes(
            [probe.id for probe in page], now - timedelta(hours=24), now
        )
        serializer = self.get_serializer(page, many=True, context=context)
        return self.get_paginated_response(serializer.data)

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        now = timezone.now()
        context = self.get_serializer_context()
        context["availability"] = availability_for_probes(
            [instance.id], now - timedelta(hours=24), now
        )
        return Response(self.get_serializer(instance, context=context).data)

    def perform_update(self, serializer):
        probe = serializer.save()
        if probe.type == ProbeType.PUSH and not probe.push_token_hash:
            self._issue_push_token(probe)

    def perform_destroy(self, instance):
        now = timezone.now()
        instance.archived_at = now
        instance.paused = True
        instance.save(update_fields=["archived_at", "paused", "updated_at"])
        BlindSpot.objects.filter(probe=instance, ended_at__isnull=True).update(
            ended_at=now, reason=BlindSpotReason.ARCHIVED
        )

    @staticmethod
    def _issue_push_token(probe: Probe) -> None:
        plaintext, digest, prefix = generate_push_token()
        probe.push_token_hash = digest
        probe.push_token_prefix = prefix
        probe.push_token_rotated_at = timezone.now()
        probe.save(
            update_fields=[
                "push_token_hash",
                "push_token_prefix",
                "push_token_rotated_at",
                "updated_at",
            ]
        )
        probe._plaintext_push_token = plaintext

    @extend_schema(responses=ScriptVersionSerializer(many=True))
    @action(detail=True, methods=["get"], url_path="script-versions")
    def script_versions(self, request, pk=None):
        probe = self.get_object()
        versions = probe.script_versions.order_by("-version")
        return Response(ScriptVersionSerializer(versions, many=True).data)

    # Same URL as script_versions: a second @action with an identical url_path
    # registers a duplicate route that is never reached (GET then answers 405).
    @extend_schema(
        request=ScriptVersionCreateSerializer,
        responses={201: ScriptVersionSerializer},
    )
    @script_versions.mapping.post
    def create_script_version(self, request, pk=None):
        probe = self.get_object()
        if probe.type != ProbeType.PYTHON:
            raise ValidationError({"type": ["Only Python probes own script versions."]})
        serializer = ScriptVersionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        last_version = (
            probe.script_versions.order_by("-version").values_list("version", flat=True).first()
            or 0
        )
        version = ScriptVersion.objects.create(
            probe=probe,
            version=last_version + 1,
            source=data["source"],
            requirements=data["requirements"],
            sha256=hashlib.sha256(data["source"].encode()).hexdigest(),
            note=data["note"],
            timeout_seconds=data["timeout_seconds"],
            cpu_limit=data["cpu_limit"],
            memory_limit_mb=data["memory_limit_mb"],
            created_by=request.user,
        )
        probe.current_script_version = version.version
        probe.save(update_fields=["current_script_version", "updated_at"])
        return Response(ScriptVersionSerializer(version).data, status=status.HTTP_201_CREATED)

    @extend_schema(responses=ScriptVersionSerializer)
    @action(
        detail=True,
        methods=["get"],
        url_path=r"script-versions/(?P<version>\d+)",
    )
    def script_version_detail(self, request, pk=None, version=None):
        probe = self.get_object()
        instance = get_object_or_404(ScriptVersion, probe=probe, version=int(version))
        return Response(ScriptVersionSerializer(instance).data)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["get"], url_path="script-versions/diff")
    def script_version_diff(self, request, pk=None):
        probe = self.get_object()
        from_version = request.query_params.get("from")
        to_version = request.query_params.get("to")
        if not from_version or not to_version:
            raise ValidationError({"detail": ["from and to are required."]})
        source = {
            item.version: item.source
            for item in probe.script_versions.filter(version__in=[from_version, to_version])
        }
        try:
            left = source[int(from_version)]
            right = source[int(to_version)]
        except (KeyError, ValueError) as exc:
            raise NotFound("Script version not found.") from exc
        diff = difflib.unified_diff(
            left.splitlines(keepends=True),
            right.splitlines(keepends=True),
            fromfile=f"v{from_version}",
            tofile=f"v{to_version}",
        )
        return Response({"from": int(from_version), "to": int(to_version), "diff": "".join(diff)})

    @extend_schema(request=None, responses=ProbeSerializer)
    @action(
        detail=True,
        methods=["post"],
        url_path=r"script-versions/(?P<version>\d+)/rollback",
    )
    def rollback_script_version(self, request, pk=None, version=None):
        probe = self.get_object()
        instance = get_object_or_404(ScriptVersion, probe=probe, version=int(version))
        probe.current_script_version = instance.version
        probe.save(update_fields=["current_script_version", "updated_at"])
        return Response(self.get_serializer(probe).data)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["get"])
    def artifacts(self, request, pk=None):
        probe = self.get_object()
        rows = probe.artifacts.filter(deleted_at__isnull=True).order_by("-created_at")[:100]
        return Response(
            [
                {
                    "id": artifact.id,
                    "path": artifact.path,
                    "sha256": artifact.sha256,
                    "size": artifact.size,
                    "content_type": artifact.content_type,
                    "kind": artifact.kind,
                    "created_at": artifact.created_at,
                    "expires_at": artifact.expires_at,
                }
                for artifact in rows
            ]
        )

    @extend_schema(request=None, responses=ProbeSerializer)
    @action(detail=True, methods=["post"])
    def pause(self, request, pk=None):
        probe = self.get_object()
        if not probe.paused:
            probe.paused = True
            probe.save(update_fields=["paused", "updated_at"])
            BlindSpot.objects.get_or_create(
                probe=probe,
                ended_at__isnull=True,
                defaults={"started_at": timezone.now(), "reason": BlindSpotReason.PAUSED},
            )
        return Response(self.get_serializer(probe).data)

    @extend_schema(request=None, responses=ProbeSerializer)
    @action(detail=True, methods=["post"])
    def resume(self, request, pk=None):
        probe = self.get_object()
        if probe.paused:
            probe.paused = False
            probe.save(update_fields=["paused", "updated_at"])
            BlindSpot.objects.filter(
                probe=probe, ended_at__isnull=True, reason=BlindSpotReason.PAUSED
            ).update(ended_at=timezone.now())
        return Response(self.get_serializer(probe).data)

    @extend_schema(responses=HeartbeatPageSerializer)
    @action(detail=True, methods=["get"])
    def heartbeats(self, request, pk=None):
        from api.pagination import HeartbeatCursorPagination

        probe = self.get_object()
        queryset = Heartbeat.objects.filter(probe_id=probe.id)

        status_name = request.query_params.get("status")
        if status_name:
            if status_name not in _STATUS_BY_NAME:
                raise ValidationError({"status": ["Unknown status filter."]})
            queryset = queryset.filter(status=_STATUS_BY_NAME[status_name])

        important = _bool_param(request, "important")
        if important is not None:
            queryset = queryset.filter(important=important)

        start = _datetime_param(request, "from")
        if start:
            queryset = queryset.filter(checked_at__gte=start)
        end = _datetime_param(request, "to")
        if end:
            queryset = queryset.filter(checked_at__lt=end)

        paginator = HeartbeatCursorPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        serializer = HeartbeatSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)

    @extend_schema(responses=ProbeSecretSerializer(many=True))
    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["get"])
    def availability(self, request, pk=None):
        probe = self.get_object()
        window = request.query_params.get("window", "24h")
        try:
            start, end = resolve_window(window)
        except ValueError as exc:
            raise ValidationError({"window": [str(exc)]}) from exc
        return Response(
            {
                "window": window,
                "from": start,
                "to": end,
                "episode_duration": availability_for_probes([probe.id], start, end)[probe.id],
                "heartbeat_count": heartbeat_availability(probe.id, start, end),
            }
        )

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["get"])
    def latency(self, request, pk=None):
        probe = self.get_object()
        granularity = request.query_params.get("granularity", "hour")
        if granularity not in {"minute", "hour", "day"}:
            raise ValidationError({"granularity": ["Must be one of minute, hour or day."]})
        now = timezone.now()
        start = _datetime_param(request, "from") or now - timedelta(hours=24)
        end = _datetime_param(request, "to") or now
        return Response(
            {
                "granularity": granularity,
                "from": start,
                "to": end,
                "buckets": latency_series(probe.id, granularity, start, end),
            }
        )

    @extend_schema(request=ManualStatusSerializer, responses=ProbeSerializer)
    @action(detail=True, methods=["post"], url_path="manual-status")
    def manual_status(self, request, pk=None):
        probe = self.get_object()
        if probe.type != ProbeType.MANUAL:
            raise ValidationError({"type": ["Only manual probes accept a manual status."]})
        serializer = ManualStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        status_map = {
            "up": Status.UP,
            "down": Status.DOWN,
            "pending": Status.PENDING,
        }
        set_manual_status(
            probe.id,
            status_map[serializer.validated_data["status"]],
            serializer.validated_data.get("note", ""),
        )
        probe.refresh_from_db()
        return Response(self.get_serializer(probe).data)

    @extend_schema(request=BulkActionSerializer, responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["post"])
    def bulk(self, request):
        serializer = BulkActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        action_name = serializer.validated_data["action"]
        ids = serializer.validated_data["ids"]
        probes = Probe.objects.filter(pk__in=ids, archived_at__isnull=True)
        now = timezone.now()
        updated = 0
        for probe in probes:
            if action_name == "pause" and not probe.paused:
                probe.paused = True
                probe.save(update_fields=["paused", "updated_at"])
                BlindSpot.objects.get_or_create(
                    probe=probe,
                    ended_at__isnull=True,
                    defaults={"started_at": now, "reason": BlindSpotReason.PAUSED},
                )
                updated += 1
            elif action_name == "resume" and probe.paused:
                probe.paused = False
                probe.save(update_fields=["paused", "updated_at"])
                BlindSpot.objects.filter(
                    probe=probe, ended_at__isnull=True, reason=BlindSpotReason.PAUSED
                ).update(ended_at=now)
                updated += 1
            elif action_name == "archive":
                probe.archived_at = now
                probe.paused = True
                probe.save(update_fields=["archived_at", "paused", "updated_at"])
                BlindSpot.objects.filter(probe=probe, ended_at__isnull=True).update(
                    ended_at=now, reason=BlindSpotReason.ARCHIVED
                )
                updated += 1
        return Response({"updated": updated})

    @extend_schema(request=None, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"], url_path="test-run")
    def create_test_run(self, request, pk=None):
        probe = self.get_object()
        run = TestRun.objects.create(probe=probe, created_by=request.user)
        return Response(
            {"request_id": run.id, "status": run.status},
            status=status.HTTP_202_ACCEPTED,
        )

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(
        detail=True,
        methods=["get"],
        url_path=r"test-run/(?P<request_id>\d+)",
    )
    def test_run_status(self, request, pk=None, request_id=None):
        probe = self.get_object()
        run = get_object_or_404(TestRun, pk=request_id, probe=probe)
        return Response(
            {
                "request_id": run.id,
                "status": run.status,
                "result": run.result,
                "finished_at": run.finished_at,
            }
        )

    @action(detail=True, methods=["get"])
    def secrets(self, request, pk=None):
        probe = self.get_object()
        return Response(
            [
                {
                    "key": secret.key,
                    "has_value": True,
                    "rotated_at": secret.rotated_at,
                }
                for secret in probe.secrets.all()
            ]
        )

    @extend_schema(request=ProbeSecretWriteSerializer, responses={204: None})
    @action(
        detail=True,
        methods=["put"],
        url_path=r"secrets/(?P<key>[a-z0-9_]+)",
    )
    def set_secret(self, request, pk=None, key=None):
        probe = self.get_object()
        value = request.data.get("value")
        if not isinstance(value, str) or not value:
            raise ValidationError({"value": ["A non-empty string is required."]})
        ProbeSecret.objects.update_or_create(
            probe=probe,
            key=key,
            defaults={"ciphertext": encrypt(value)},
        )
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(request=None, responses={204: None})
    @set_secret.mapping.delete
    def delete_secret(self, request, pk=None, key=None):
        probe = self.get_object()
        ProbeSecret.objects.filter(probe=probe, key=key).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(request=None, responses=PushTokenRotatedSerializer)
    @action(detail=True, methods=["post"], url_path="push-token/rotate")
    def rotate_push_token(self, request, pk=None):
        probe = self.get_object()
        if probe.type != ProbeType.PUSH:
            raise ValidationError({"type": ["Only push probes own a push token."]})
        self._issue_push_token(probe)
        return Response(
            {
                "push_token": probe._plaintext_push_token,
                "push_token_prefix": probe.push_token_prefix,
                "rotated_at": probe.push_token_rotated_at,
            }
        )

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["get"])
    def certificates(self, request, pk=None):
        probe = self.get_object()
        heartbeat = (
            Heartbeat.objects.filter(probe_id=probe.id, payload__has_key="days_left")
            .order_by("-checked_at")
            .first()
        )
        domain = domain_from_probe(probe)
        domain_payload = None
        if domain:
            record = DomainExpiry.objects.filter(domain=domain).first()
            domain_payload = {
                "domain": domain,
                "expires_at": record.expires_at if record else None,
                "days_left": domain_expiry_days(probe),
                "checked_at": record.checked_at if record else None,
                "error": record.error if record else "",
            }

        certificates = []
        if heartbeat is not None:
            payload = heartbeat.payload or {}
            certificates.append(
                {
                    "subject": payload.get("subject"),
                    "issuer": payload.get("issuer"),
                    "not_after": payload.get("not_after"),
                    "days_left": payload.get("days_left"),
                    "checked_at": heartbeat.checked_at,
                }
            )
        return Response({"certificates": certificates, "domain": domain_payload})


class EpisodeViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = EpisodeSerializer
    permission_classes = [IsAuthenticated, ViewerPermission]
    lookup_value_regex = r"\d+"

    def get_queryset(self):
        queryset = Episode.objects.select_related("probe", "human_confirmed_by")

        state_param = self.request.query_params.get("state")
        if state_param:
            if state_param not in EpisodeState.values:
                raise ValidationError({"state": ["Unknown episode state."]})
            queryset = queryset.filter(state=state_param)

        probe_id = self.request.query_params.get("probe_id")
        if probe_id:
            if not probe_id.isdigit():
                raise ValidationError({"probe_id": ["Must be an integer."]})
            queryset = queryset.filter(probe_id=int(probe_id))

        unconfirmed = _bool_param(self.request, "unconfirmed")
        awaiting_triage = {
            "state": EpisodeState.OPEN,
            "human_confirmed_at__isnull": True,
            "probe__external": False,
        }
        if unconfirmed is True:
            queryset = queryset.filter(**awaiting_triage)
        elif unconfirmed is False:
            queryset = queryset.exclude(**awaiting_triage)

        flapping = _bool_param(self.request, "flapping")
        if flapping is not None:
            queryset = queryset.filter(flapping=flapping)

        start = _datetime_param(self.request, "from")
        if start:
            queryset = queryset.filter(started_at__gte=start)
        end = _datetime_param(self.request, "to")
        if end:
            queryset = queryset.filter(started_at__lt=end)
        return queryset

    @extend_schema(request=None, responses=EpisodeSerializer)
    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticated, EditorPermission],
    )
    def confirm(self, request, pk=None):
        episode = self.get_object()
        if episode.state != EpisodeState.OPEN:
            raise ValidationError({"state": ["Only open episodes can be confirmed."]})
        if episode.human_confirmed_at is None:
            episode.human_confirmed_at = timezone.now()
            episode.human_confirmed_by = request.user
            episode.save(update_fields=["human_confirmed_at", "human_confirmed_by", "updated_at"])
        return Response(self.get_serializer(episode).data)

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticated, EditorPermission],
    )
    def escalate(self, request, pk=None):
        from apps.incidents.models import (
            Incident,
            IncidentComponent,
            IncidentEpisode,
            Severity,
        )
        from apps.incidents.serializers import IncidentSerializer
        from apps.statuspage.models import Component

        episode = self.get_object()
        if episode.probe.external:
            raise InvalidState("External probes are not our incidents and cannot be escalated.")
        incident_id = request.data.get("incident_id")
        if incident_id:
            incident = get_object_or_404(Incident, pk=incident_id)
        else:
            severity = request.data.get("severity", Severity.MEDIUM)
            if severity not in Severity.values:
                raise ValidationError({"severity": ["Unknown severity."]})
            incident = Incident.objects.create(
                title=request.data.get("title") or f"{episode.probe.name} is failing",
                summary=request.data.get("summary", ""),
                severity=severity,
                started_at=episode.started_at,
                detected_at=episode.state_changed_at,
                created_by=request.user,
            )

        IncidentEpisode.objects.get_or_create(incident=incident, episode=episode)
        episode.incident = incident
        episode.save(update_fields=["incident", "updated_at"])

        component_ids = request.data.get("component_ids") or []
        status_value = request.data.get("component_status", "degraded_performance")
        for component_id in component_ids:
            component = get_object_or_404(Component, pk=component_id)
            IncidentComponent.objects.update_or_create(
                incident=incident,
                component=component,
                defaults={"status": status_value},
            )
        return Response(IncidentSerializer(incident).data)


class TagViewSet(viewsets.ModelViewSet):
    queryset = Tag.objects.all()
    serializer_class = TagSerializer
    permission_classes = [IsAuthenticated, ViewerPermission]
    lookup_value_regex = r"\d+"

    def get_permissions(self):
        if self.action in {"list", "retrieve"}:
            return [IsAuthenticated(), ViewerPermission()]
        return [IsAuthenticated(), EditorPermission()]


class MaintenanceViewSet(viewsets.ModelViewSet):
    queryset = Maintenance.objects.prefetch_related("probes")
    serializer_class = MaintenanceSerializer
    permission_classes = [IsAuthenticated, ViewerPermission]
    lookup_value_regex = r"\d+"

    def get_permissions(self):
        if self.action in {"list", "retrieve", "active"}:
            return [IsAuthenticated(), ViewerPermission()]
        return [IsAuthenticated(), EditorPermission()]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"])
    def active(self, request):
        now = timezone.now()
        items = []
        for maintenance in Maintenance.objects.filter(active=True).prefetch_related("probes"):
            if is_in_maintenance(maintenance, now):
                items.append(
                    {
                        "id": maintenance.id,
                        "name": maintenance.name,
                        "strategy": maintenance.strategy,
                        "start_at": maintenance.start_at,
                        "end_at": maintenance.end_at,
                        "probes": [probe.id for probe in maintenance.probes.all()],
                    }
                )
        return Response({"generated_at": now, "maintenances": items})


class StatusBarView(APIView):
    permission_classes = [IsAuthenticated, ViewerPermission]

    @extend_schema(responses=StatusCountsSerializer)
    def get(self, request):
        now = timezone.now()
        active = Probe.objects.filter(archived_at__isnull=True)
        counts = active.aggregate(
            # External (third-party) failures are "not our fault": counted separately.
            failing=Count("id", filter=Q(status=Status.DOWN, external=False)),
            external_failing=Count("id", filter=Q(status=Status.DOWN, external=True)),
            pending=Count("id", filter=Q(status=Status.PENDING)),
            maintenance=Count("id", filter=Q(status=Status.MAINTENANCE)),
        )

        unconfirmed = Episode.objects.filter(
            state=EpisodeState.OPEN,
            human_confirmed_at__isnull=True,
            probe__archived_at__isnull=True,
            probe__external=False,
        ).count()
        flapping = Episode.objects.filter(
            state=EpisodeState.OPEN,
            flapping=True,
            probe__archived_at__isnull=True,
        ).count()
        blind = (
            BlindSpot.objects.filter(ended_at__isnull=True, probe__archived_at__isnull=True)
            .values("probe_id")
            .distinct()
            .count()
        )
        from apps.incidents.models import Incident

        open_incidents = Incident.objects.filter(resolved_at__isnull=True).count()

        node = (
            WorkerHeartbeat.objects.filter(node__startswith="probe_worker")
            .order_by("-last_seen_at")
            .first()
        )
        if node is None:
            node_status = "down"
        elif (now - node.last_seen_at) <= timedelta(seconds=45):
            node_status = "healthy"
        else:
            node_status = "down"

        failures = list(
            active.filter(status__in=[Status.DOWN, Status.PENDING])
            .order_by("-last_status_change_at")[:10]
            .prefetch_related(
                Prefetch(
                    "episodes",
                    queryset=Episode.objects.filter(state=EpisodeState.OPEN),
                    to_attr="open_episodes",
                )
            )
        )
        top_failures = []
        for probe in failures:
            episode = probe.open_episodes[0] if probe.open_episodes else None
            top_failures.append(
                {
                    "probe_id": probe.id,
                    "name": probe.name,
                    "status": probe.get_status_display(),
                    "error_class": episode.cause_error_class if episode else "none",
                    "since": episode.started_at if episode else probe.last_status_change_at,
                    "episode_id": episode.id if episode else None,
                    "unconfirmed": (
                        episode.human_confirmed_at is None and not probe.external
                        if episode
                        else False
                    ),
                    "flapping": episode.flapping if episode else False,
                    "external": probe.external,
                }
            )

        return Response(
            {
                "generated_at": now,
                "stale": False,
                "failing_probes": counts["failing"],
                "external_failing_probes": counts["external_failing"],
                "pending_probes": counts["pending"],
                "unconfirmed_episodes": unconfirmed,
                "open_incidents": open_incidents,
                "flapping_episodes": flapping,
                "blind_probes": blind,
                "maintenance_probes": counts["maintenance"],
                "node": {
                    "status": node_status,
                    "last_seen_at": node.last_seen_at if node else None,
                    "running_count": node.running_count if node else 0,
                    "queue_depth": node.queue_depth if node else 0,
                    "python_running": node.python_running if node else 0,
                    "skipped_total": node.skipped_total if node else 0,
                    "clock_skew_ms": node.clock_skew_ms if node else 0,
                },
                "top_failures": top_failures,
            }
        )


class HealthView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=HealthResponseSerializer)
    def get(self, request):
        now = timezone.now()
        database_ok = True
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
        except Exception:  # health checks must never raise
            database_ok = False

        node = (
            WorkerHeartbeat.objects.filter(node__startswith="probe_worker")
            .order_by("-last_seen_at")
            .first()
        )
        worker_ok = node is not None and (now - node.last_seen_at) <= timedelta(seconds=45)

        return Response(
            {
                "status": "ok" if database_ok and worker_ok else "degraded",
                "database": database_ok,
                "worker": {
                    "healthy": worker_ok,
                    "last_seen_at": node.last_seen_at if node else None,
                },
                "generated_at": now,
            }
        )


class ArtifactDownloadView(APIView):
    permission_classes = [IsAuthenticated, ViewerPermission]

    @extend_schema(responses={(200, "application/octet-stream"): OpenApiTypes.BINARY})
    def get(self, request, pk: int):
        artifact = get_object_or_404(Artifact, pk=pk, deleted_at__isnull=True)
        base = Path(settings.AXOLOTL["DATA_DIR"]).resolve()
        target = (base / artifact.path).resolve()
        if base not in target.parents or not target.is_file():
            raise NotFound("Artifact file is missing.")
        return FileResponse(
            open(target, "rb"),
            as_attachment=True,
            filename=target.name,
            content_type=artifact.content_type,
        )


class PushIngestView(APIView):
    """Public push endpoint. Any status other than ``up`` is treated as down."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "push"

    @extend_schema(
        parameters=_PUSH_PARAMETERS,
        request=None,
        responses=PushIngestResponseSerializer,
    )
    def get(self, request, token: str):
        return self._ingest(request, token)

    @extend_schema(
        parameters=_PUSH_PARAMETERS,
        request=None,
        responses=PushIngestResponseSerializer,
    )
    def post(self, request, token: str):
        return self._ingest(request, token)

    def _ingest(self, request, token: str):
        probe = Probe.objects.filter(
            push_token_hash=hash_push_token(token),
            type=ProbeType.PUSH,
            archived_at__isnull=True,
            paused=False,
        ).first()
        if probe is None:
            raise NotFound("Unknown push token.")

        now = timezone.now()
        second_start = now.replace(microsecond=0)
        if Heartbeat.objects.filter(
            probe_id=probe.id,
            checked_at__gte=second_start,
            checked_at__lt=second_start + timedelta(seconds=1),
        ).exists():
            return Response({"ok": True, "duplicate": True})

        status_param = request.query_params.get("status", "up")
        ok = status_param == "up"

        latency_ms = None
        ping_raw = request.query_params.get("ping")
        if ping_raw not in (None, ""):
            try:
                latency_ms = round(float(ping_raw))
            except (TypeError, ValueError) as exc:
                raise ValidationError({"ping": ["Must be numeric."]}) from exc
            if latency_ms < 0:
                raise ValidationError({"ping": ["Must be non-negative."]})

        msg = request.query_params.get("msg", "OK")[:1000]
        duration = None
        if probe.last_heartbeat_at is not None:
            duration = max(0, int((now - probe.last_heartbeat_at).total_seconds()))

        heartbeat = record_beat(
            probe.id,
            BeatOutcome(checked_at=now, ok=ok, error_class="none"),
            probe_node=probe.probe_node,
            msg=msg,
            latency_ms=latency_ms,
            payload={"source": "push"},
            duration=duration,
        )
        return Response({"ok": True, "heartbeat_id": heartbeat.id})
