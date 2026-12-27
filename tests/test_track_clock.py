"""The identified track's length and position on the receiver's clock."""
from __future__ import annotations

import time
from unittest.mock import patch

import pytest

import autostream_runtime as runtime
from autostream_audio_monitor import _track_clock
from autostream_nowplaying import FALLBACK_LENGTH_SECONDS, Progress, TrackClock
from test_p6_nowplaying import TestProgressUpdates as _Progress
from test_track_id_core import _make_service, _make_monitor, _run_worker_sync
from track_id.models import TrackIdentificationResult

SAMPLE_SECONDS = 15.0


def _result(**values):
    return TrackIdentificationResult(
        matched=True, title="Song", artist="Artist",
        **{"offset_seconds": 60.0, "length_seconds": 200.0, **values})


@pytest.fixture
def monitor():
    mon = _make_monitor()
    yield mon
    runtime._track_id_service = None


def _identify(mon, result, refresh=600):
    svc = _make_service(refresh=refresh)
    svc.identify.return_value = result
    runtime._track_id_service = svc
    rate = 16000
    _run_worker_sync(mon, pcm=bytes(int(rate * 2 * SAMPLE_SECONDS)), rate=rate)
    return mon._ti_next_attempt - time.time()


def test_the_clock_starts_where_the_sample_places_it():
    clock = _track_clock(_result(time_skew=0.01), 1000.0)
    assert clock.started_at == pytest.approx(1000 - 60 / 1.01)
    assert clock.ends_at == pytest.approx(1000 + 140 / 1.01)
    assert clock.progress(1000.0) == Progress(pytest.approx(60.0), 200.0)


@pytest.mark.parametrize("values", [
    {"offset_seconds": None}, {"length_seconds": None}, {"offset_seconds": 200.0},
])
def test_no_clock_without_a_believable_length_and_position(values):
    assert _track_clock(_result(**values), 1000.0) is None


def test_a_match_sets_the_clock_and_looks_again_after_the_end(monitor):
    in_seconds = _identify(monitor, _result())
    assert in_seconds == pytest.approx(200 - 60 - SAMPLE_SECONDS + 5, abs=1.0)
    assert monitor._ti_heard_from == pytest.approx(time.time() + in_seconds - 5, abs=1.0)
    progress = monitor._current_nowplaying.clock.progress(time.monotonic())
    assert progress == Progress(pytest.approx(60 + SAMPLE_SECONDS, abs=1.0), 200.0)


def test_a_match_tells_the_page_when_the_track_began_and_its_length(monitor):
    _identify(monitor, _result())
    assert monitor._ti_snapshot.began_at == pytest.approx(time.time() - 60 - SAMPLE_SECONDS, abs=1.0)
    assert monitor._ti_snapshot.length_seconds == 200.0
    _identify(monitor, _result(length_seconds=None))
    assert monitor._ti_snapshot.began_at is None and monitor._ti_snapshot.length_seconds is None


def test_a_sooner_refresh_wins(monitor):
    assert _identify(monitor, _result(), refresh=60) < 80


def test_a_recheck_moves_the_clock_without_publishing_the_track_again(monitor):
    _identify(monitor, _result())
    monitor._nowplaying_publisher.publish_refresh.reset_mock()
    before = monitor._current_nowplaying.clock
    _identify(monitor, _result(offset_seconds=90.0))
    assert monitor._current_nowplaying.clock.started_at == pytest.approx(before.started_at - 30, abs=1.0)
    monitor._nowplaying_publisher.publish_refresh.assert_not_called()


def test_a_track_change_drops_the_clock(monitor):
    _identify(monitor, _result())
    monitor._on_possible_track_change(1)
    assert monitor._current_nowplaying.clock is None


def _update(pub, now, clock, source="input1", block=None):
    with patch("autostream_nowplaying.time.monotonic", return_value=now):
        pub.update_progress(source, block, 48000, clock)


def test_the_receiver_follows_the_track_and_then_the_session_again():
    pub = _Progress._publisher(100.0)
    _update(pub, 100.0, None)
    _update(pub, 130.0, TrackClock(started_at=90.0, length_s=200.0))
    _update(pub, 300.0, TrackClock(started_at=90.3, length_s=200.0))
    _update(pub, 310.0, None)
    assert [p for p, _ in _Progress._sent(pub)] == [
        Progress(0.0, FALLBACK_LENGTH_SECONDS), Progress(40.0, 200.0), Progress(210.0, FALLBACK_LENGTH_SECONDS)]


def test_a_replay_keeps_the_recordings_clock():
    pub = _Progress._publisher(100.0)
    _update(pub, 100.0, TrackClock(90.0, 200.0), source="replay", block=_Progress._replay(10.0))
    assert [p for p, _ in _Progress._sent(pub)] == [Progress(10.0, 1200.0)]
