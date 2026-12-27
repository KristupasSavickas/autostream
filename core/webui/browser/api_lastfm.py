#!/usr/bin/env python3
"""webui/browser/api_lastfm.py

The Last.fm card's requests, and the page Last.fm sends the browser back to.
"""

from __future__ import annotations

import logging
from urllib.parse import parse_qs, urlparse

import requests

from autostream_lastfm import LastFmError, client
from webui import common

CARD_URL = "/setup#lastfm"


def send_profile_json(handler, state) -> None:
    """GET /api/lastfm/profile -> {"picture", "plays"}"""
    profile = client().profile()
    if profile is None:
        common.send_json(handler, 502, {"ok": False, "error": "Could not reach Last.fm"})
        return
    common.send_json(handler, 200, {"ok": True, **profile})


def send_application_json(handler, state, body_str: str) -> None:
    """POST /api/lastfm/application {"api_key", "shared_secret"}"""
    body = common._route_post_json_obj(handler) or {}
    try:
        client().enter_application(*(str(body.get(name) or "").strip() for name in ("api_key", "shared_secret")))
    except ValueError as exc:
        common.send_json(handler, 400, {"ok": False, "error": str(exc)})
    except (LastFmError, requests.RequestException) as exc:
        logging.warning("lastfm: API key not checked: %s", type(exc).__name__)
        common.send_json(handler, 502, {"ok": False, "error": "Could not reach Last.fm"})
    else:
        common.send_json(handler, 200, {"ok": True})


def send_forget_application_json(handler, state, body_str: str) -> None:
    """POST /api/lastfm/application/forget"""
    client().forget_application()
    common.send_json(handler, 200, {"ok": True})


def send_connect_json(handler, state, body_str: str) -> None:
    """POST /api/lastfm/connect {"origin"} -> {"url"}"""
    body = common._route_post_json_obj(handler) or {}
    try:
        url = client().begin_connect(str(body.get("origin") or ""))
    except ValueError as exc:
        common.send_json(handler, 400, {"ok": False, "error": str(exc)})
        return
    common.send_json(handler, 200, {"ok": True, "url": url})


def send_enabled_json(handler, state, body_str: str) -> None:
    """POST /api/lastfm/enabled {"enabled": bool}"""
    enabled = (common._route_post_json_obj(handler) or {}).get("enabled")
    if not isinstance(enabled, bool):
        common.send_json(handler, 400, {"ok": False, "error": "enabled must be true or false"})
        return
    client().set_enabled(enabled)
    common.send_json(handler, 200, {"ok": True})


def send_disconnect_json(handler, state, body_str: str) -> None:
    """POST /api/lastfm/disconnect"""
    client().disconnect()
    common.send_json(handler, 200, {"ok": True})


def send_callback(handler, state) -> None:
    """GET /lastfm/callback?state=...&token=... -- the user said yes on Last.fm."""
    query = parse_qs(urlparse(handler.path).query)
    try:
        client().finish_connect(query.get("state", [""])[0], query.get("token", [""])[0])
    except (ValueError, KeyError, LastFmError, requests.RequestException) as exc:
        logging.warning("lastfm: sign-in failed: %s", type(exc).__name__)
        client().set_error("Sign-in failed. Please try again.")
    handler.send_response(302)
    handler.send_header("Location", CARD_URL)
    handler.send_header("Content-Length", "0")
    handler.end_headers()
