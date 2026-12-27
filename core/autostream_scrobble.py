"""autostream_scrobble.py

Decides when an identified track counts as a play.

One match is not enough: a sample can match the wrong song. A track is
scrobbled at the first later match that names it again at the position it
should have reached, once it has been heard for half its length or for four
minutes, whichever comes first (Last.fm's rule). on_match() says how soon to
look again, so that match falls when the play is due, and then just after the
track should have ended.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Callable, Optional

from autostream_lastfm import LastFm, Track

MIN_LENGTH_SECONDS = 30.0
MAX_NEEDED_SECONDS = 240.0
SAME_PLAY_TOLERANCE_SECONDS = 10.0


@dataclass
class _Play:
    track: Track
    started_at: float
    heard_from: float
    speed: float
    scrobbled: bool = False

    @property
    def ends_at(self) -> Optional[float]:
        length = self.track.length_seconds
        return self.started_at + length / self.speed if length else None

    @property
    def due_at(self) -> Optional[float]:
        """When the play counts, or None when it never will."""
        length = self.track.length_seconds
        if length is None:
            return self.heard_from + MAX_NEEDED_SECONDS
        if length <= MIN_LENGTH_SECONDS:
            return None
        due = self.heard_from + min(length / 2, MAX_NEEDED_SECONDS) / self.speed
        return due if due < self.ends_at else None


class Scrobbler:
    def __init__(self, lastfm: LastFm, submit: Callable) -> None:
        """*submit(key, function, *arguments)* runs a function in the background."""
        self._lastfm = lastfm
        self._submit = submit
        self._lock = threading.Lock()
        self._plays: dict[int, _Play] = {}

    def reset(self, input_index: int) -> None:
        """The input starts afresh: nothing heard before counts."""
        with self._lock:
            self._plays.pop(input_index, None)

    def on_match(
        self, input_index: int, result, *, sample_start: float, now: float, audible_from: float,
    ) -> Optional[float]:
        """Take one identification result whose sample began at *sample_start*;
        the input was already audible at *audible_from*. Returns the seconds
        after *now* at which the next match is useful, or None for no wish."""
        if not self._lastfm.active or not (result.title and result.artist):
            return None
        speed = 1.0 + result.time_skew
        position = result.offset_seconds
        started_at = audible_from if position is None else sample_start - position / speed

        with self._lock:
            play = self._plays.get(input_index)
            if play is None or not self._continues(play, result, started_at):
                play = self._start(input_index, result, started_at, audible_from, speed)
            elif not play.scrobbled and play.due_at is not None and now >= play.due_at:
                play.scrobbled = True
                self._submit("lastfm-play", self._lastfm.send_play, play.track, play.heard_from)
            return self._next_look(play, now, window=now - sample_start)

    @staticmethod
    def _continues(play: _Play, result, started_at: float) -> bool:
        if (play.track.artist, play.track.title) != (result.artist, result.title):
            return False
        return (result.offset_seconds is None
                or abs(play.started_at - started_at) <= SAME_PLAY_TOLERANCE_SECONDS)

    def _start(self, input_index: int, result, started_at: float, audible_from: float, speed: float) -> _Play:
        previous = self._plays.get(input_index)
        if previous is not None and not previous.scrobbled:
            # The earlier match may have been wrong; the sound was this track's.
            audible_from = min(audible_from, previous.heard_from)
        play = _Play(
            track=Track(result.artist, result.title, result.album, result.length_seconds),
            started_at=started_at,
            heard_from=max(started_at, audible_from),
            speed=speed,
        )
        self._plays[input_index] = play
        self._submit("lastfm-now-playing", self._lastfm.send_now_playing, play.track)
        return play

    @staticmethod
    def _next_look(play: _Play, now: float, window: float) -> Optional[float]:
        """When the play is due, or once a whole sample of the next track fits."""
        looks = [] if play.scrobbled else [play.due_at]
        if play.ends_at is not None:
            looks.append(play.ends_at + window)
        ahead = [at - now for at in looks if at is not None and at > now]
        return min(ahead, default=None)
