"""GitHub OAuth2 client helpers and organization membership verification."""

from dataclasses import dataclass
from urllib.parse import quote

import httpx
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction

from .models import Role, UserProfile

GITHUB_AUTHORIZE_URL = "https://github.com/login/oauth/authorize"
GITHUB_TOKEN_URL = "https://github.com/login/oauth/access_token"  # noqa: S105
GITHUB_API_BASE = "https://api.github.com"
GITHUB_TIMEOUT_SECONDS = 10

User = get_user_model()


class GitHubOAuthError(Exception):
    """Raised when exchanging a code or querying GitHub fails."""

    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


@dataclass(frozen=True)
class GitHubOAuthConfig:
    client_id: str
    client_secret: str
    allowed_orgs: list[str]
    default_role: str
    redirect_uri: str

    @property
    def enabled(self) -> bool:
        return bool(self.client_id and self.client_secret)


def get_github_oauth_config() -> GitHubOAuthConfig:
    cfg = settings.AXOLOTL
    raw_role = str(cfg.get("GITHUB_OAUTH_DEFAULT_ROLE") or Role.VIEWER).strip().lower()
    valid_roles = {Role.ADMIN, Role.EDITOR, Role.VIEWER}
    default_role = raw_role if raw_role in valid_roles else Role.VIEWER
    allowed_orgs = [
        org.strip() for org in (cfg.get("GITHUB_OAUTH_ALLOWED_ORGS") or []) if org.strip()
    ]
    return GitHubOAuthConfig(
        client_id=str(cfg.get("GITHUB_OAUTH_CLIENT_ID") or "").strip(),
        client_secret=str(cfg.get("GITHUB_OAUTH_CLIENT_SECRET") or "").strip(),
        allowed_orgs=allowed_orgs,
        default_role=default_role,
        redirect_uri=str(cfg.get("GITHUB_OAUTH_REDIRECT_URI") or "").strip(),
    )


def safe_next_url(raw: str | None) -> str:
    """Allow only same-origin relative app paths."""
    if not raw or not raw.startswith("/") or raw.startswith("//") or raw.startswith("/login"):
        return "/app"
    return raw


def _api_headers(access_token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "Axolotl-Status",
    }


def exchange_code_for_token(
    *, client_id: str, client_secret: str, code: str, redirect_uri: str
) -> str:
    try:
        resp = httpx.post(
            GITHUB_TOKEN_URL,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "code": code,
                "redirect_uri": redirect_uri,
            },
            headers={"Accept": "application/json", "User-Agent": "Axolotl-Status"},
            timeout=GITHUB_TIMEOUT_SECONDS,
        )
        resp.raise_for_status()
        payload = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise GitHubOAuthError("exchange_failed", str(exc)) from exc

    token = payload.get("access_token")
    if not token:
        raise GitHubOAuthError("exchange_failed", str(payload.get("error_description") or ""))
    return str(token)


def fetch_github_user(access_token: str) -> dict:
    try:
        resp = httpx.get(
            f"{GITHUB_API_BASE}/user",
            headers=_api_headers(access_token),
            timeout=GITHUB_TIMEOUT_SECONDS,
        )
        resp.raise_for_status()
        data = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise GitHubOAuthError("github_error", str(exc)) from exc

    if not data.get("id") or not data.get("login"):
        raise GitHubOAuthError("github_error", "Missing GitHub user id or login.")
    return data


def fetch_github_primary_email(access_token: str) -> str:
    try:
        resp = httpx.get(
            f"{GITHUB_API_BASE}/user/emails",
            headers=_api_headers(access_token),
            timeout=GITHUB_TIMEOUT_SECONDS,
        )
        if resp.status_code != 200:
            return ""
        emails = resp.json()
    except (httpx.HTTPError, ValueError):
        return ""

    if not isinstance(emails, list):
        return ""
    for item in emails:
        if isinstance(item, dict) and item.get("primary") and item.get("verified"):
            return str(item.get("email") or "").strip()
    for item in emails:
        if isinstance(item, dict) and item.get("verified"):
            return str(item.get("email") or "").strip()
    return ""


def find_active_org_membership(access_token: str, allowed_orgs: list[str]) -> str | None:
    """Return the first allowed organization where the user has an active membership."""
    headers = _api_headers(access_token)
    for org in allowed_orgs:
        url = f"{GITHUB_API_BASE}/user/memberships/orgs/{quote(org, safe='')}"
        try:
            resp = httpx.get(url, headers=headers, timeout=GITHUB_TIMEOUT_SECONDS)
        except httpx.HTTPError as exc:
            raise GitHubOAuthError("github_error", str(exc)) from exc

        if resp.status_code == 200:
            try:
                body = resp.json()
            except ValueError:
                continue
            if isinstance(body, dict) and body.get("state") == "active":
                return org
        elif resp.status_code in {403, 404}:
            continue
        else:
            raise GitHubOAuthError("github_error", f"Unexpected GitHub status {resp.status_code}")
    return None


def _unique_username(base: str, github_id: int) -> str:
    candidate = base[:150]
    if not User.objects.filter(username=candidate).exists():
        return candidate
    suffix = f"-gh{github_id}"
    return f"{base[: 150 - len(suffix)]}{suffix}"


def get_or_provision_github_user(
    *, github_id: int, github_login: str, email: str, default_role: str
):
    """Resolve an existing linked user or create a passwordless account for the GitHub member."""
    profile = UserProfile.objects.select_related("user").filter(github_id=github_id).first()
    if profile is not None:
        user = profile.user
        if profile.github_login != github_login:
            profile.github_login = github_login
            profile.save(update_fields=["github_login"])
        if email and not user.email:
            user.email = email
            user.save(update_fields=["email"])
        return user, False

    with transaction.atomic():
        username = _unique_username(github_login, github_id)
        user = User.objects.create_user(username=username, email=email, password=None)
        user.set_unusable_password()
        user.save(update_fields=["password"])
        profile, _ = UserProfile.objects.get_or_create(user=user)
        profile.role = default_role
        profile.github_id = github_id
        profile.github_login = github_login
        profile.save(update_fields=["role", "github_id", "github_login"])
    return user, True
