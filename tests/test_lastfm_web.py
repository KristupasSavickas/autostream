"""The Last.fm card's requests and sign-in through a real server and session."""
from __future__ import annotations

import re
from dataclasses import replace
from urllib.parse import parse_qs, urlsplit

import pytest
import requests

import autostream_lastfm
import webui.browser.setup.cards_lastfm as card
from autostream_lastfm import Application, LastFm, LastFmError
from settings_fixtures import viewed_state
from stream_helpers import RealServer

KEY = "a" * 32
SECRET = "b" * 32
ORIGIN = {"origin": "http://km-media"}


@pytest.fixture
def lastfm(tmp_path, monkeypatch):
    account = LastFm(Application(KEY, SECRET), tmp_path / "account.json")
    monkeypatch.setattr(account, "_call", lambda *a, **k: {"session": {"name": "<listener>", "key": "sk"}})
    monkeypatch.setattr(autostream_lastfm, "_client", account)
    return account


@pytest.fixture
def server(monkeypatch, lastfm):
    running = RealServer(monkeypatch)
    yield running
    running.close()


@pytest.fixture
def browser(server):
    session = requests.Session()
    session.base = f"http://127.0.0.1:{server.port}"
    page = session.get(session.base + "/setup", timeout=5).text
    session.headers["X-CSRF-Token"] = re.search(r"__CSRF='([^']+)'", page).group(1)
    return session


def post(browser, action, body=None, **kwargs):
    return browser.post(f"{browser.base}/api/lastfm/{action}", json=body or {}, timeout=5, **kwargs)


def sign_in(browser):
    url = post(browser, "connect", ORIGIN).json()["url"]
    callback = urlsplit(parse_qs(urlsplit(url).query)["cb"][0])
    return browser.get(f"{browser.base}{callback.path}?{callback.query}&token=t", timeout=5, allow_redirects=False)


def detail():
    class Ctx:
        parsed = viewed_state().settings.snapshot()
    return card.detail_lastfm(Ctx)


def test_the_whole_sign_in(browser, lastfm):
    assert "lastfmConnect()" in detail()

    reply = sign_in(browser)

    assert reply.status_code == 302 and reply.headers["Location"] == "/setup#lastfm"
    assert lastfm.active
    assert "&lt;listener&gt;" in detail() and "<listener>" not in detail()


def test_without_a_supplied_key_the_card_asks_for_one(browser, tmp_path, monkeypatch):
    own = LastFm(Application(), tmp_path / "own.json")
    monkeypatch.setattr(autostream_lastfm, "_client", own)
    monkeypatch.setattr(own, "_call", lambda *a, **k: {})
    assert "lastfmSaveApplication()" in detail() and "lastfmConnect()" not in detail()
    assert post(browser, "connect", ORIGIN).status_code == 400

    keys = {"api_key": KEY, "shared_secret": SECRET}
    assert post(browser, "application", {**keys, "api_key": "nope"}).status_code == 400
    assert post(browser, "application", keys).ok
    assert "lastfmConnect()" in detail() and "lastfmForgetApplication()" in detail()
    assert KEY not in detail() and SECRET not in detail()

    assert post(browser, "application/forget").ok and "lastfmSaveApplication()" in detail()


def test_an_unreachable_lastfm_is_not_a_wrong_key(browser, tmp_path, monkeypatch):
    own = LastFm(Application(), tmp_path / "own.json")
    monkeypatch.setattr(autostream_lastfm, "_client", own)
    monkeypatch.setattr(autostream_lastfm, "API_URL", "http://127.0.0.1:1/")
    reply = post(browser, "application", {"api_key": KEY, "shared_secret": SECRET})
    assert reply.status_code == 502 and not own.configured


def test_a_supplied_key_cannot_be_removed_in_the_card(lastfm):
    assert "lastfmConnect()" in detail() and "lastfmForgetApplication()" not in detail()


def test_the_row_is_greyed_out_without_track_identification(browser, monkeypatch):
    def row():
        page = browser.get(browser.base + "/setup", timeout=5).text
        return next(line for line in page.splitlines() if "openPanel('lastfm')" in line)

    assert " inert " in row()
    assert "Requires &quot;Track Identification&quot;" in browser.get(browser.base + "/setup", timeout=5).text
    cards = [replace(c, usable=None) for c in card.context.CARDS]
    monkeypatch.setattr(card.context, "CARDS", cards)
    assert " inert " not in row()


@pytest.mark.parametrize("enabled", [True, False])
def test_the_row_is_usable_when_tracks_are_identified(enabled):
    class Ctx:
        parsed = viewed_state({"track_identification": {"enabled": enabled}}).settings.snapshot()
    assert card.tracks_are_identified(Ctx) is enabled


def test_a_callback_nobody_asked_for_connects_nothing(browser, lastfm):
    reply = browser.get(f"{browser.base}/lastfm/callback?state=x&token=t", timeout=5, allow_redirects=False)
    assert reply.status_code == 302 and not lastfm.active
    assert "Sign-in failed" in detail()


def test_a_refusal_by_lastfm_is_shown(browser, lastfm, monkeypatch):
    def refuse(*args, **kwargs):
        raise LastFmError(14, "Unauthorized Token")
    monkeypatch.setattr(lastfm, "_call", refuse)
    sign_in(browser)
    assert not lastfm.active and "Sign-in failed" in detail()


def test_the_card_gets_the_picture_and_the_number_of_plays(browser, lastfm, monkeypatch):
    sign_in(browser)
    user = {"playcount": "1234", "image": [{"size": "large", "#text": "https://img/l.png"}]}
    monkeypatch.setattr(lastfm, "_call", lambda *a, **k: {"user": user})
    reply = browser.get(f"{browser.base}/api/lastfm/profile", timeout=5)
    assert reply.json() == {"ok": True, "picture": "https://img/l.png", "plays": 1234}
    lastfm.disconnect()
    assert browser.get(f"{browser.base}/api/lastfm/profile", timeout=5).status_code == 502


def test_switching_off_and_disconnecting(browser, lastfm):
    sign_in(browser)
    assert post(browser, "enabled", {"enabled": False}).ok and not lastfm.active
    assert post(browser, "enabled", {"enabled": "no"}).status_code == 400
    assert post(browser, "disconnect").ok and not lastfm.active


@pytest.mark.parametrize("action", ["application", "application/forget", "connect", "enabled", "disconnect"])
def test_a_request_without_the_page_token_is_refused(browser, action):
    assert post(browser, action, ORIGIN, headers={"X-CSRF-Token": "wrong"}).status_code == 403


@pytest.mark.parametrize("action", ["application", "application/forget", "connect", "enabled", "disconnect"])
def test_a_pin_is_required_when_set(monkeypatch, lastfm, action):
    locked = RealServer(monkeypatch, pin="1234")
    try:
        reply = requests.post(f"http://127.0.0.1:{locked.port}/api/lastfm/{action}", json=ORIGIN, timeout=5)
        assert reply.status_code in (401, 403) and not lastfm.active
    finally:
        locked.close()
