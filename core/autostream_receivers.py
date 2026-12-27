"""autostream_receivers.py

What AirPlay receivers play from other sources, as receivers/receiver_watch.py
writes it down. Without that service nothing is there to read and nothing is shown.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

DIRECTORY = Path("/run/autostream-receivers")

_COVER_NAME = re.compile(r"[0-9a-f]{16}")

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Elsewhere:
    """What a speaker plays from a source other than autostream."""

    state: str                              # "playing" | "paused"
    title: str = ""
    artist: str = ""
    album: str = ""
    app: str = ""                           # the app or service it comes from
    artwork: str = ""                       # the cover's name, see GET /api/receivers/cover
    position_seconds: Optional[float] = None
    position_at: float = 0.0                # when the position was read, wall clock
    length_seconds: Optional[float] = None


def playing() -> dict[str, Elsewhere]:
    """What each speaker plays, by unit id."""
    try:
        speakers = json.loads((DIRECTORY / "playing.json").read_text(encoding="utf-8"))
        return {unit_id: Elsewhere(**told) for unit_id, told in speakers.items()}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        _log.warning("receivers: playing.json unreadable: %s", type(exc).__name__)
        return {}


def cover(name: str) -> Optional[bytes]:
    """The JPEG named in an Elsewhere, or None."""
    if not _COVER_NAME.fullmatch(name):
        return None
    try:
        return (DIRECTORY / f"{name}.jpg").read_bytes()
    except OSError:
        return None
