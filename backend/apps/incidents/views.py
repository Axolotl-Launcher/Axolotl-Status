"""Incident management endpoints."""

from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status as http_status
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from api.errors import InvalidState
from apps.accounts.permissions import (
    AdminPermission,
    EditorPermission,
    ViewerPermission,
)
from apps.probes.models import Episode
from apps.statuspage.models import Component
from engine.notifications import enqueue_recipient_email

from .models import (
    AutoEscalationRule,
    Incident,
    IncidentComponent,
    IncidentEpisode,
    IncidentRole,
    IncidentTask,
    IncidentUpdate,
)
from .serializers import (
    AutoEscalationRuleSerializer,
    IncidentComponentsSerializer,
    IncidentEpisodeWriteSerializer,
    IncidentRoleWriteSerializer,
    IncidentSerializer,
    IncidentTaskSerializer,
    IncidentUpdateSerializer,
    PostmortemSerializer,
)


def _notify_subscribers(incident, message: str, dedupe_suffix: str) -> None:
    from apps.statuspage.models import Subscriber

    page_ids = incident.components.values_list("component__page_id", flat=True).distinct()
    if not page_ids:
        return
    subscribers = Subscriber.objects.filter(
        page_id__in=page_ids,
        confirmed_at__isnull=False,
        unsubscribed_at__isnull=True,
    )
    for subscriber in subscribers:
        enqueue_recipient_email(
            recipient=subscriber.email,
            event_type="incident.update",
            dedupe_key=f"{incident.id}:{dedupe_suffix}",
            payload={
                "subject": incident.title,
                "message": message,
                "incident_id": incident.id,
            },
        )


class IncidentViewSet(viewsets.ModelViewSet):
    queryset = Incident.objects.select_related("created_by").prefetch_related(
        "updates", "components__component", "episodes"
    )
    serializer_class = IncidentSerializer
    lookup_value_regex = r"\d+"
    permission_classes = [IsAuthenticated, ViewerPermission]

    def get_permissions(self):
        if self.action in {
            "list",
            "retrieve",
            "updates",
            "components",
            "episodes",
            "roles",
            "tasks",
        }:
            return [IsAuthenticated(), ViewerPermission()]
        return [IsAuthenticated(), EditorPermission()]

    def perform_create(self, serializer):
        incident = serializer.save(
            created_by=self.request.user,
            detected_at=serializer.validated_data.get("detected_at") or timezone.now(),
        )
        if incident.summary:
            IncidentUpdate.objects.create(
                incident=incident,
                stage=incident.stage,
                message=incident.summary,
                created_by=self.request.user,
            )

    @extend_schema(
        request=IncidentUpdateSerializer,
        responses=IncidentUpdateSerializer(many=True),
    )
    @action(detail=True, methods=["get", "post"])
    def updates(self, request, pk=None):
        incident = self.get_object()
        if request.method == "POST":
            serializer = IncidentUpdateSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            update = IncidentUpdate.objects.create(
                incident=incident,
                created_by=request.user,
                **serializer.validated_data,
            )
            if update.notify_subscribers and incident.is_public:
                _notify_subscribers(incident, update.message, f"update:{update.id}")
            new_stage = serializer.validated_data["stage"]
            incident.stage = new_stage
            update_fields = ["stage", "updated_at"]
            if new_stage == "resolved" and incident.resolved_at is None:
                incident.resolved_at = timezone.now()
                update_fields.append("resolved_at")
            elif new_stage != "resolved":
                incident.resolved_at = None
                update_fields.append("resolved_at")
            incident.save(update_fields=update_fields)
        return Response(
            IncidentUpdateSerializer(incident.updates.all().order_by("created_at"), many=True).data
        )

    @extend_schema(request=IncidentComponentsSerializer, responses=IncidentSerializer)
    @action(detail=True, methods=["put"])
    def components(self, request, pk=None):
        incident = self.get_object()
        serializer = IncidentComponentsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        incident.components.all().delete()
        for item in serializer.validated_data["components"]:
            component = get_object_or_404(Component, pk=item["component_id"])
            IncidentComponent.objects.create(
                incident=incident, component=component, status=item["status"]
            )
        incident.refresh_from_db()
        return Response(self.get_serializer(incident).data)

    @extend_schema(request=IncidentEpisodeWriteSerializer, responses=IncidentSerializer)
    @action(detail=True, methods=["post", "delete"])
    def episodes(self, request, pk=None):
        incident = self.get_object()
        if request.method == "DELETE":
            episode_id = request.query_params.get("episode_id")
            IncidentEpisode.objects.filter(incident=incident, episode_id=episode_id).delete()
            Episode.objects.filter(pk=episode_id, incident=incident).update(incident=None)
            return Response(status=http_status.HTTP_204_NO_CONTENT)

        serializer = IncidentEpisodeWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        episodes = [
            get_object_or_404(Episode.objects.select_related("probe"), pk=episode_id)
            for episode_id in serializer.validated_data["episode_ids"]
        ]
        if any(episode.probe.external for episode in episodes):
            raise InvalidState("Episodes of external probes cannot be linked to incidents.")
        for episode in episodes:
            IncidentEpisode.objects.get_or_create(incident=incident, episode=episode)
            episode.incident = incident
            episode.save(update_fields=["incident", "updated_at"])
        incident.refresh_from_db()
        return Response(self.get_serializer(incident).data)

    @extend_schema(request=IncidentRoleWriteSerializer, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["get", "post"])
    def roles(self, request, pk=None):
        incident = self.get_object()
        if request.method == "POST":
            serializer = IncidentRoleWriteSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            IncidentRole.objects.get_or_create(incident=incident, **serializer.validated_data)
        return Response(
            [{"user_id": role.user_id, "role": role.role} for role in incident.roles.all()]
        )

    @extend_schema(request=None, responses={204: None})
    @action(
        detail=True,
        methods=["delete"],
        url_path=r"roles/(?P<role_id>\d+)",
    )
    def remove_role(self, request, pk=None, role_id=None):
        incident = self.get_object()
        IncidentRole.objects.filter(incident=incident, pk=role_id).delete()
        return Response(status=http_status.HTTP_204_NO_CONTENT)

    @extend_schema(request=IncidentTaskSerializer, responses=IncidentTaskSerializer(many=True))
    @action(detail=True, methods=["get", "post"])
    def tasks(self, request, pk=None):
        incident = self.get_object()
        if request.method == "POST":
            serializer = IncidentTaskSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            IncidentTask.objects.create(incident=incident, **serializer.validated_data)
        return Response(IncidentTaskSerializer(incident.tasks.all(), many=True).data)

    @extend_schema(request=IncidentTaskSerializer, responses=IncidentTaskSerializer)
    @action(
        detail=True,
        methods=["patch", "delete"],
        url_path=r"tasks/(?P<task_id>\d+)",
    )
    def task_detail(self, request, pk=None, task_id=None):
        incident = self.get_object()
        task = get_object_or_404(IncidentTask, pk=task_id, incident=incident)
        if request.method == "DELETE":
            task.delete()
            return Response(status=http_status.HTTP_204_NO_CONTENT)
        serializer = IncidentTaskSerializer(task, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    @extend_schema(request=None, responses=IncidentSerializer)
    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None):
        incident = self.get_object()
        if not incident.is_public:
            incident.is_public = True
            incident.published_at = timezone.now()
            incident.save(update_fields=["is_public", "published_at", "updated_at"])
            IncidentUpdate.objects.create(
                incident=incident,
                stage=incident.stage,
                message=request.data.get("message", "Incident published."),
                created_by=request.user,
            )
            _notify_subscribers(
                incident,
                request.data.get("message", "Incident published."),
                f"published:{int(incident.published_at.timestamp())}",
            )
        return Response(self.get_serializer(incident).data)

    @extend_schema(request=None, responses=IncidentSerializer)
    @action(detail=True, methods=["post"])
    def resolve(self, request, pk=None):
        incident = self.get_object()
        if incident.resolved_at is None:
            incident.resolved_at = timezone.now()
            incident.stage = "resolved"
            incident.save(update_fields=["resolved_at", "stage", "updated_at"])
            IncidentUpdate.objects.create(
                incident=incident,
                stage="resolved",
                message=request.data.get("message", "Incident resolved."),
                created_by=request.user,
            )
        return Response(self.get_serializer(incident).data)

    @extend_schema(request=PostmortemSerializer, responses=IncidentSerializer)
    @action(detail=True, methods=["patch"])
    def postmortem(self, request, pk=None):
        incident = self.get_object()
        serializer = PostmortemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        incident.postmortem = serializer.validated_data["postmortem"]
        incident.save(update_fields=["postmortem", "updated_at"])
        return Response(self.get_serializer(incident).data)


class AutoEscalationRuleViewSet(viewsets.ModelViewSet):
    queryset = AutoEscalationRule.objects.all()
    serializer_class = AutoEscalationRuleSerializer
    permission_classes = [IsAuthenticated, AdminPermission]
    lookup_value_regex = r"\d+"
