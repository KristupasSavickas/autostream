#!/usr/bin/env python3
"""webui/browser/setup/cards_lastfm.py

The Last.fm card of the Setup page.
"""

from __future__ import annotations

import html
from urllib.parse import quote

from autostream_lastfm import client
from webui.common import settings_card_html
from webui.browser.setup import context

_APPLICATION_HTML = """
          <label for="lastfm_api_key">API key</label>
          <input type="text" id="lastfm_api_key" maxlength="32"
                 autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false">
          <label for="lastfm_shared_secret">Shared secret</label>
          <input type="password" id="lastfm_shared_secret" maxlength="32" autocomplete="off">
          <div style="margin-top:1rem;">
            <button type="button" class="pill-btn" onclick="lastfmSaveApplication()">Save</button>
            <a href="https://www.last.fm/api/account/create" target="_blank" rel="noopener"
               style="margin-left:1rem;">Get an API key</a>
          </div>"""

_CONNECT_HTML = """
          <button type="button" class="pill-btn" onclick="lastfmConnect()">Connect</button>"""

_FORGET_HTML = """
          <button type="button" class="pill-btn small" onclick="lastfmForgetApplication()">Remove API key</button>"""


def _account_html(status: dict) -> str:
    checked = " checked" if status["enabled"] else ""
    name = status["username"]
    return f"""
          <a id="lastfm-profile" href="https://www.last.fm/user/{quote(name)}" target="_blank" rel="noopener">
            <img alt="" referrerpolicy="no-referrer" hidden>
            <span><strong>{html.escape(name)}</strong><small id="lastfm-plays"></small></span>
          </a>
          <div class="setup-customise-row" style="margin-top:0.5rem;">
            <label class="output-toggle" style="margin:0;">
              <input type="checkbox" id="lastfm_enabled"{checked} onchange="lastfmSetEnabled(this.checked)">
              <span class="switch"></span>
            </label>
            <span>Scrobble</span>
          </div>
          <button type="button" class="pill-btn small" style="margin-top:1rem;" onclick="lastfmDisconnect()">Disconnect</button>"""


def tracks_are_identified(ctx: context.SetupCtx) -> bool:
    return ctx.parsed.track_identification.enabled


def summary_lastfm(ctx: context.SetupCtx) -> str:
    return "" if tracks_are_identified(ctx) else "Requires &quot;Track Identification&quot;"


def _body_html(status: dict) -> str:
    if status["username"]:
        return _account_html(status)
    if not status["configured"]:
        return _APPLICATION_HTML
    return _CONNECT_HTML if status["key_supplied"] else _CONNECT_HTML + _FORGET_HTML


def detail_lastfm(ctx: context.SetupCtx) -> str:
    status = client().status()
    return settings_card_html(f"""
          <p id="lastfm-error" role="alert" style="color:var(--color-status-danger);">{html.escape(status['error'])}</p>
          {_body_html(status)}""", margin_top="0")
