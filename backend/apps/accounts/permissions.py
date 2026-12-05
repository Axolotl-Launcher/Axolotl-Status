"""Role-based permissions shared by all API views."""

from rest_framework.permissions import SAFE_METHODS, BasePermission

from .models import ROLE_RANK, APIToken, Role

PERMISSIONS_BY_ROLE = {
    Role.VIEWER: ["probe:read", "episode:read", "status:read", "artifact:read"],
    Role.EDITOR: [
        "probe:read",
        "episode:read",
        "status:read",
        "artifact:read",
        "probe:write",
        "episode:write",
        "maintenance:write",
        "secret:write",
        "statuspage:write",
        "incident:write",
    ],
    Role.ADMIN: [
        "probe:read",
        "episode:read",
        "status:read",
        "artifact:read",
        "probe:write",
        "episode:write",
        "maintenance:write",
        "secret:write",
        "statuspage:write",
        "incident:write",
        "script:write",
        "retention:write",
        "user:write",
        "notify:write",
    ],
}


def role_of(user) -> Role:
    if user is None or not user.is_authenticated:
        return Role.VIEWER
    if user.is_superuser:
        return Role.ADMIN
    profile = getattr(user, "profile", None)
    return profile.role if profile else Role.VIEWER


def permissions_for_role(role: Role) -> list[str]:
    return list(PERMISSIONS_BY_ROLE.get(role, PERMISSIONS_BY_ROLE[Role.VIEWER]))


class RolePermission(BasePermission):
    """Require a minimum role and honor read-only API tokens."""

    min_role = Role.VIEWER
    message = "You do not have permission to perform this action."

    def has_permission(self, request, view) -> bool:
        user = request.user
        if user is None or not user.is_authenticated:
            return False

        auth = request.auth
        if isinstance(auth, APIToken):
            if request.method not in SAFE_METHODS and "write" not in (auth.scopes or []):
                self.message = "This API token is read-only."
                return False

        return ROLE_RANK[role_of(user)] >= ROLE_RANK[self.min_role]


class ViewerPermission(RolePermission):
    min_role = Role.VIEWER


class EditorPermission(RolePermission):
    min_role = Role.EDITOR


class AdminPermission(RolePermission):
    min_role = Role.ADMIN
