"""Status page management and public endpoints."""

import logging
from datetime import datetime, timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.mail import send_mail
from django.db import IntegrityError
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status as http_status
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from api.errors import InvalidState
from apps.accounts.permissions import EditorPermission, ViewerPermission
from engine.statuspage import (
    build_page_payload,
    daily_bars,
    read_snapshot_file,
)

from .models import (
    Component,
    ComponentStatusHistory,
    Page,
    PageACL,
    Snapshot,
    Subscriber,
)
from .serializers import (
    AclSerializer,
    ComponentSerializer,
    ComponentStatusHistorySerializer,
    ManualComponentStatusSerializer,
    PageSerializer,
    ProbeIdsSerializer,
    SubscriberSerializer,
    SubscribeSerializer,
)

logger = logging.getLogger(__name__)

CONFIRM_SALT = "statuspage.subscribe.confirm"
UNSUBSCRIBE_SALT = "statuspage.subscribe.unsubscribe"


class StatusPageViewSet(viewsets.ModelViewSet):
    queryset = Page.objects.all()
    serializer_class = PageSerializer
    permission_classes = [IsAuthenticated, ViewerPermission]
    lookup_value_regex = r"\d+"

    def get_permissions(self):
        if self.action in {"list", "retrieve", "snapshot", "acl", "subscribers"}:
            return [IsAuthenticated(), ViewerPermission()]
        return [IsAuthenticated(), EditorPermission()]

    @extend_schema(request=AclSerializer, responses=AclSerializer)
    @action(detail=True, methods=["get", "put"])
    def acl(self, request, pk=None):
        page = self.get_object()
        if request.method == "PUT":
            serializer = AclSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            page.acl.all().delete()
            for user_id in serializer.validated_data["user_ids"]:
                user = get_object_or_404(get_user_model(), pk=user_id)
                PageACL.objects.create(page=page, user=user)
        return Response({"user_ids": list(page.acl.values_list("user_id", flat=True))})

    @extend_schema(responses=SubscriberSerializer(many=True))
    @action(detail=True, methods=["get"])
    def subscribers(self, request, pk=None):
        page = self.get_object()
        return Response(SubscriberSerializer(page.subscribers.all(), many=True).data)

    @extend_schema(request=SubscribeSerializer, responses={201: SubscriberSerializer})
    @action(detail=True, methods=["post"], url_path="subscribers/add")
    def add_subscriber(self, request, pk=None):
        page = self.get_object()
        serializer = SubscribeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            subscriber = Subscriber.objects.create(
                page=page,
                email=serializer.validated_data["email"].lower(),
                confirmed_at=timezone.now(),
            )
        except IntegrityError as exc:
            raise ValidationError({"email": ["Already subscribed."]}) from exc
        return Response(SubscriberSerializer(subscriber).data, status=http_status.HTTP_201_CREATED)

    @extend_schema(request=None, responses={204: None})
    @action(
        detail=True,
        methods=["delete"],
        url_path=r"subscribers/(?P<subscriber_id>\d+)",
    )
    def remove_subscriber(self, request, pk=None, subscriber_id=None):
        page = self.get_object()
        Subscriber.objects.filter(page=page, pk=subscriber_id).delete()
        return Response(status=http_status.HTTP_204_NO_CONTENT)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["get"])
    def snapshot(self, request, pk=None):
        page = self.get_object()
        return Response(build_page_payload(page))


class ComponentViewSet(viewsets.ModelViewSet):
    serializer_class = ComponentSerializer
    permission_classes = [IsAuthenticated, ViewerPermission]
    lookup_value_regex = r"\d+"

    def get_queryset(self):
        queryset = Component.objects.select_related("page", "group").prefetch_related("probes")
        page_id = self.request.query_params.get("page")
        if page_id:
            queryset = queryset.filter(page_id=page_id)
        return queryset

    def get_permissions(self):
        if self.action in {
            "list",
            "retrieve",
            "history",
            "uptime",
        }:
            return [IsAuthenticated(), ViewerPermission()]
        return [IsAuthenticated(), EditorPermission()]

    @extend_schema(request=ProbeIdsSerializer, responses=ComponentSerializer)
    @action(detail=True, methods=["put"])
    def probes(self, request, pk=None):
        component = self.get_object()
        serializer = ProbeIdsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        component.probes.set(serializer.validated_data["probe_ids"])
        component.refresh_from_db()
        return Response(self.get_serializer(component).data)

    @extend_schema(request=ManualComponentStatusSerializer, responses={204: None})
    @action(detail=True, methods=["post"])
    def status(self, request, pk=None):
        component = self.get_object()
        serializer = ManualComponentStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        component.manual_override = True
        component.manual_status = serializer.validated_data["status"]
        component.manual_status_until = serializer.validated_data.get("until")
        component.save(
            update_fields=[
                "manual_override",
                "manual_status",
                "manual_status_until",
                "updated_at",
            ]
        )
        ComponentStatusHistory.objects.create(
            component=component,
            status=component.manual_status,
            source="manual",
            started_at=timezone.now(),
            note=serializer.validated_data.get("note", ""),
        )
        return Response(status=http_status.HTTP_204_NO_CONTENT)

    @extend_schema(request=None, responses={204: None})
    @action(detail=True, methods=["delete"])
    def clear_status(self, request, pk=None):
        component = self.get_object()
        component.manual_override = False
        component.save(update_fields=["manual_override", "updated_at"])
        return Response(status=http_status.HTTP_204_NO_CONTENT)

    @extend_schema(responses=ComponentStatusHistorySerializer(many=True))
    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        component = self.get_object()
        rows = component.status_history.all()[:200]
        return Response(ComponentStatusHistorySerializer(rows, many=True).data)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["get"])
    def uptime(self, request, pk=None):
        component = self.get_object()
        try:
            days = max(1, min(int(request.query_params.get("days", 90)), 365))
        except ValueError as exc:
            raise ValidationError({"days": ["Must be an integer."]}) from exc
        return Response(
            {
                "component": component.id,
                "days": days,
                "bars": daily_bars(component, days),
            }
        )


class PublicPageView(APIView):
    """Anonymous read from the file snapshot; never reports operational on failure."""

    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, slug: str):
        payload = read_snapshot_file(slug)
        if payload is None:
            page = Page.objects.filter(slug=slug, visibility="public").first()
            if page is None:
                raise NotFound("Status page not found.")
            snapshot = Snapshot.objects.filter(page=page).first()
            if snapshot is None:
                return Response(
                    {
                        "error": {
                            "code": "snapshot_unavailable",
                            "message": "Status page snapshot is not available yet.",
                            "details": {},
                        }
                    },
                    status=http_status.HTTP_503_SERVICE_UNAVAILABLE,
                )
            payload = dict(snapshot.payload)
            payload["stale"] = True
            payload["generated_at"] = snapshot.generated_at.isoformat()

        try:
            generated_at = datetime.fromisoformat(payload["generated_at"])
        except (KeyError, TypeError, ValueError):
            generated_at = None
        stale_after = int(payload.get("stale_after_seconds", 120))
        payload["stale"] = generated_at is None or (timezone.now() - generated_at) > timedelta(
            seconds=stale_after
        )
        return Response(payload)


class PublicSubscribeView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "subscribe"

    @extend_schema(request=SubscribeSerializer, responses={204: None})
    def post(self, request, slug: str):
        page = Page.objects.filter(slug=slug, visibility="public").first()
        if page is None:
            raise NotFound("Status page not found.")
        if not page.allow_subscriptions:
            raise InvalidState("This status page does not accept subscriptions.")
        serializer = SubscribeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"].lower()
        subscriber, _created = Subscriber.objects.get_or_create(page=page, email=email)
        if subscriber.unsubscribed_at is not None:
            subscriber.unsubscribed_at = None
            subscriber.save(update_fields=["unsubscribed_at"])

        if subscriber.confirmed_at is None:
            token = signing.dumps({"sid": subscriber.id}, salt=CONFIRM_SALT)
            base = settings.AXOLOTL["PUBLIC_BASE_URL"].rstrip("/")
            link = f"{base}/api/public/v1/subscriptions/confirm/{token}"
            try:
                send_mail(
                    f"Confirm your subscription to {page.name}",
                    f"Open this link to confirm your subscription:\n\n{link}\n",
                    settings.DEFAULT_FROM_EMAIL,
                    [email],
                    fail_silently=False,
                )
            except Exception:
                logger.exception("Failed to send confirmation email to %s", email)
        return Response(status=http_status.HTTP_204_NO_CONTENT)


class PublicConfirmView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, token: str):
        try:
            payload = signing.loads(token, salt=CONFIRM_SALT, max_age=3 * 24 * 3600)
        except signing.BadSignature as exc:
            raise ValidationError({"token": ["Invalid or expired token."]}) from exc
        subscriber = Subscriber.objects.filter(pk=payload.get("sid")).first()
        if subscriber is None:
            raise NotFound("Subscription not found.")
        if subscriber.confirmed_at is None:
            subscriber.confirmed_at = timezone.now()
            subscriber.save(update_fields=["confirmed_at"])
        return Response({"ok": True, "page": subscriber.page.slug, "email": subscriber.email})


class PublicUnsubscribeView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, token: str):
        try:
            payload = signing.loads(token, salt=UNSUBSCRIBE_SALT, max_age=365 * 24 * 3600)
        except signing.BadSignature as exc:
            raise ValidationError({"token": ["Invalid or expired token."]}) from exc
        subscriber = Subscriber.objects.filter(pk=payload.get("sid")).first()
        if subscriber is None:
            raise NotFound("Subscription not found.")
        if subscriber.unsubscribed_at is None:
            subscriber.unsubscribed_at = timezone.now()
            subscriber.save(update_fields=["unsubscribed_at"])
        return Response({"ok": True})
