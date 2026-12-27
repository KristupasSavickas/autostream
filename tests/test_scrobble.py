"""When an identified track counts as a Last.fm play."""
from __future__ import annotations

import pytest

from autostream_scrobble import Scrobbler
from track_id.models import TrackIdentificationResult

START = 1_000_000.0
WINDOW = 15.0
LEAD_IN = 10.0


class FakeLastFm:
    def __init__(self):
        self.active = True
        self.now_playing = []
        self.plays = []

    def send_now_playing(self, track):
        self.now_playing.append(track.title)

    def send_play(self, track, started_at):
        self.plays.append((track.title, started_at))


@pytest.fixture
def lastfm():
    return FakeLastFm()


@pytest.fixture
def match(lastfm):
    """Match *title* at *now*, for a track that began at *track_start*."""
    scrobbler = Scrobbler(lastfm, lambda key, send, *args: send(*args))

    def _match(now, title="Song", track_start=START, length=200.0, skew=0.0, offset=True):
        sample_start = now - WINDOW
        return scrobbler.on_match(
            1,
            TrackIdentificationResult(
                matched=True, title=title, artist="Artist", length_seconds=length, time_skew=skew,
                offset_seconds=(sample_start - track_start) * (1 + skew) if offset else None),
            sample_start=sample_start, now=now, audible_from=sample_start - LEAD_IN)

    _match.scrobbler = scrobbler
    return _match


def test_a_play_counts_at_half_length_and_only_once(match, lastfm):
    assert match(START + 25) == pytest.approx(75)
    assert lastfm.now_playing == ["Song"] and lastfm.plays == []

    assert match(START + 100) is None
    match(START + 150)

    assert lastfm.plays == [("Song", START)]
    assert lastfm.now_playing == ["Song"]


def test_a_long_track_counts_after_four_minutes(match, lastfm):
    assert match(START + 25, length=1200.0) == pytest.approx(215)
    match(START + 239, length=1200.0)
    assert lastfm.plays == []

    match(START + 240, length=1200.0)
    assert lastfm.plays == [("Song", START)]


def test_an_unknown_length_uses_four_minutes(match, lastfm):
    assert match(START + 25, length=None) == pytest.approx(215)
    match(START + 240, length=None)
    assert lastfm.plays == [("Song", START)]


def test_one_wrong_match_is_never_scrobbled_and_costs_the_real_song_nothing(match, lastfm):
    match(START + 25, title="Wrong", track_start=START - 60)
    match(START + 95)
    match(START + 105)
    assert lastfm.plays == [("Song", START)]


def test_the_same_title_at_another_position_is_another_play(match, lastfm):
    match(START + 25)
    match(START + 100)
    second = START + 200
    match(second + 25, track_start=second)
    match(second + 100, track_start=second)
    assert lastfm.plays == [("Song", START), ("Song", second)]


def test_a_needle_dropped_late_counts_from_there(match, lastfm):
    dropped = START + 80
    assert match(dropped + 25) == pytest.approx(75)
    match(dropped + 50)
    assert lastfm.plays == []
    match(dropped + 100)
    assert lastfm.plays == [("Song", dropped)]


def test_too_little_left_or_too_short_never_counts(match, lastfm):
    assert match(START + 175) is None
    match(START + 195)
    match(START + 26, title="Short", length=30.0)
    match(START + 29, title="Short", length=30.0)
    assert lastfm.plays == []


def test_a_play_already_due_waits_for_a_fresh_sample(match, lastfm):
    assert match(START + 25, length=45.0) == pytest.approx(WINDOW)
    match(START + 25 + WINDOW, length=45.0)
    assert lastfm.plays == [("Song", START)]


def test_turntable_speed_error_does_not_split_a_play(match, lastfm):
    match(START + 25, length=1200.0, skew=0.01)
    match(START + 1100, length=1200.0, skew=0.01)
    assert lastfm.plays == [("Song", START)]


def test_without_a_position_the_title_decides(match, lastfm):
    match(START + 25, offset=False)
    match(START + 100, offset=False)
    assert lastfm.plays == [("Song", START)]


def test_a_new_session_starts_afresh(match, lastfm):
    match(START + 25)
    match.scrobbler.reset(1)
    match(START + 100)
    assert lastfm.plays == []


def test_nothing_is_asked_or_kept_while_off(match, lastfm):
    lastfm.active = False
    assert match(START + 25) is None
    assert lastfm.now_playing == []
