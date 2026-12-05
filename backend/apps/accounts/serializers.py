from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from .models import APIToken, Role
from .permissions import permissions_for_role, role_of

User = get_user_model()


class UserSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()
    permissions = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ("id", "username", "email", "is_active", "role", "permissions")
        read_only_fields = fields

    def get_role(self, obj) -> str:
        return str(role_of(obj))

    def get_permissions(self, obj) -> list[str]:
        return permissions_for_role(role_of(obj))


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(trim_whitespace=False, style={"input_type": "password"})


class PasswordChangeSerializer(serializers.Serializer):
    current_password = serializers.CharField(trim_whitespace=False)
    new_password = serializers.CharField(trim_whitespace=False)

    def validate_current_password(self, value: str) -> str:
        if not self.context["request"].user.check_password(value):
            raise serializers.ValidationError("Current password is incorrect.")
        return value

    def validate_new_password(self, value: str) -> str:
        validate_password(value, self.context["request"].user)
        return value

    def save(self, **kwargs):
        user = self.context["request"].user
        user.set_password(self.validated_data["new_password"])
        user.save(update_fields=["password"])
        return user


class APITokenSerializer(serializers.ModelSerializer):
    class Meta:
        model = APIToken
        fields = (
            "id",
            "name",
            "token_prefix",
            "scopes",
            "expires_at",
            "last_used_at",
            "revoked_at",
            "created_at",
        )
        read_only_fields = fields


class APITokenCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=64)
    scopes = serializers.ListField(
        child=serializers.ChoiceField(choices=["read", "write"]),
        min_length=1,
        default=["read"],
    )
    expires_at = serializers.DateTimeField(required=False, allow_null=True)


class APITokenIssuedSerializer(APITokenSerializer):
    key = serializers.CharField(help_text="Plaintext token. Shown only once.")

    class Meta(APITokenSerializer.Meta):
        fields = (*APITokenSerializer.Meta.fields, "key")
        read_only_fields = fields


class CsrfResponseSerializer(serializers.Serializer):
    csrf_token = serializers.CharField()


class RoleSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=Role.choices)
