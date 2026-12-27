"""The Last.fm client against a fake Last.fm that checks signatures."""
from __future__ import annotations

import hashlib
import json
import stat
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, parse_qsl, urlsplit

import pytest

import autostream_lastfm
from autostream_lastfm import Application, LastFm, Track

KEY = "a" * 32
SECRET = "b" * 32
APPLICATION = Application(KEY, SECRET)
NONE = Application()
TRACK = Track("Artist & Co", "Sóng", "Album", 200.4)


class FakeServer(HTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), FakeHandler)
        self.calls = []
        self.errors = []
        self.recent = []


class FakeHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        params = dict(parse_qsl(self.rfile.read(int(self.headers["Content-Length"])).decode()))
        signature = params.pop("api_sig")
        params.pop("format")
        text = "".join(k + params[k] for k in sorted(params)) + SECRET
        self.server.calls.append(params)
        if params["api_key"] != KEY:
            body = {"error": 10, "message": "Invalid API key"}
        elif signature != hashlib.md5(text.encode()).hexdigest():
            body = {"error": 13, "message": "Invalid method signature supplied"}
        elif self.server.errors:
            body = self.server.errors.pop(0)
        elif params["method"] == "auth.getSession" and params["token"] == "0" * 32:
            body = {"error": 4, "message": "Unauthorized Token"}
        elif params["method"] == "auth.getSession":
            body = {"session": {"name": "listener", "key": "sk", "subscriber": 0}}
        elif params["method"] == "user.getInfo":
            body = {"user": {"playcount": "1234", "image": [
                {"size": "small", "#text": "https://img/s.png"}, {"size": "large", "#text": "https://img/l.png"}]}}
        elif params["method"] == "user.getRecentTracks":
            body = {"recenttracks": {"track": self.server.recent}}
        else:
            body = {"scrobbles": {"@attr": {"accepted": 1, "ignored": 0}}}
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(400 if b'"error"' in data else 200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture
def server(monkeypatch):
    fake = FakeServer()
    threading.Thread(target=fake.serve_forever, daemon=True).start()
    monkeypatch.setattr(autostream_lastfm, "API_URL", f"http://127.0.0.1:{fake.server_port}/2.0/")
    yield fake
    fake.shutdown()
    fake.server_close()


@pytest.fixture
def path(tmp_path):
    return tmp_path / "account.json"


@pytest.fixture
def account(server, path):
    lastfm = LastFm(APPLICATION, path)
    connect(lastfm)
    server.calls.clear()
    return lastfm


def connect(lastfm):
    url = lastfm.begin_connect("http://km-media")
    callback = parse_qs(urlsplit(url).query)["cb"][0]
    lastfm.finish_connect(parse_qs(urlsplit(callback).query)["state"][0], "token")
    return callback


def test_connecting_stores_the_session_privately(server, path):
    lastfm = LastFm(APPLICATION, path)
    assert not lastfm.active

    callback = connect(lastfm)

    assert callback.startswith("http://km-media/lastfm/callback?state=")
    assert lastfm.active and lastfm.status()["username"] == "listener"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert SECRET not in path.read_text()
    assert LastFm(APPLICATION, path).active


def test_without_an_application_key_nothing_works(account, path):
    lastfm = LastFm(NONE, path)
    assert not lastfm.configured and not lastfm.active
    with pytest.raises(ValueError):
        lastfm.begin_connect("http://km-media")


@pytest.mark.parametrize("origin", ["", "javascript:alert(1)", "http://km-media/path"])
def test_a_bad_return_address_is_refused(path, origin):
    with pytest.raises(ValueError):
        LastFm(APPLICATION, path).begin_connect(origin)


def test_a_sign_in_state_works_once(server, path):
    lastfm = LastFm(APPLICATION, path)
    with pytest.raises(ValueError):
        lastfm.finish_connect("", "token")
    callback = connect(lastfm)
    with pytest.raises(ValueError):
        lastfm.finish_connect(parse_qs(urlsplit(callback).query)["state"][0], "token")


def test_now_playing_and_a_play_are_sent(server, account):
    account.send_now_playing(TRACK)
    account.send_play(TRACK, 1234.9)

    now_playing, play = server.calls
    assert now_playing["method"] == "track.updateNowPlaying" and now_playing["track"] == "Sóng"
    assert play["timestamp[0]"] == "1234" and play["duration[0]"] == "200"
    assert play["artist[0]"] == "Artist & Co" and play["sk"] == "sk"


@pytest.mark.parametrize("answer", [{"error": 11, "message": "Service Offline"}, b"<html>oops"])
def test_a_play_lastfm_does_not_take_is_lost(server, account, answer):
    server.errors = [answer]
    account.send_play(TRACK, 1)
    assert account.active and len(server.calls) == 1


def test_only_an_accepted_play_counts_as_taken(server, account):
    assert account.send_play(TRACK, 1) is True
    server.errors = [{"scrobbles": {"@attr": {"accepted": 0, "ignored": 1}}}]
    assert account.send_play(TRACK, 1) is False


@pytest.mark.parametrize("loved, playing, listed, expected", [
    ("1", True, True, True), ("0", True, True, False), ("1", False, True, False), ("1", True, False, True)])
def test_the_playing_track_is_recognised_as_loved(server, account, loved, playing, listed, expected):
    entry = {"name": "Corrected", "loved": loved, **({"@attr": {"nowplaying": "true"}} if playing else {})}
    server.recent = [entry] if listed else entry
    assert account.is_playing_loved() is expected
    assert server.calls[0]["user"] == "listener"


def test_loving_and_taking_it_back(server, account):
    assert account.send_love(TRACK, True) and account.send_love(TRACK, False)
    assert [c["method"] for c in server.calls] == ["track.love", "track.unlove"]
    server.errors = [{"error": 11, "message": "Service Offline"}]
    assert not account.send_love(TRACK, True)


def test_the_profile_is_the_signed_in_users(server, account):
    assert account.profile() == {"picture": "https://img/l.png", "plays": 1234}
    assert server.calls[0]["sk"] == "sk"
    account.disconnect()
    assert account.profile() is None


def test_it_is_told_when_plays_are_no_longer_reported(server, account):
    told = []
    account.on_inactive = lambda: told.append(account.active)
    account.set_enabled(True)
    assert told == []
    account.set_enabled(False)
    account.disconnect()
    assert told == [False, False]


def test_a_play_is_lost_when_lastfm_cannot_be_reached(account, monkeypatch):
    monkeypatch.setattr(autostream_lastfm, "API_URL", "http://127.0.0.1:1/")
    account.send_play(TRACK, 1)
    assert account.active


def test_a_revoked_account_asks_to_connect_again(server, account):
    server.errors = [{"error": 9, "message": "Invalid session key"}]
    account.send_play(TRACK, 1)
    assert not account.active and account.status()["error"] == "Invalid session key"
    connect(account)
    assert account.active and account.status()["error"] == ""


def test_a_failed_sign_in_leaves_a_connected_account_alone(account):
    account.set_error("Sign-in failed")
    assert account.active and account.status()["error"] == ""


def test_disconnecting_forgets_the_account(server, account, path):
    account.disconnect()
    account.send_play(TRACK, 1)
    assert not account.active and server.calls == []


def test_an_entered_key_is_checked_and_kept(server, path):
    lastfm = LastFm(NONE, path)
    lastfm.enter_application(KEY, SECRET)
    assert lastfm.configured and not lastfm.status()["key_supplied"]
    assert stat.S_IMODE(path.stat().st_mode) == 0o600

    connect(lastfm)
    again = LastFm(NONE, path)
    assert again.active
    again.disconnect()
    assert again.configured and not again.active
    again.forget_application()
    assert not LastFm(NONE, path).configured


@pytest.mark.parametrize("key, secret", [("short", SECRET), ("", ""), ("c" * 32, SECRET), (KEY, "c" * 32)])
def test_a_wrong_key_is_not_kept(server, path, key, secret):
    lastfm = LastFm(NONE, path)
    with pytest.raises(ValueError, match="Invalid API key or shared secret"):
        lastfm.enter_application(key, secret)
    assert not lastfm.configured


def test_a_supplied_key_cannot_be_replaced(server, account):
    with pytest.raises(ValueError):
        account.enter_application(KEY, SECRET)
    assert account.active and account.status()["key_supplied"]


def test_the_key_comes_from_the_environment(monkeypatch):
    monkeypatch.setattr(autostream_lastfm, "_client", None)
    assert not autostream_lastfm.client().configured
    monkeypatch.setattr(autostream_lastfm, "_client", None)
    monkeypatch.setenv("AUTOSTREAM_LASTFM_API_KEY", KEY)
    monkeypatch.setenv("AUTOSTREAM_LASTFM_SHARED_SECRET", SECRET)
    assert autostream_lastfm.client().configured
