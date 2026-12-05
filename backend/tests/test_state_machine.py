"""Table-driven tests for the anti-false-positive state machine."""

from datetime import UTC, datetime, timedelta

import pytest

from apps.probes.enums import Status
from engine.state_machine import (
    BeatOutcome,
    CloseEpisode,
    MarkFlapping,
    OpenEpisode,
    ProbeState,
    RecordFlip,
    Rules,
    apply,
)

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


def beat(seconds: int = 0, *, ok: bool = False, **kwargs) -> BeatOutcome:
    return BeatOutcome(checked_at=NOW + timedelta(seconds=seconds), ok=ok, **kwargs)


def test_first_failure_enters_confirmation_without_episode():
    transition = apply(ProbeState(), Rules(confirmation_k=2), beat(error_class="timeout"))

    assert transition.heartbeat_status == Status.PENDING
    assert transition.state.confirmation_count == 1
    assert transition.state.first_failed_at == NOW
    assert transition.effects == ()
    assert not transition.important


def test_second_failure_opens_episode_at_first_failure_time():
    state = ProbeState(
        status=Status.PENDING,
        confirmation_count=1,
        first_failed_at=NOW - timedelta(seconds=60),
    )

    transition = apply(state, Rules(confirmation_k=2), beat(error_class="http_status"))

    assert transition.heartbeat_status == Status.DOWN
    assert transition.important
    opened = [effect for effect in transition.effects if isinstance(effect, OpenEpisode)]
    assert len(opened) == 1
    assert opened[0].started_at == NOW - timedelta(seconds=60)
    assert opened[0].cause_error_class == "http_status"
    assert transition.state.has_open_episode


def test_confirmation_k_one_opens_episode_immediately():
    transition = apply(ProbeState(status=Status.UP), Rules(confirmation_k=1), beat())

    assert transition.heartbeat_status == Status.DOWN
    assert any(isinstance(effect, OpenEpisode) for effect in transition.effects)


def test_retry_phase_precedes_confirmation():
    rules = Rules(max_retries=1, confirmation_k=1)
    first = apply(ProbeState(status=Status.UP), rules, beat())
    assert first.heartbeat_status == Status.PENDING
    assert first.state.retries == 1
    assert first.state.confirmation_count == 0
    assert first.effects == ()

    second = apply(first.state, rules, beat(seconds=60))
    assert second.heartbeat_status == Status.DOWN
    assert second.state.retries == 1
    assert any(isinstance(effect, OpenEpisode) for effect in second.effects)


def test_assertion_failures_skip_retries_when_configured():
    rules = Rules(max_retries=3, retry_only_on_status_code_failure=True, confirmation_k=2)

    transition = apply(
        ProbeState(status=Status.UP),
        rules,
        beat(is_status_code_failure=False),
    )

    assert transition.state.retries == 0
    assert transition.state.confirmation_count == 1
    assert transition.heartbeat_status == Status.PENDING


def test_success_during_confirmation_recovers_without_episode():
    state = ProbeState(status=Status.PENDING, confirmation_count=1, first_failed_at=NOW)

    transition = apply(state, Rules(), beat(seconds=30, ok=True))

    assert transition.heartbeat_status == Status.UP
    assert transition.effects == ()
    assert transition.state.confirmation_count == 0


def test_recovery_requires_m_successes_and_closes_episode():
    rules = Rules(recovery_m=2)
    state = ProbeState(status=Status.DOWN, has_open_episode=True)

    first = apply(state, rules, beat(seconds=60, ok=True))
    assert first.heartbeat_status == Status.DOWN
    assert first.state.recovery_count == 1

    second = apply(first.state, rules, beat(seconds=120, ok=True))
    assert second.heartbeat_status == Status.UP
    assert second.important
    assert any(isinstance(effect, CloseEpisode) for effect in second.effects)
    assert any(isinstance(effect, RecordFlip) for effect in second.effects)
    assert not second.state.has_open_episode


def test_failure_during_recovery_resets_counter():
    state = ProbeState(
        status=Status.DOWN,
        has_open_episode=True,
        recovery_count=1,
        first_recovered_at=NOW,
    )

    transition = apply(state, Rules(recovery_m=2), beat(seconds=10, ok=False))

    assert transition.heartbeat_status == Status.DOWN
    assert transition.state.recovery_count == 0
    assert transition.state.first_recovered_at is None


def test_maintenance_beats_do_not_create_episodes():
    enter = apply(ProbeState(status=Status.UP), Rules(), beat(ok=True, maintenance=True))
    assert enter.heartbeat_status == Status.MAINTENANCE
    assert enter.important
    assert enter.effects == ()

    stay = apply(enter.state, Rules(), beat(seconds=60, ok=True, maintenance=True))
    assert stay.heartbeat_status == Status.MAINTENANCE
    assert not stay.important


def test_leaving_maintenance_with_success_closes_open_episode():
    state = ProbeState(status=Status.MAINTENANCE, has_open_episode=True)

    transition = apply(state, Rules(), beat(seconds=60, ok=True))

    assert transition.heartbeat_status == Status.UP
    assert transition.important
    assert any(isinstance(effect, CloseEpisode) for effect in transition.effects)


def test_flapping_marked_when_window_threshold_reached():
    state = ProbeState(
        status=Status.PENDING,
        confirmation_count=1,
        first_failed_at=NOW - timedelta(seconds=60),
    )

    transition = apply(
        state,
        Rules(confirmation_k=2, flap_threshold=3, flap_window_seconds=600),
        beat(),
        flips_in_window=2,
    )

    flapping = [effect for effect in transition.effects if isinstance(effect, MarkFlapping)]
    assert len(flapping) == 1
    assert flapping[0].flap_count == 3
    assert flapping[0].window_seconds == 600


def test_first_beat_is_always_important():
    transition = apply(ProbeState(), Rules(), beat(), is_first_beat=True)
    assert transition.important


@pytest.mark.parametrize("previous", [Status.UP, Status.PENDING, Status.MAINTENANCE])
def test_any_failure_after_confirmation_records_flip(previous):
    state = ProbeState(
        status=previous,
        confirmation_count=1,
        first_failed_at=NOW - timedelta(seconds=60),
    )

    transition = apply(state, Rules(confirmation_k=2), beat())

    flips = [effect for effect in transition.effects if isinstance(effect, RecordFlip)]
    assert len(flips) == 1
    assert flips[0].from_status == previous
    assert flips[0].to_status == Status.DOWN
