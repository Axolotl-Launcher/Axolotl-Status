"""Persist heartbeat results and state transitions in one locked transaction."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from django.db import ProgrammingError, transaction

from apps.heartbeats.models import Heartbeat
from apps.heartbeats.partitions import ensure_partitions
from apps.probes.enums import EpisodeState, Status
from apps.probes.models import Episode, Probe, StateFlip

from .state_machine import (
    BeatOutcome,
    CloseEpisode,
    MarkFlapping,
    OpenEpisode,
    ProbeState,
    RecordFlip,
    Rules,
    Transition,
    apply,
)

logger = logging.getLogger(__name__)


def rules_for(probe: Probe) -> Rules:
    return Rules(
        max_retries=probe.max_retries,
        retry_only_on_status_code_failure=probe.retry_only_on_status_code_failure,
        confirmation_k=probe.confirmation_k,
        confirmation_t=probe.confirmation_t,
        recovery_m=probe.recovery_m,
        recovery_t=probe.recovery_t,
        flap_window_seconds=probe.flap_window_seconds,
        flap_threshold=probe.flap_threshold,
        rule_version=probe.rule_version,
    )


def _probe_state(probe: Probe, has_open_episode: bool) -> ProbeState:
    return ProbeState(
        status=Status(probe.status),
        retries=probe.retries,
        confirmation_count=probe.confirmation_count,
        recovery_count=probe.recovery_count,
        first_failed_at=probe.first_failed_at,
        first_recovered_at=probe.first_recovered_at,
        has_open_episode=has_open_episode,
    )


def record_beat(
    probe_id: int,
    outcome: BeatOutcome,
    *,
    probe_node: str = "local",
    msg: str = "",
    latency_ms: int | None = None,
    http_status: int | None = None,
    payload: dict | None = None,
    artifact_ref: dict | None = None,
    script_version: int | None = None,
    duration: int | None = None,
) -> Heartbeat:
    """Apply a beat and persist it. Retries once when a partition is missing."""
    try:
        return _record_beat(
            probe_id,
            outcome,
            probe_node=probe_node,
            msg=msg,
            latency_ms=latency_ms,
            http_status=http_status,
            payload=payload,
            artifact_ref=artifact_ref,
            script_version=script_version,
            duration=duration,
        )
    except ProgrammingError as exc:
        if "partition" not in str(exc).lower():
            raise
        logger.warning("Heartbeat partition missing, creating and retrying: %s", exc)
        ensure_partitions(days_ahead=1)
        return _record_beat(
            probe_id,
            outcome,
            probe_node=probe_node,
            msg=msg,
            latency_ms=latency_ms,
            http_status=http_status,
            payload=payload,
            artifact_ref=artifact_ref,
            script_version=script_version,
            duration=duration,
        )


def _record_beat(
    probe_id: int,
    outcome: BeatOutcome,
    *,
    probe_node: str,
    msg: str,
    latency_ms: int | None,
    http_status: int | None,
    payload: dict | None,
    artifact_ref: dict | None,
    script_version: int | None,
    duration: int | None,
) -> Heartbeat:
    with transaction.atomic():
        probe = Probe.objects.select_for_update().get(pk=probe_id)
        open_episode = Episode.objects.filter(probe=probe, state=EpisodeState.OPEN).first()
        state = _probe_state(probe, open_episode is not None)

        flips_in_window = StateFlip.objects.filter(
            probe=probe,
            flipped_at__gte=outcome.checked_at - timedelta(seconds=probe.flap_window_seconds),
        ).count()

        transition = apply(
            state,
            rules_for(probe),
            outcome,
            flips_in_window=flips_in_window,
            is_first_beat=probe.last_heartbeat_at is None,
        )

        heartbeat = Heartbeat.objects.create(
            probe_id=probe.id,
            checked_at=outcome.checked_at,
            status=int(transition.heartbeat_status),
            important=transition.important,
            msg=msg,
            latency_ms=latency_ms,
            http_status=http_status,
            error_class=outcome.error_class,
            retries=transition.state.retries,
            confirmation_count=transition.state.confirmation_count,
            recovery_count=transition.state.recovery_count,
            probe_node=probe.probe_node or probe_node,
            script_version=script_version,
            payload=payload or {},
            artifact_ref=artifact_ref,
            duration=duration,
        )

        target_episode = open_episode
        notification_events: list[dict] = []
        for effect in transition.effects:
            if isinstance(effect, OpenEpisode):
                target_episode = _open_episode(probe, effect, outcome, heartbeat)
                from engine.escalation import maybe_auto_escalate

                maybe_auto_escalate(probe, target_episode)
                notification_events.append(
                    {
                        "type": "episode.opened",
                        "episode_id": target_episode.id,
                        "occurred_at": outcome.checked_at,
                        "cause": effect.cause_error_class,
                        "flapping": target_episode.flapping,
                    }
                )
            elif isinstance(effect, CloseEpisode):
                if target_episode is not None:
                    _close_episode(target_episode, effect, heartbeat)
                    notification_events.append(
                        {
                            "type": "episode.closed",
                            "episode_id": target_episode.id,
                            "occurred_at": effect.ended_at,
                            "cause": target_episode.cause_error_class,
                            "flapping": target_episode.flapping,
                        }
                    )
            elif isinstance(effect, RecordFlip):
                StateFlip.objects.create(
                    probe=probe,
                    episode=target_episode,
                    flipped_at=outcome.checked_at,
                    from_status=int(effect.from_status),
                    to_status=int(effect.to_status),
                )
            elif isinstance(effect, MarkFlapping) and target_episode is not None:
                became_flapping = not target_episode.flapping
                target_episode.flapping = True
                target_episode.flap_count = effect.flap_count
                target_episode.flap_window_seconds = effect.window_seconds
                target_episode.save(
                    update_fields=[
                        "flapping",
                        "flap_count",
                        "flap_window_seconds",
                        "updated_at",
                    ]
                )
                if became_flapping:
                    notification_events.append(
                        {
                            "type": "episode.flapping",
                            "episode_id": target_episode.id,
                            "occurred_at": outcome.checked_at,
                            "cause": target_episode.cause_error_class,
                            "flapping": True,
                        }
                    )

        _update_probe(probe, transition, outcome.checked_at)
        if notification_events:
            from engine.notifications import enqueue_episode_event

            for event in notification_events:
                transaction.on_commit(
                    lambda event=event, probe_id=probe.id, probe_name=probe.name: (
                        enqueue_episode_event(
                            probe_id=probe_id,
                            probe_name=probe_name,
                            event_type=event["type"],
                            episode_id=event["episode_id"],
                            occurred_at=event["occurred_at"],
                            cause_error_class=event["cause"],
                            flapping=event["flapping"],
                        )
                    )
                )
        if probe.parent_id:
            from engine.groups import refresh_ancestors

            refresh_ancestors(probe.id)

    return heartbeat


def _open_episode(
    probe: Probe, effect: OpenEpisode, outcome: BeatOutcome, heartbeat: Heartbeat
) -> Episode:
    """Reopen a recently closed episode for the same error class, else create one."""
    window_start = outcome.checked_at - timedelta(seconds=probe.dedupe_window_seconds)
    recent = (
        Episode.objects.filter(
            probe=probe,
            state=EpisodeState.CLOSED,
            ended_at__gte=window_start,
            cause_error_class=effect.cause_error_class,
        )
        .order_by("-ended_at")
        .first()
    )
    if recent is not None:
        recent.state = EpisodeState.OPEN
        recent.ended_at = None
        recent.end_heartbeat_id = None
        recent.state_changed_at = outcome.checked_at
        recent.rule_version = probe.rule_version
        recent.save(
            update_fields=[
                "state",
                "ended_at",
                "end_heartbeat_id",
                "state_changed_at",
                "rule_version",
                "updated_at",
            ]
        )
        return recent

    return Episode.objects.create(
        probe=probe,
        state=EpisodeState.OPEN,
        started_at=effect.started_at,
        state_changed_at=outcome.checked_at,
        start_heartbeat_id=heartbeat.id,
        cause_error_class=effect.cause_error_class,
        rule_version=probe.rule_version,
    )


def _close_episode(episode: Episode, effect: CloseEpisode, heartbeat: Heartbeat) -> None:
    episode.state = EpisodeState.CLOSED
    episode.ended_at = effect.ended_at
    episode.end_heartbeat_id = heartbeat.id
    episode.save(update_fields=["state", "ended_at", "end_heartbeat_id", "updated_at"])


def _update_probe(probe: Probe, transition: Transition, checked_at: datetime) -> None:
    new_state = transition.state
    fields = {
        "status": int(new_state.status),
        "retries": new_state.retries,
        "confirmation_count": new_state.confirmation_count,
        "recovery_count": new_state.recovery_count,
        "first_failed_at": new_state.first_failed_at,
        "first_recovered_at": new_state.first_recovered_at,
        "last_heartbeat_at": checked_at,
        "last_run_at": checked_at,
    }
    if probe.status != int(new_state.status):
        fields["last_status_change_at"] = checked_at

    for name, value in fields.items():
        setattr(probe, name, value)
    probe.save(update_fields=list(fields))
