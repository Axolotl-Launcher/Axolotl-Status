"""GitHub OAuth login and organization membership tests."""

from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

import pytest
from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APIClient

from apps.accounts.github_oauth import find_active_org_membership, safe_next_url
from apps.accounts.models import Role, UserProfile

User = get_user_model()


def _oauth_settings(allowed_orgs=None, default_role="viewer"):
    return {
        "DATA_DIR": "./var",
        "SECRET_KEY": "",
        "PUBLIC_BASE_URL": "http://localhost:8000",
        "GITHUB_OAUTH_CLIENT_ID": "gh-client-id",
        "GITHUB_OAUTH_CLIENT_SECRET": "gh-client-secret",
        "GITHUB_OAUTH_ALLOWED_ORGS": allowed_orgs if allowed_orgs is not None else ["Axolotl-Org"],
        "GITHUB_OAUTH_DEFAULT_ROLE": default_role,
        "GITHUB_OAUTH_REDIRECT_URI": "",
    }


def test_safe_next_url():
    assert safe_next_url("/app/probes") == "/app/probes"
    assert safe_next_url("//evil.com") == "/app"
    assert safe_next_url("https://evil.com") == "/app"
    assert safe_next_url("/login?next=/app") == "/app"
    assert safe_next_url(None) == "/app"


def test_find_active_org_membership():
    def fake_get(url, headers, timeout):
        resp = MagicMock()
        if url.endswith("/orgs/OrgA"):
            resp.status_code = 404
        elif url.endswith("/orgs/OrgB"):
            resp.status_code = 200
            resp.json.return_value = {"state": "pending"}
        else:
            resp.status_code = 200
            resp.json.return_value = {"state": "active"}
        return resp

    with patch("apps.accounts.github_oauth.httpx.get", side_effect=fake_get):
        assert find_active_org_membership("tok", ["OrgA", "OrgB", "OrgC"]) == "OrgC"
        assert find_active_org_membership("tok", ["OrgA", "OrgB"]) is None


@pytest.mark.django_db
def test_github_oauth_org_member_login_flow():
    client = APIClient()
    with override_settings(AXOLOTL=_oauth_settings(["Axolotl-Org"], default_role="editor")):
        providers = client.get("/api/v1/auth/providers")
        assert providers.status_code == 200
        assert providers.json() == {"github": {"enabled": True, "orgs": ["Axolotl-Org"]}}

        start = client.get("/api/v1/auth/github/start?next=/app/probes")
        assert start.status_code == 302
        parsed = urlparse(start["Location"])
        query = parse_qs(parsed.query)
        assert parsed.netloc == "github.com"
        assert query["client_id"] == ["gh-client-id"]
        assert "read:org" in query["scope"][0]
        state = query["state"][0]

        with (
            patch(
                "apps.accounts.views.exchange_code_for_token",
                return_value="gho_test_token",
            ),
            patch(
                "apps.accounts.views.fetch_github_user",
                return_value={"id": 424242, "login": "octocat", "email": "octo@example.test"},
            ),
            patch(
                "apps.accounts.views.find_active_org_membership",
                return_value="Axolotl-Org",
            ),
        ):
            cb = client.get(f"/api/v1/auth/github/callback?code=abc&state={state}")

        assert cb.status_code == 302
        assert cb["Location"] == "/app/probes"

        me = client.get("/api/v1/auth/me")
        assert me.status_code == 200
        assert me.json()["username"] == "octocat"
        assert me.json()["role"] == Role.EDITOR

        profile = UserProfile.objects.get(github_id=424242)
        assert profile.github_login == "octocat"
        assert not profile.user.has_usable_password()


@pytest.mark.django_db
def test_github_oauth_rejects_non_org_member():
    client = APIClient()
    with override_settings(AXOLOTL=_oauth_settings(["Axolotl-Org"])):
        start = client.get("/api/v1/auth/github/start")
        state = parse_qs(urlparse(start["Location"]).query)["state"][0]

        with (
            patch(
                "apps.accounts.views.exchange_code_for_token",
                return_value="gho_test_token",
            ),
            patch(
                "apps.accounts.views.fetch_github_user",
                return_value={"id": 999, "login": "outsider", "email": ""},
            ),
            patch(
                "apps.accounts.views.find_active_org_membership",
                return_value=None,
            ),
        ):
            cb = client.get(f"/api/v1/auth/github/callback?code=abc&state={state}")

        assert cb.status_code == 302
        assert cb["Location"] == "/login?oauth_error=org_required"
        assert not User.objects.filter(username="outsider").exists()


@pytest.mark.django_db
def test_existing_user_self_link_and_unlink_github():
    user = User.objects.create_user(username="alice", password="VeryStrongPassword123!")
    client = APIClient()
    client.force_login(user)

    with override_settings(AXOLOTL=_oauth_settings(["Axolotl-Org"])):
        start = client.get("/api/v1/auth/github/link")
        assert start.status_code == 302
        state = parse_qs(urlparse(start["Location"]).query)["state"][0]

        with (
            patch("apps.accounts.views.exchange_code_for_token", return_value="gho_tok"),
            patch(
                "apps.accounts.views.fetch_github_user",
                return_value={"id": 777888, "login": "alice-gh", "email": "alice@example.test"},
            ),
            patch("apps.accounts.views.find_active_org_membership", return_value="Axolotl-Org"),
        ):
            cb = client.get(f"/api/v1/auth/github/callback?code=xyz&state={state}")

        assert cb.status_code == 302
        assert cb["Location"] == "/app/settings?github_linked=1"

        me = client.get("/api/v1/auth/me")
        assert me.json()["github_login"] == "alice-gh"
        assert me.json()["has_usable_password"] is True

        unlinked = client.delete("/api/v1/auth/github/link")
        assert unlinked.status_code == 200
        assert unlinked.json()["github_login"] == ""
        profile = UserProfile.objects.get(user=user)
        assert profile.github_id is None
