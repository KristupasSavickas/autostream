"""What AirPlay receivers play from other sources, from the file to the page."""
from __future__ import annotations

import json
import threading

import pytest
import requests

import autostream_receivers as receivers
import autostream_runtime as runtime
import autostream_services as services
from autostream_receivers import Elsewhere
from stream_helpers import RealServer

TOLD = {"state": "playing", "title": "Song", "artist": "Artist", "album": "Album", "app": "App", "artwork": "0" * 16,
        "position_seconds": 60, "position_at": 1700000000.0, "length_seconds": 200}


@pytest.fixture
def directory(tmp_path, monkeypatch):
    monkeypatch.setattr(receivers, "DIRECTORY", tmp_path)
    return tmp_path


def test_what_plays_is_published_until_the_process_stops(directory, monkeypatch):
    (directory / "playing.json").write_text(json.dumps({"42": TOLD}))
    stop = threading.Event()
    published = []

    def publish(elsewhere):
        published.append(elsewhere)
        stop.set()

    monkeypatch.setattr(services, "get_authority", lambda: type("A", (), {"set_elsewhere": staticmethod(publish)}))
    services._receiver_loop(runtime.Lifecycle(stop))
    assert published == [{"42": Elsewhere(**TOLD)}]


def test_the_file_is_read_by_speaker(directory):
    (directory / "playing.json").write_text(json.dumps({"42": TOLD}))
    assert receivers.playing() == {"42": Elsewhere(**TOLD)}


@pytest.mark.parametrize("content", [None, "", "{", "[]", '{"42": {"colour": "red"}}', '{"42": 1}'])
def test_nothing_is_shown_without_a_readable_file(directory, content):
    if content is not None:
        (directory / "playing.json").write_text(content)
    assert receivers.playing() == {}


@pytest.mark.parametrize("name", ["", "../playing", "0" * 15, "f" * 16])
def test_only_a_known_cover_is_served(directory, name):
    (directory / f"{'0' * 16}.jpg").write_bytes(b"jpeg")
    assert receivers.cover(name) is None
    assert receivers.cover("0" * 16) == b"jpeg"


def test_the_cover_reaches_the_browser(directory, monkeypatch):
    (directory / f"{'0' * 16}.jpg").write_bytes(b"jpeg")
    server = RealServer(monkeypatch)
    try:
        url = f"http://127.0.0.1:{server.port}/api/receivers/cover?name="
        found = requests.get(url + "0" * 16, timeout=5)
        assert found.content == b"jpeg" and found.headers["Content-Type"] == "image/jpeg"
        assert requests.get(url + "f" * 16, timeout=5).status_code == 404
    finally:
        server.close()
