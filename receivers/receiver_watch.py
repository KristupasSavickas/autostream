#!/usr/bin/env python3
"""receiver_watch.py -- writes down what the network's AirPlay receivers play.

Only HomePods tell without pairing. Keeps one connection to each, which must
allow "Everyone" or "Anyone on the same network" in the Home app. Each change is written to
DIRECTORY/playing.json, by speaker id (the device id as a number, the player's
id for the same speaker), with the covers beside it.

usage: receiver_watch.py DIRECTORY [ADDRESS ...]   (no address: search the network)
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import sys
import time
from pathlib import Path

import pyatv
from pyatv.const import DeviceState, FeatureName, FeatureState, Protocol
from pyatv.interface import DeviceListener, PushListener

SCAN_SECONDS = 30
CONNECT_TIMEOUT_SECONDS = 15
ARTWORK_WIDTH = 300
AIRPLAY_APP = "com.apple.tvairplayd"    # named after the receiver itself
SHOWN_STATES = {DeviceState.Playing: "playing", DeviceState.Paused: "paused"}

_log = logging.getLogger("receivers")


def write_atomically(path: Path, data: bytes) -> None:
    partial = path.with_suffix(".partial")
    partial.write_bytes(data)
    os.replace(partial, path)


class Board:
    """What every receiver plays, and the file that says so."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory
        self._speakers: dict[str, Receiver] = {}
        self._written = None

    def write(self) -> None:
        """A stereo pair plays one thing, and only one of the two says what."""
        playing = {}
        for speaker in self._speakers.values():
            pair = [s for s in self._speakers.values() if s.pair == speaker.pair]
            told = max((s.playing for s in pair if s.playing), key=lambda p: bool(p["title"]), default=None)
            if told:
                playing[speaker.unit_id] = told
        if playing == self._written:
            return
        write_atomically(self._directory / "playing.json", json.dumps(playing).encode())
        self._written = playing
        kept = {p["artwork"] for p in playing.values()}
        for cover in self._directory.glob("*.jpg"):
            if cover.stem not in kept:
                cover.unlink()

    def save_cover(self, data: bytes) -> str:
        name = hashlib.sha256(data).hexdigest()[:16]
        write_atomically(self._directory / f"{name}.jpg", data)
        return name

    async def follow(self, config) -> None:
        if config.identifier in self._speakers:
            return
        speaker = Receiver(self, config)
        self._speakers[config.identifier] = speaker
        try:
            await speaker.connect()
        except Exception as exc:
            _log.warning("%s: not connected: %s", config.name, exc)
            self.drop(speaker)

    def drop(self, speaker: Receiver) -> None:
        if self._speakers.get(speaker.identifier) is speaker:
            del self._speakers[speaker.identifier]
            self.write()


class Receiver(PushListener, DeviceListener):
    def __init__(self, board: Board, config) -> None:
        properties = config.get_service(Protocol.AirPlay).properties
        self.identifier = config.identifier
        self.unit_id = str(int(properties["deviceid"].replace(":", ""), 16))
        self.pair = properties.get("tsid") or config.identifier
        self.playing = None
        self._board = board
        self._config = config
        self._device = None
        self._reading = None

    async def connect(self) -> None:
        loop = asyncio.get_running_loop()
        self._device = await asyncio.wait_for(pyatv.connect(self._config, loop), CONNECT_TIMEOUT_SECONDS)
        self._device.listener = self
        self._device.push_updater.listener = self
        self._device.push_updater.start()
        _log.info("%s: connected", self._config.name)

    def playstatus_update(self, updater, playstatus) -> None:
        if self._reading:
            self._reading.cancel()
        self._reading = asyncio.ensure_future(self._read(playstatus))

    def playstatus_error(self, updater, exception) -> None:
        self._lost(exception)

    def connection_lost(self, exception) -> None:
        self._lost(exception)

    def connection_closed(self) -> None:
        self._lost("closed")

    def _lost(self, reason) -> None:
        _log.info("%s: connection lost: %s", self._config.name, reason)
        self._device.close()
        self._board.drop(self)

    async def _read(self, status) -> None:
        state = SHOWN_STATES.get(status.device_state)
        if state is None:
            self.playing = None
        else:
            self.playing = {
                "state": state, "title": status.title or "", "artist": status.artist or "",
                "album": status.album or "", "app": self._app(),
                "position_seconds": status.position, "position_at": time.time(), "length_seconds": status.total_time,
                "artwork": await self._cover(status),
            }
        self._board.write()

    def _app(self) -> str:
        if not self._device.features.in_state(FeatureState.Available, FeatureName.App):
            return ""
        app = self._device.metadata.app
        if app and app.identifier == AIRPLAY_APP:
            return "AirPlay"
        return (app.name if app else "") or ""

    async def _cover(self, status) -> str:
        if not status.title:
            return ""
        try:
            cover = await self._device.metadata.artwork(width=ARTWORK_WIDTH)
        except Exception as exc:
            _log.info("%s: no cover: %s", self._config.name, exc)
            return ""
        return self._board.save_cover(cover.bytes) if cover and cover.mimetype == "image/jpeg" else ""


def is_readable(config) -> bool:
    service = config.get_service(Protocol.AirPlay)
    return service is not None and service.properties.get("am", service.properties.get("model", "")).startswith("AudioAccessory")


async def watch(directory: Path, addresses: list[str]) -> None:
    board = Board(directory)
    board.write()
    while True:
        found = await pyatv.scan(asyncio.get_running_loop(), hosts=addresses or None, protocol=Protocol.AirPlay)
        await asyncio.gather(*(board.follow(config) for config in found if is_readable(config)))
        await asyncio.sleep(SCAN_SECONDS)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")
    asyncio.run(watch(Path(sys.argv[1]), sys.argv[2:]))
