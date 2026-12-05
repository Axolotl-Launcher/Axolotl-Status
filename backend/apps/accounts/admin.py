from django.contrib import admin

from .models import APIToken, UserProfile


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "role", "updated_at")
    list_filter = ("role",)
    search_fields = ("user__username",)


@admin.register(APIToken)
class APITokenAdmin(admin.ModelAdmin):
    list_display = ("name", "user", "token_prefix", "expires_at", "revoked_at", "created_at")
    list_filter = ("revoked_at",)
    search_fields = ("name", "user__username", "token_prefix")
    readonly_fields = ("token_hash", "token_prefix", "created_at")
