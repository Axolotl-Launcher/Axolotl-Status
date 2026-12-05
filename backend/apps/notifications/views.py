"""Notification channel management and outbox inspection."""

from drf_spectacular.utils import extend_schema
from rest_framework import status as http_status
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.permissions import AdminPermission

from .models import Channel, ChannelProbe, Outbox
from .serializers import (
    ChannelProbeSerializer,
    ChannelProbeWriteSerializer,
    ChannelSerializer,
    OutboxSerializer,
)


class NotificationChannelViewSet(viewsets.ModelViewSet):
    queryset = Channel.objects.all()
    serializer_class = ChannelSerializer
    permission_classes = [IsAuthenticated, AdminPermission]
    lookup_value_regex = r"\d+"

    @extend_schema(responses=ChannelProbeSerializer(many=True))
    @action(detail=True, methods=["get"])
    def probes(self, request, pk=None):
        channel = self.get_object()
        return Response(ChannelProbeSerializer(channel.probe_links.all(), many=True).data)

    @extend_schema(request=ChannelProbeWriteSerializer, responses=ChannelProbeSerializer)
    @action(detail=True, methods=["post"], url_path="probes/subscribe")
    def subscribe_probe(self, request, pk=None):
        channel = self.get_object()
        serializer = ChannelProbeWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        link, _created = ChannelProbe.objects.update_or_create(
            channel=channel,
            probe_id=data["probe_id"],
            defaults={
                "on_open": data["on_open"],
                "on_close": data["on_close"],
                "on_flapping": data["on_flapping"],
            },
        )
        return Response(ChannelProbeSerializer(link).data, status=http_status.HTTP_201_CREATED)

    @extend_schema(request=None, responses={204: None})
    @action(
        detail=True,
        methods=["delete"],
        url_path=r"probes/(?P<probe_id>\d+)",
    )
    def remove_probe(self, request, pk=None, probe_id=None):
        channel = self.get_object()
        ChannelProbe.objects.filter(channel=channel, probe_id=probe_id).delete()
        return Response(status=http_status.HTTP_204_NO_CONTENT)


class OutboxViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = OutboxSerializer
    permission_classes = [IsAuthenticated, AdminPermission]
    lookup_value_regex = r"\d+"

    def get_queryset(self):
        queryset = Outbox.objects.select_related("channel")
        status_param = self.request.query_params.get("status")
        if status_param:
            queryset = queryset.filter(status=status_param)
        event_type = self.request.query_params.get("event_type")
        if event_type:
            queryset = queryset.filter(event_type=event_type)
        return queryset
