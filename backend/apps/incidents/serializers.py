"""Incident serializers."""

from rest_framework import serializers

from apps.statuspage.enums import PUBLIC_STATUS_CHOICES

from .models import (
    AutoEscalationRule,
    Incident,
    IncidentRole,
    IncidentTask,
    IncidentUpdate,
)


class IncidentSerializer(serializers.ModelSerializer):
    components = serializers.SerializerMethodField()
    episodes = serializers.SerializerMethodField()

    class Meta:
        model = Incident
        fields = (
            "id",
            "title",
            "summary",
            "severity",
            "stage",
            "impact",
            "started_at",
            "detected_at",
            "resolved_at",
            "is_public",
            "published_at",
            "postmortem",
            "created_by",
            "created_at",
            "updated_at",
            "components",
            "episodes",
        )
        read_only_fields = (
            "id",
            "resolved_at",
            "is_public",
            "published_at",
            "created_by",
            "created_at",
            "updated_at",
            "components",
            "episodes",
        )

    def get_components(self, obj) -> list[dict]:
        return [
            {
                "component_id": link.component_id,
                "name": link.component.name,
                "status": link.status,
            }
            for link in obj.components.select_related("component").all()
        ]

    def get_episodes(self, obj) -> list[int]:
        return list(obj.episodes.values_list("episode_id", flat=True))


class IncidentUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = IncidentUpdate
        fields = (
            "id",
            "stage",
            "message",
            "notify_subscribers",
            "created_by",
            "created_at",
        )
        read_only_fields = ("id", "created_by", "created_at")


class IncidentComponentWriteSerializer(serializers.Serializer):
    component_id = serializers.IntegerField()
    status = serializers.ChoiceField(choices=[value for value, _label in PUBLIC_STATUS_CHOICES])


class IncidentComponentsSerializer(serializers.Serializer):
    components = IncidentComponentWriteSerializer(many=True)


class IncidentEpisodeWriteSerializer(serializers.Serializer):
    episode_ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=True)


class IncidentRoleWriteSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    role = serializers.ChoiceField(choices=IncidentRole.Role.choices)


class IncidentTaskSerializer(serializers.ModelSerializer):
    class Meta:
        model = IncidentTask
        fields = (
            "id",
            "title",
            "assignee",
            "status",
            "due_at",
            "completed_at",
            "created_at",
        )
        read_only_fields = ("id", "created_at")


class PostmortemSerializer(serializers.Serializer):
    postmortem = serializers.CharField(allow_blank=True)


class AutoEscalationRuleSerializer(serializers.ModelSerializer):
    class Meta:
        model = AutoEscalationRule
        fields = ("id", "name", "probe", "condition", "severity", "enabled")
