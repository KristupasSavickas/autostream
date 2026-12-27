"""autostream_scrobble.py

Decides when an identified track counts as a play.

One match is not enough: a sample can match the wrong song. A track is
scrobbled at the first later match that names it again at the position it
should have reached, once it has been heard for half its length or for four
minutes, whichever comes first (Last.fm's rule). on_match() says how soon to
look again, so that match falls when the play is due.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Callable, Optional

import autostream_runtime as runtime
from autostream_intents.table import Intent, Outcome, bind
from autostream_lastfm import LastFm, Track
from autostream_state import ScrobbleView

MIN_LENGTH_SECONDS = 30.0
MAX_NEEDED_SECONDS = 240.0
SAME_PLAY_TOLERANCE_SECONDS = 10.0


@dataclass
class _Play:
    track: Track
    started_at: float
    heard_from: float
    speed: float
    sent: bool = False
    state: str = ""
    loved: Optional[bool] = None            # None: not known yet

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
    def __init__(self, lastfm: LastFm, submit: Callable, publish: Callable) -> None:
        """*submit(key, function, *arguments)* runs a function in the background.
        *publish(input_index, view)* shows a play and returns the change to deliver."""
        self._lastfm = lastfm
        self._submit = submit
        self._publish = publish
        self._lock = threading.Lock()
        self._plays: dict[int, _Play] = {}
        lastfm.on_inactive = self.reset_all

    def reset(self, input_index: int):
        """The input starts afresh: nothing heard before counts. Returns the
        change for the caller to deliver."""
        with self._lock:
            self._plays.pop(input_index, None)
            return self._publish(input_index, None)

    def reset_all(self) -> None:
        for input_index in list(self._plays):
            self.reset(input_index).notify()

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
            new = play is None or not self._continues(play, result, started_at)
            if new:
                play = self._start(input_index, result, started_at, audible_from, speed)
            due = not (new or play.sent) and play.due_at is not None and now >= play.due_at
            play.sent |= due
        if new:
            self._show(input_index)
            self._submit("lastfm-now-playing", self._announce, input_index, play)
        elif due:
            self._submit("lastfm-play", self._send_play, input_index, play)
        if play.sent or play.due_at is None:
            return None
        # Never sooner than a whole new sample: the same sound would only repeat itself.
        return max(play.due_at, now + (now - sample_start)) - now

    def love(self, input_index: int, loved: bool) -> bool:
        """Love the input's track, or no longer. Shown at once, and taken back if
        Last.fm refuses. Returns False with no track, or one still being sent."""
        play = self._plays.get(input_index)
        if play is None:
            return False
        before, play.loved = play.loved, loved
        if not self._submit("lastfm-love", self._send_love, input_index, play, loved):
            play.loved = before
            return False
        self._show(input_index)
        return True

    def _announce(self, input_index: int, play: _Play) -> None:
        self._lastfm.send_now_playing(play.track)
        loved = self._lastfm.is_playing_loved()
        if play.loved is None:
            play.loved = loved
            self._show(input_index)

    def _send_love(self, input_index: int, play: _Play, loved: bool) -> None:
        if not self._lastfm.send_love(play.track, loved):
            play.loved = not loved
            self._show(input_index)

    def _send_play(self, input_index: int, play: _Play) -> None:
        play.state = "scrobbled" if self._lastfm.send_play(play.track, play.heard_from) else "failed"
        self._show(input_index)

    def _show(self, input_index: int) -> None:
        with self._lock:
            play = self._plays.get(input_index)
            change = self._publish(input_index, ScrobbleView(play.state, bool(play.loved)) if play else None)
        change.notify()

    @staticmethod
    def _continues(play: _Play, result, started_at: float) -> bool:
        if (play.track.artist, play.track.title) != (result.artist, result.title):
            return False
        return (result.offset_seconds is None
                or abs(play.started_at - started_at) <= SAME_PLAY_TOLERANCE_SECONDS)

    def _start(self, input_index: int, result, started_at: float, audible_from: float, speed: float) -> _Play:
        previous = self._plays.get(input_index)
        if previous is not None and not previous.sent:
            # The earlier match may have been wrong; the sound was this track's.
            audible_from = min(audible_from, previous.heard_from)
        play = _Play(
            track=Track(result.artist, result.title, result.album, result.length_seconds),
            started_at=started_at,
            heard_from=max(started_at, audible_from),
            speed=speed,
        )
        play.state = "scrobbling" if play.due_at is not None else ""
        self._plays[input_index] = play
        return play


def _track_love(intent: Intent, wait: float) -> Outcome:
    scrobbler = runtime._scrobbler
    ok = scrobbler is not None and scrobbler.love(intent.args["input"], intent.args["loved"])
    return Outcome(ok=ok, error=None if ok else "no_track")


bind("track.love", _track_love, owner="autostream_scrobble")
