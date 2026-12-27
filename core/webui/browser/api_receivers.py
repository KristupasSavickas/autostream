#!/usr/bin/env python3
"""webui/browser/api_receivers.py

The cover of what an AirPlay receiver plays from another source.
"""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

from autostream_receivers import cover
from webui import common


def send_cover(handler, state) -> None:
    """GET /api/receivers/cover?name=... -- the name is of the picture's content."""
    image = cover(parse_qs(urlparse(handler.path).query).get("name", [""])[0])
    if image is None:
        common.send_json(handler, 404, {"ok": False, "error": "not_found"})
        return
    common.send_bytes(handler, 200, "image/jpeg", image,
                      extra_headers={"Cache-Control": "private, max-age=86400, immutable"})
