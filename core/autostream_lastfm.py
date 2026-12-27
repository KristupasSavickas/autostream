"""autostream_lastfm.py

The Last.fm account plays are reported to.

The API key and shared secret identify the application, not the user. They come
from the environment autostream is started with, or else from the user, who
made an application of their own. The user signs in on Last.fm's own page. The
session key that yields, and a key the user entered, are kept in a file
readable by the service user only.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import secrets
import threading
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlencode

import requests

from autostream_sysutils import atomic_write_file

API_URL = "https://ws.audioscrobbler.com/2.0/"
AUTH_URL = "https://www.last.fm/api/auth/"
CALLBACK_PATH = "/lastfm/callback"
STATE_PATH = Path("/var/lib/autostream/lastfm.json")
API_KEY_ENV = "AUTOSTREAM_LASTFM_API_KEY"
SHARED_SECRET_ENV = "AUTOSTREAM_LASTFM_SHARED_SECRET"

TIMEOUT_SECONDS = 10.0

# Last.fm error codes that mean the user has to sign in again.
SESSION_ERRORS = frozenset({4, 9})
# ... that a sign-in token is not valid,
TOKEN_ERRORS = frozenset({4, 14, 15})
# ... and that the application's key or secret is wrong.
APPLICATION_ERRORS = frozenset({10, 13, 26})

_KEY = re.compile(r"[0-9a-f]{32}")
_ORIGIN = re.compile(r"https?://[A-Za-z0-9.\-\[\]:]+")

_log = logging.getLogger(__name__)


class LastFmError(Exception):
    """Last.fm refused a call. *code* is its error number, 0 when it gave none."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Track:
    artist: str
    title: str
    album: str = ""
    length_seconds: Optional[float] = None

    def params(self) -> dict:
        params = {"artist": self.artist, "track": self.title}
        if self.album:
            params["album"] = self.album
        if self.length_seconds:
            params["duration"] = str(round(self.length_seconds))
        return params


def _read_state(path: Path) -> dict:
    try:
        return dict(json.loads(path.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, TypeError) as exc:
        _log.error("lastfm: %s unreadable: %s", path.name, type(exc).__name__)
        return {}


def _sign(params: dict, secret: str) -> str:
    text = "".join(f"{name}{params[name]}" for name in sorted(params))
    return hashlib.md5((text + secret).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Application:
    api_key: str = ""
    shared_secret: str = ""

    def __bool__(self) -> bool:
        return bool(self.api_key and self.shared_secret)


class LastFm:
    def __init__(self, supplied: Application, state_path: Path = STATE_PATH) -> None:
        stored = _read_state(state_path)
        self._supplied = supplied
        self._entered = Application(**stored.get("application", {}))
        self._account = stored.get("account", {})
        self._state_path = state_path
        self._lock = threading.Lock()
        self._sign_in = ""
        self.on_inactive: Callable[[], None] = lambda: None     # called when plays are no longer to be reported

    @property
    def _application(self) -> Application:
        return self._supplied or self._entered

    @property
    def configured(self) -> bool:
        """Whether there is an application to sign in to."""
        return bool(self._application)

    @property
    def active(self) -> bool:
        """Whether plays are to be reported."""
        return self.configured and bool(self._account.get("session_key")) and self._account.get("enabled", True)

    def status(self) -> dict:
        with self._lock:
            return {
                "configured": self.configured,
                "key_supplied": bool(self._supplied),
                "username": self._account.get("username", "") if self._account.get("session_key") else "",
                "enabled": self.active,
                "error": self._account.get("error", ""),
            }

    def enter_application(self, api_key: str, shared_secret: str) -> None:
        """Keep the key of the user's own application once Last.fm accepts it."""
        if self._supplied:
            raise ValueError("autostream was started with an API key")
        if not (_KEY.fullmatch(api_key) and _KEY.fullmatch(shared_secret)):
            raise ValueError("Invalid API key or shared secret")
        entered = Application(api_key, shared_secret)
        try:
            # No such token exists; the key and the signature are checked first.
            self._call("auth.getSession", {"token": "0" * 32}, entered)
        except LastFmError as exc:
            if exc.code in APPLICATION_ERRORS:
                raise ValueError("Invalid API key or shared secret") from None
            if exc.code not in TOKEN_ERRORS:
                raise
        with self._lock:
            self._entered = entered
            self._account = {}
            self._save()

    def forget_application(self) -> None:
        with self._lock:
            self._entered = Application()
            self._account = {}
            self._save()

    def begin_connect(self, origin: str) -> str:
        """The Last.fm page that asks the user, who then returns to *origin*."""
        if not self.configured:
            raise ValueError("No Last.fm API key")
        if not _ORIGIN.fullmatch(origin):
            raise ValueError("Invalid page address")
        with self._lock:
            self._sign_in = secrets.token_urlsafe(16)
            callback = f"{origin}{CALLBACK_PATH}?{urlencode({'state': self._sign_in})}"
        return f"{AUTH_URL}?{urlencode({'api_key': self._application.api_key, 'cb': callback})}"

    def finish_connect(self, state: str, token: str) -> None:
        """Trade the token Last.fm sent the browser back with for a session key.
        *state* must be the one begin_connect() handed out; it works once."""
        with self._lock:
            expected, self._sign_in = self._sign_in, ""
        if not expected or not secrets.compare_digest(expected.encode(), state.encode()):
            raise ValueError("This sign-in was not started here")
        session = self._call("auth.getSession", {"token": token})["session"]
        with self._lock:
            self._account = {"session_key": session["key"], "username": session["name"], "enabled": True}
            self._save()
        _log.info("lastfm: account connected")

    def set_enabled(self, enabled: bool) -> None:
        with self._lock:
            self._account["enabled"] = enabled
            self._save()

    def set_error(self, message: str) -> None:
        """Show why a sign-in failed; a connected account is left as it is."""
        with self._lock:
            if not self._account.get("session_key"):
                self._account = {"error": message}
                self._save()

    def disconnect(self) -> None:
        with self._lock:
            self._account = {}
            self._save()
        _log.info("lastfm: account disconnected")

    def send_now_playing(self, track: Track) -> None:
        self._report("track.updateNowPlaying", track.params())

    def is_playing_loved(self) -> bool:
        """Whether the user loves the track Last.fm lists as now playing. Asked
        without its name, as Last.fm may list it under a corrected one.
        (track.getInfo should tell, but answers nothing when asked about a user.)"""
        reply = self._report("user.getRecentTracks", {
            "user": self._account.get("username", ""), "limit": "1", "extended": "1"})
        recent = reply["recenttracks"]["track"] if reply else []
        return any("@attr" in entry and entry["loved"] == "1"
                   for entry in (recent if isinstance(recent, list) else [recent]))

    def send_love(self, track: Track, loved: bool) -> bool:
        """Returns whether Last.fm took it."""
        method = "track.love" if loved else "track.unlove"
        return self._report(method, {"artist": track.artist, "track": track.title}) is not None

    def send_play(self, track: Track, started_at: float) -> bool:
        """Returns whether Last.fm took the play."""
        fields = {**track.params(), "timestamp": str(int(started_at))}
        reply = self._report("track.scrobble", {f"{name}[0]": value for name, value in fields.items()})
        taken = reply is not None and int(reply["scrobbles"]["@attr"]["accepted"]) == 1
        if reply is not None and not taken:
            _log.warning("lastfm: play ignored")
        return taken

    def profile(self) -> Optional[dict]:
        """The connected user's picture ("" for none) and number of plays."""
        reply = self._report("user.getInfo", {})
        if reply is None:
            return None
        user = reply["user"]
        pictures = {image["size"]: image["#text"] for image in user["image"]}
        return {"picture": pictures.get("large", ""), "plays": int(user["playcount"])}

    def _report(self, method: str, params: dict) -> Optional[dict]:
        """Ask once on the user's behalf. Blocks on the network; what fails is
        logged and lost, and the answer is None."""
        session_key = self._account.get("session_key")
        if not session_key:
            return None
        try:
            return self._call(method, {**params, "sk": session_key})
        except requests.RequestException as exc:
            _log.warning("lastfm: %s not sent: %s", method, type(exc).__name__)
        except LastFmError as exc:
            _log.warning("lastfm: %s refused, error %d: %s", method, exc.code, exc)
            if exc.code in SESSION_ERRORS:
                self._end_session(session_key, str(exc))
        return None

    def _end_session(self, session_key: str, error: str) -> None:
        with self._lock:
            if self._account.get("session_key") == session_key:
                self._account = {"error": error}
                self._save()

    def _save(self) -> None:
        state = {"application": asdict(self._entered), "account": self._account}
        atomic_write_file(self._state_path, lambda f: json.dump(state, f), mode=0o600)
        if not self.active:
            self.on_inactive()

    def _call(self, method: str, params: dict, application: Optional[Application] = None) -> dict:
        application = application or self._application
        params = {**params, "method": method, "api_key": application.api_key}
        params["api_sig"] = _sign(params, application.shared_secret)
        params["format"] = "json"
        reply = requests.post(API_URL, data=params, timeout=TIMEOUT_SECONDS)
        try:
            body = reply.json()
        except ValueError:
            reply.raise_for_status()
            raise LastFmError(0, "Last.fm sent an unreadable answer") from None
        if "error" in body:
            raise LastFmError(int(body["error"]), str(body.get("message", "")))
        return body


_client: Optional[LastFm] = None
_client_lock = threading.Lock()


def client() -> LastFm:
    """The process's one Last.fm account."""
    global _client
    with _client_lock:
        if _client is None:
            _client = LastFm(Application(os.environ.get(API_KEY_ENV, ""), os.environ.get(SHARED_SECRET_ENV, "")))
        return _client
