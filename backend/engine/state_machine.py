"""Anti-false-positive probe state machine.

This module is intentionally free of I/O and Django ORM access. The same pure
function is used by active probes, push ingestion and the push watchdog, so the
confirmation, recovery and flapping semantics exist in exactly one place.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime

from apps.probes.enums import Status

# Transitions that are worth keeping on the probe timeline.
_IMPORTANT_TRANSITIONS = {
    (Status.UP, Status.DOWN),
    (Status.DOWN, Status.UP),
    (Status.PENDING, Status.DOWN),
    (Status.UP, Status.MAINTENANCE),
    (Status.DOWN, Status.MAINTENANCE),
    (Status.MAINTENANCE, Status.UP),
    (Status.MAINTENANCE, Status.DOWN),
}


@dataclass(frozen=True)
class Rules:
    max_retries: int = 0
    retry_only_on_status_code_failure: bool = False
    confirmation_k: int = 2
    confirmation_t: int = 0
    recovery_m: int = 2
    recovery_t: int = 0
    flap_window_seconds: int = 600
    flap_threshold: int = 6
    rule_version: int = 1


@dataclass(frozen=True)
class ProbeState:
    """Persisted probe runtime state. ``has_open_episode`` is loaded from the DB."""

    status: Status = Status.PENDING
    retries: int = 0
    confirmation_count: int = 0
    recovery_count: int = 0
    first_failed_at: datetime | None = None
    first_recovered_at: datetime | None = None
    has_open_episode: bool = False


@dataclass(frozen=True)
class BeatOutcome:
    checked_at: datetime
    ok: bool
    error_class: str = "none"
    # Only consulted when retry_only_on_status_code_failure is enabled.
    is_status_code_failure: bool = False
    maintenance: bool = False


@dataclass(frozen=True)
class OpenEpisode:
    started_at: datetime
    cause_error_class: str


@dataclass(frozen=True)
class CloseEpisode:
    ended_at: datetime


@dataclass(frozen=True)
class RecordFlip:
    from_status: Status
    to_status: Status


@dataclass(frozen=True)
class MarkFlapping:
    flap_count: int
    window_seconds: int


Effect = OpenEpisode | CloseEpisode | RecordFlip | MarkFlapping


@dataclass(frozen=True)
class Transition:
    state: ProbeState
    heartbeat_status: Status
    important: bool
    effects: tuple[Effect, ...] = ()


def apply(
    state: ProbeState,
    rules: Rules,
    beat: BeatOutcome,
    *,
    flips_in_window: int = 0,
    is_first_beat: bool = False,
) -> Transition:
    """Compute the next state and the effects the caller must persist."""
    transition = _apply(state, rules, beat, flips_in_window)
    if is_first_beat and not transition.important:
        return replace(transition, important=True)
    return transition


def _apply(
    state: ProbeState,
    rules: Rules,
    beat: BeatOutcome,
    flips_in_window: int,
) -> Transition:
    if beat.maintenance:
        return _on_maintenance(state)
    if beat.ok:
        return _on_success(state, rules, beat.checked_at)
    return _on_failure(state, rules, beat, flips_in_window)


def _on_maintenance(state: ProbeState) -> Transition:
    if state.status == Status.MAINTENANCE:
        return Transition(
            state=replace(state, status=Status.MAINTENANCE),
            heartbeat_status=Status.MAINTENANCE,
            important=False,
        )
    # Entering maintenance clears transient counters but keeps an open episode:
    # the maintenance overlap is excluded from availability separately.
    new_state = replace(
        state,
        status=Status.MAINTENANCE,
        retries=0,
        confirmation_count=0,
        recovery_count=0,
        first_failed_at=None,
        first_recovered_at=None,
    )
    return Transition(
        state=new_state,
        heartbeat_status=Status.MAINTENANCE,
        important=(state.status, Status.MAINTENANCE) in _IMPORTANT_TRANSITIONS,
    )


def _on_success(state: ProbeState, rules: Rules, checked_at: datetime) -> Transition:
    if state.status == Status.DOWN:
        first_recovered_at = state.first_recovered_at or checked_at
        count = state.recovery_count + 1
        elapsed = (checked_at - first_recovered_at).total_seconds()
        recovered = count >= rules.recovery_m or (
            rules.recovery_t > 0 and elapsed >= rules.recovery_t
        )
        if not recovered:
            return Transition(
                state=replace(
                    state,
                    recovery_count=count,
                    first_recovered_at=first_recovered_at,
                ),
                heartbeat_status=Status.DOWN,
                important=False,
            )
        effects: list[Effect] = []
        if state.has_open_episode:
            effects.append(CloseEpisode(ended_at=checked_at))
        effects.append(RecordFlip(from_status=Status.DOWN, to_status=Status.UP))
        return Transition(
            state=ProbeState(status=Status.UP),
            heartbeat_status=Status.UP,
            important=True,
            effects=tuple(effects),
        )

    if state.status == Status.PENDING:
        # Recovered before the failure was confirmed: no episode was created.
        return Transition(
            state=ProbeState(status=Status.UP),
            heartbeat_status=Status.UP,
            important=False,
        )

    if state.status == Status.MAINTENANCE:
        effects = []
        if state.has_open_episode:
            effects.append(CloseEpisode(ended_at=checked_at))
        effects.append(RecordFlip(from_status=Status.MAINTENANCE, to_status=Status.UP))
        return Transition(
            state=ProbeState(status=Status.UP),
            heartbeat_status=Status.UP,
            important=True,
            effects=tuple(effects),
        )

    return Transition(
        state=ProbeState(status=Status.UP),
        heartbeat_status=Status.UP,
        important=False,
    )


def _on_failure(
    state: ProbeState,
    rules: Rules,
    beat: BeatOutcome,
    flips_in_window: int,
) -> Transition:
    if state.status == Status.DOWN:
        # A failure during the recovery observation resets the counter.
        return Transition(
            state=replace(state, recovery_count=0, first_recovered_at=None),
            heartbeat_status=Status.DOWN,
            important=False,
        )

    first_failed_at = state.first_failed_at or beat.checked_at

    retry_eligible = not rules.retry_only_on_status_code_failure or beat.is_status_code_failure
    if state.retries < rules.max_retries and retry_eligible:
        return Transition(
            state=replace(
                state,
                status=Status.PENDING,
                retries=state.retries + 1,
                first_failed_at=first_failed_at,
            ),
            heartbeat_status=Status.PENDING,
            important=False,
        )

    confirmation_count = state.confirmation_count + 1
    elapsed = (beat.checked_at - first_failed_at).total_seconds()
    confirmed = confirmation_count >= rules.confirmation_k or (
        rules.confirmation_t > 0 and elapsed >= rules.confirmation_t
    )
    if not confirmed:
        return Transition(
            state=replace(
                state,
                status=Status.PENDING,
                confirmation_count=confirmation_count,
                first_failed_at=first_failed_at,
            ),
            heartbeat_status=Status.PENDING,
            important=False,
        )

    effects: list[Effect] = []
    if not state.has_open_episode:
        effects.append(OpenEpisode(started_at=first_failed_at, cause_error_class=beat.error_class))
    effects.append(RecordFlip(from_status=state.status, to_status=Status.DOWN))

    flap_count = flips_in_window + 1
    if flap_count >= rules.flap_threshold:
        effects.append(
            MarkFlapping(
                flap_count=flap_count,
                window_seconds=rules.flap_window_seconds,
            )
        )

    return Transition(
        state=ProbeState(
            status=Status.DOWN,
            has_open_episode=True,
            retries=state.retries,
            confirmation_count=confirmation_count,
        ),
        heartbeat_status=Status.DOWN,
        important=(state.status, Status.DOWN) in _IMPORTANT_TRANSITIONS,
        effects=tuple(effects),
    )
