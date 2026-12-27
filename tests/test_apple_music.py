"""Song lengths from Apple's catalogue lookup."""
from __future__ import annotations

from unittest.mock import Mock, patch

import pytest
import requests

from track_id import apple_music, vibra_shazam


@pytest.fixture(autouse=True)
def _fresh_cache():
    apple_music._fetch_length.cache_clear()
    yield
    apple_music._fetch_length.cache_clear()


def _reply(results):
    return Mock(json=Mock(return_value={"results": results}))


def test_a_length_is_asked_once():
    with patch.object(apple_music.requests, "get", return_value=_reply([{"trackTimeMillis": 293773}])) as get:
        assert apple_music.song_length("42") == 293.773
        assert apple_music.song_length("42") == 293.773
    get.assert_called_once()
    assert get.call_args.kwargs["params"] == {"id": "42", "country": "fr"}


def test_an_unknown_song_has_no_length():
    with patch.object(apple_music.requests, "get", return_value=_reply([])):
        assert apple_music.song_length("42") is None


def test_no_request_without_an_id():
    with patch.object(apple_music.requests, "get") as get:
        assert apple_music.song_length("") is None
    get.assert_not_called()


def test_a_failure_is_not_remembered():
    with patch.object(apple_music.requests, "get", side_effect=requests.ConnectionError):
        assert apple_music.song_length("42") is None
    with patch.object(apple_music.requests, "get", return_value=_reply([{"trackTimeMillis": 1000}])):
        assert apple_music.song_length("42") == 1.0


def test_the_provider_passes_on_the_match_details():
    client = Mock()
    client.recognize.return_value = {
        "ok": True, "matched": True, "title": "Song", "artist": "Artist", "album": "Album",
        "apple_id": "42", "offset_seconds": 60.5, "time_skew": 0.008}
    with patch.object(vibra_shazam, "song_length", return_value=200.0) as length:
        result = vibra_shazam.VibraShazamProvider({}, client=client).identify(b"", 16000)
    length.assert_called_once_with("42")
    assert (result.album, result.offset_seconds, result.time_skew, result.length_seconds) == (
        "Album", 60.5, 0.008, 200.0)


def test_an_older_vibra_mini_still_works():
    client = Mock()
    client.recognize.return_value = {"ok": True, "matched": True, "title": "Song", "artist": "Artist"}
    result = vibra_shazam.VibraShazamProvider({}, client=client).identify(b"", 16000)
    assert (result.album, result.offset_seconds, result.length_seconds) == ("", None, None)
