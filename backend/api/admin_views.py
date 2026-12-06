"""Administration endpoints: settings, cleanup, users, worker and audit."""

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import AuditLog, UserProfile
from apps.accounts.permissions import AdminPermission
from apps.heartbeats.models import CleanupLog, RetentionConfig
from apps.notifications.models import SMTPConfig
from apps.probes.crypto import encrypt
from apps.probes.models import WorkerHeartbeat
from engine.mail import send_email
from engine.retention import run_cleanup

from .admin_serializers import (
    AdminUserCreateSerializer,
    AdminUserSerializer,
    AdminUserUpdateSerializer,
    AuditLogSerializer,
    CleanupLogSerializer,
    RetentionConfigSerializer,
    RetentionConfigUpdateSerializer,
    SMTPConfigSerializer,
    SMTPConfigUpdateSerializer,
    SMTPTestSerializer,
)

User = get_user_model()


def _audit(actor, action: str, target_type="", target_id="", detail=None):
    AuditLog.objects.create(
        actor=actor,
        action=action,
        target_type=target_type,
        target_id=str(target_id)[:64],
        detail=detail or {},
    )


class AdminSettingsView(APIView):
    permission_classes = [IsAuthenticated, AdminPermission]

    @extend_schema(responses=RetentionConfigSerializer)
    def get(self, request):
        return Response(RetentionConfigSerializer(RetentionConfig.load()).data)

    @extend_schema(
        request=RetentionConfigUpdateSerializer,
        responses=RetentionConfigSerializer,
    )
    def patch(self, request):
        serializer = RetentionConfigUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        config = RetentionConfig.load()
        for field, value in serializer.validated_data.items():
            setattr(config, field, value)
        config.save()
        _audit(request.user, "settings.retention.updated", detail=serializer.validated_data)
        return Response(RetentionConfigSerializer(config).data)


class AdminSMTPView(APIView):
    permission_classes = [IsAuthenticated, AdminPermission]

    @extend_schema(responses=SMTPConfigSerializer)
    def get(self, request):
        return Response(SMTPConfigSerializer(SMTPConfig.load()).data)

    @extend_schema(request=SMTPConfigUpdateSerializer, responses=SMTPConfigSerializer)
    def patch(self, request):
        serializer = SMTPConfigUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        config = SMTPConfig.load()

        effective_enabled = data.get("enabled", config.enabled)
        effective_host = (data["host"] if "host" in data else config.host).strip()
        if effective_enabled and not effective_host:
            raise ValidationError({"host": ["SMTP host is required when SMTP is enabled."]})

        for field in ("enabled", "host", "port", "username", "security", "from_email", "timeout"):
            if field in data:
                val = data[field].strip() if isinstance(data[field], str) else data[field]
                setattr(config, field, val)

        password_changed = False
        if data.get("clear_password"):
            config.password_ciphertext = ""
            password_changed = True
        elif data.get("password"):
            config.password_ciphertext = encrypt(data["password"])
            password_changed = True

        config.save()
        audit_detail = {k: v for k, v in data.items() if k not in {"password", "clear_password"}}
        if password_changed:
            audit_detail["password_updated"] = True
        _audit(request.user, "settings.smtp.updated", detail=audit_detail)
        return Response(SMTPConfigSerializer(config).data)


class AdminSMTPTestView(APIView):
    permission_classes = [IsAuthenticated, AdminPermission]

    @extend_schema(request=SMTPTestSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request):
        serializer = SMTPTestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        recipients = serializer.validated_data["to"]
        try:
            send_email(
                subject="Axolotl Status SMTP Test",
                message=(
                    "This is a test email from Axolotl Status.\n"
                    "If you received this message, your SMTP settings are working."
                ),
                recipients=recipients,
            )
        except Exception as exc:
            return Response(
                {"error": {"code": "smtp_error", "message": f"Failed to send email: {exc}"}},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        _audit(request.user, "settings.smtp.tested", detail={"to": recipients})
        return Response({"ok": True, "to": recipients})


class CleanupRunView(APIView):
    permission_classes = [IsAuthenticated, AdminPermission]

    @extend_schema(request=None, responses={202: CleanupLogSerializer})
    def post(self, request):
        log = run_cleanup(triggered_by="manual")
        if log is None:
            return Response(
                {
                    "error": {
                        "code": "conflict",
                        "message": "Cleanup is already running or failed.",
                    }
                },
                status=status.HTTP_409_CONFLICT,
            )
        _audit(request.user, "cleanup.run", target_type="cleanup_log", target_id=log.id)
        return Response(CleanupLogSerializer(log).data, status=status.HTTP_202_ACCEPTED)


class CleanupLogsView(APIView):
    permission_classes = [IsAuthenticated, AdminPermission]

    @extend_schema(responses=CleanupLogSerializer(many=True))
    def get(self, request):
        queryset = CleanupLog.objects.all()[:200]
        status_param = request.query_params.get("status")
        if status_param:
            queryset = CleanupLog.objects.filter(status=status_param)[:200]
        return Response(CleanupLogSerializer(queryset, many=True).data)


class WorkerStatusView(APIView):
    permission_classes = [IsAuthenticated, AdminPermission]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        now = timezone.now()
        rows = []
        for node in WorkerHeartbeat.objects.all():
            rows.append(
                {
                    "node": node.node,
                    "last_seen_at": node.last_seen_at,
                    "healthy": (now - node.last_seen_at).total_seconds() <= 45,
                    "version": node.version,
                    "running_count": node.running_count,
                    "queue_depth": node.queue_depth,
                    "python_running": node.python_running,
                    "skipped_total": node.skipped_total,
                    "clock_skew_ms": node.clock_skew_ms,
                }
            )
        return Response({"generated_at": now, "workers": rows})


class AdminUserViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    queryset = User.objects.select_related("profile").order_by("username")
    serializer_class = AdminUserSerializer
    permission_classes = [IsAuthenticated, AdminPermission]
    lookup_value_regex = r"\d+"
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_serializer_class(self):
        if self.action == "create":
            return AdminUserCreateSerializer
        if self.action == "partial_update":
            return AdminUserUpdateSerializer
        return AdminUserSerializer

    def create(self, request, *args, **kwargs):
        serializer = AdminUserCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        with transaction.atomic():
            user = User.objects.create_user(
                username=data["username"],
                email=data["email"],
                password=data["password"],
            )
            profile, _created = UserProfile.objects.get_or_create(user=user)
            profile.role = data["role"]
            profile.save(update_fields=["role"])
        _audit(
            request.user,
            "user.created",
            target_type="user",
            target_id=user.id,
            detail={"role": data["role"]},
        )
        return Response(AdminUserSerializer(user).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        user = self.get_object()
        serializer = AdminUserUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if "is_active" in data:
            user.is_active = data["is_active"]
            user.save(update_fields=["is_active"])
        if "role" in data:
            profile, _created = UserProfile.objects.get_or_create(user=user)
            profile.role = data["role"]
            profile.save(update_fields=["role"])
        _audit(
            request.user,
            "user.updated",
            target_type="user",
            target_id=user.id,
            detail=data,
        )
        return Response(AdminUserSerializer(user).data)


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = AuditLog.objects.select_related("actor")
    serializer_class = AuditLogSerializer
    permission_classes = [IsAuthenticated, AdminPermission]
    lookup_value_regex = r"\d+"
