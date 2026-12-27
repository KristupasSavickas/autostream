"""track_id.apple_music -- song lengths from Apple's public catalogue lookup."""
from __future__ import annotations

import functools
import logging
from typing import Optional

import requests

LOOKUP_URL = "https://itunes.apple.com/lookup"
LOOKUP_COUNTRY = "fr"  # the store vibra-mini has Shazam match against; ids differ between stores
LOOKUP_TIMEOUT_SECONDS = 5.0

_log = logging.getLogger(__name__)


@functools.lru_cache(maxsize=256)
def _fetch_length(apple_id: str) -> Optional[float]:
    params = {"id": apple_id, "country": LOOKUP_COUNTRY}
    reply = requests.get(LOOKUP_URL, params=params, timeout=LOOKUP_TIMEOUT_SECONDS)
    reply.raise_for_status()
    songs = reply.json()["results"]
    return songs[0]["trackTimeMillis"] / 1000 if songs else None


def song_length(apple_id: str) -> Optional[float]:
    """The length in seconds of an Apple Music song, or None when unknown.
    An answer is remembered; a failed request is not, so it is asked again."""
    if not apple_id.isdigit():
        return None
    try:
        return _fetch_length(apple_id)
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        _log.warning("track_id: song length lookup failed: %s", type(exc).__name__)
        return None
