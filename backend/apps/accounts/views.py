"""Authentication and personal token endpoints."""

import logging
import secrets
from urllib.parse import urlencode

from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.middleware.csrf import get_token, rotate_token
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import AuthenticationFailed, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .github_oauth import (
    GITHUB_AUTHORIZE_URL,
    GitHubOAuthError,
    exchange_code_for_token,
    fetch_github_primary_email,
    fetch_github_user,
    find_active_org_membership,
    get_github_oauth_config,
    get_or_provision_github_user,
    safe_next_url,
)
from .models import APIToken, AuditLog, UserProfile
from .serializers import (
    APITokenCreateSerializer,
    APITokenIssuedSerializer,
    APITokenSerializer,
    CsrfResponseSerializer,
    LoginSerializer,
    PasswordChangeSerializer,
    UserSerializer,
)

logger = logging.getLogger(__name__)


class CsrfView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses=CsrfResponseSerializer)
    def get(self, request):
        return Response({"csrf_token": get_token(request)})


class LoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    @extend_schema(request=LoginSerializer, responses=UserSerializer)
    def post(self, request):
        # Anonymous login still needs CSRF protection against login CSRF attacks.
        SessionAuthentication().enforce_csrf(request)

        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = authenticate(
            request,
            username=serializer.validated_data["username"],
            password=serializer.validated_data["password"],
        )
        if user is None or not user.is_active:
            raise AuthenticationFailed("Invalid credentials.")

        login(request, user)
        rotate_token(request)
        return Response(UserSerializer(user).data)


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=UserSerializer)
    def get(self, request):
        return Response(UserSerializer(request.user).data)


class PasswordChangeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=PasswordChangeSerializer, responses={204: None})
    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        update_session_auth_hash(request, request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class APITokenViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if not user.is_authenticated:
            return APIToken.objects.none()
        return APIToken.objects.filter(user=user, revoked_at__isnull=True)

    def get_serializer_class(self):
        if self.action == "create":
            return APITokenCreateSerializer
        return APITokenSerializer

    @extend_schema(
        request=APITokenCreateSerializer,
        responses={201: APITokenIssuedSerializer},
    )
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        token, plaintext = APIToken.issue(user=request.user, **serializer.validated_data)
        payload = APITokenSerializer(token).data
        payload["key"] = plaintext
        return Response(payload, status=status.HTTP_201_CREATED)

    def perform_destroy(self, instance):
        instance.revoked_at = timezone.now()
        instance.save(update_fields=["revoked_at"])


def _login_error_redirect(code: str):
    return redirect(f"/login?{urlencode({'oauth_error': code})}")


def _link_error_redirect(code: str):
    return redirect(f"/app/settings?{urlencode({'github_error': code})}")


def _github_redirect_uri(request, configured: str) -> str:
    if configured:
        return configured
    return request.build_absolute_uri(reverse("auth-github-callback"))


def _github_authorize_redirect(request, cfg, state: str):
    scope = "read:org user:email" if cfg.allowed_orgs else "read:user user:email"
    params = urlencode(
        {
            "client_id": cfg.client_id,
            "redirect_uri": _github_redirect_uri(request, cfg.redirect_uri),
            "scope": scope,
            "state": state,
        }
    )
    return redirect(f"{GITHUB_AUTHORIZE_URL}?{params}")


class AuthProvidersView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        cfg = get_github_oauth_config()
        return Response(
            {
                "github": {
                    "enabled": cfg.enabled,
                    "orgs": cfg.allowed_orgs if cfg.enabled else [],
                }
            }
        )


class GitHubLoginStartView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    @extend_schema(responses={302: None})
    def get(self, request):
        cfg = get_github_oauth_config()
        if not cfg.enabled:
            return _login_error_redirect("not_configured")

        state = secrets.token_urlsafe(32)
        next_url = safe_next_url(request.query_params.get("next"))
        request.session["github_oauth_state"] = state
        request.session["github_oauth_mode"] = "login"
        request.session["github_oauth_next"] = next_url
        request.session.pop("github_oauth_user_id", None)
        return _github_authorize_redirect(request, cfg, state)


class GitHubLinkView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={302: None})
    def get(self, request):
        cfg = get_github_oauth_config()
        if not cfg.enabled:
            return _link_error_redirect("not_configured")

        state = secrets.token_urlsafe(32)
        request.session["github_oauth_state"] = state
        request.session["github_oauth_mode"] = "link"
        request.session["github_oauth_user_id"] = request.user.id
        request.session["github_oauth_next"] = "/app/settings"
        return _github_authorize_redirect(request, cfg, state)

    @extend_schema(responses=UserSerializer)
    def delete(self, request):
        user = request.user
        profile, _ = UserProfile.objects.get_or_create(user=user)
        if profile.github_id is None:
            return Response(UserSerializer(user).data)
        if not user.has_usable_password():
            raise ValidationError(
                {"detail": ["Cannot unlink GitHub because this account has no local password."]}
            )
        old_login = profile.github_login
        profile.github_id = None
        profile.github_login = ""
        profile.save(update_fields=["github_id", "github_login"])
        AuditLog.objects.create(
            actor=user,
            action="auth.github.unlinked",
            target_type="user",
            target_id=str(user.id),
            detail={"github_login": old_login},
        )
        return Response(UserSerializer(user).data)


class GitHubLoginCallbackView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    @extend_schema(responses={302: None})
    def get(self, request):
        mode = request.session.pop("github_oauth_mode", "login")
        link_user_id = request.session.pop("github_oauth_user_id", None)
        err_redirect = _link_error_redirect if mode == "link" else _login_error_redirect

        cfg = get_github_oauth_config()
        if not cfg.enabled:
            return err_redirect("not_configured")

        if request.query_params.get("error"):
            return err_redirect("access_denied")

        expected_state = request.session.pop("github_oauth_state", None)
        next_url = safe_next_url(request.session.pop("github_oauth_next", None))
        received_state = request.query_params.get("state", "")
        code = request.query_params.get("code", "")
        if (
            not expected_state
            or not code
            or not secrets.compare_digest(str(expected_state), str(received_state))
        ):
            return err_redirect("invalid_state")

        if mode == "link" and (
            not request.user.is_authenticated or request.user.id != link_user_id
        ):
            return err_redirect("invalid_state")

        try:
            access_token = exchange_code_for_token(
                client_id=cfg.client_id,
                client_secret=cfg.client_secret,
                code=code,
                redirect_uri=_github_redirect_uri(request, cfg.redirect_uri),
            )
            gh_user = fetch_github_user(access_token)
            matched_org = None
            if cfg.allowed_orgs:
                matched_org = find_active_org_membership(access_token, cfg.allowed_orgs)
                if matched_org is None:
                    return err_redirect("org_required")
            email = str(gh_user.get("email") or "").strip() or fetch_github_primary_email(
                access_token
            )
        except GitHubOAuthError as exc:
            logger.warning("GitHub OAuth failed (%s): %s", exc.code, exc)
            return err_redirect(exc.code)

        gh_id = int(gh_user["id"])
        gh_login = str(gh_user["login"])

        if mode == "link":
            existing = (
                UserProfile.objects.filter(github_id=gh_id).exclude(user=request.user).first()
            )
            if existing is not None:
                return _link_error_redirect("already_linked")
            profile, _ = UserProfile.objects.get_or_create(user=request.user)
            profile.github_id = gh_id
            profile.github_login = gh_login
            profile.save(update_fields=["github_id", "github_login"])
            if email and not request.user.email:
                request.user.email = email
                request.user.save(update_fields=["email"])
            AuditLog.objects.create(
                actor=request.user,
                action="auth.github.linked",
                target_type="user",
                target_id=str(request.user.id),
                detail={"github_login": gh_login, "org": matched_org or ""},
            )
            return redirect("/app/settings?github_linked=1")

        user, created = get_or_provision_github_user(
            github_id=gh_id,
            github_login=gh_login,
            email=email,
            default_role=cfg.default_role,
        )
        if not user.is_active:
            return _login_error_redirect("account_disabled")

        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        rotate_token(request)
        AuditLog.objects.create(
            actor=user,
            action="auth.github.provisioned" if created else "auth.github.login",
            target_type="user",
            target_id=str(user.id),
            detail={"github_login": gh_login, "org": matched_org or ""},
        )
        return redirect(next_url)
