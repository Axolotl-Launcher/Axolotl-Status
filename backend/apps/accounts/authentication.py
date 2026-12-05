"""Token authentication for automation clients."""

from django.utils import timezone
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed

from .models import APIToken


class APITokenAuthentication(BaseAuthentication):
    keyword = "Token"

    def authenticate(self, request):
        parts = get_authorization_header(request).split()
        if not parts or parts[0].lower() != self.keyword.lower().encode():
            return None
        if len(parts) != 2:
            raise AuthenticationFailed("Malformed Authorization header.")

        try:
            key = parts[1].decode()
        except UnicodeError as exc:
            raise AuthenticationFailed("Invalid token header.") from exc

        try:
            token = APIToken.objects.select_related("user").get(token_hash=APIToken.hash_key(key))
        except APIToken.DoesNotExist as exc:
            raise AuthenticationFailed("Invalid token.") from exc

        if token.is_revoked or token.is_expired or not token.user.is_active:
            raise AuthenticationFailed("Invalid token.")

        APIToken.objects.filter(pk=token.pk).update(last_used_at=timezone.now())
        return token.user, token

    def authenticate_header(self, request) -> str:
        return self.keyword
