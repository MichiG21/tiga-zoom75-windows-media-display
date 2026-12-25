"""What the progress bar needs to know, written beside the stream: <stream>.media.

Only with the renderer's --bar. The bar's program (tiga_bar.py) reads it together with the
stream; the CRC says which frame it belongs to.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from tiga_render_stream import replace_with_retry

SAME_SONG = ("source", "title", "artist", "album_artist", "album", "subtitle", "track_number")


class BarState:
    """Sits between the renderer's loop and its parts, and watches the playback position on the way."""

    def __init__(self, path: Path, *, snapshot, render_media, render_standby, render_black, write_display):
        self.path = path
        self._snapshot, self._render_media, self._write_display = snapshot, render_media, write_display
        self._render_standby, self._render_black = render_standby, render_black
        self.song: dict | None = None  # the song on the display
        self.crc = ""

    def freeze(self):
        """The player was closed, or something else that does not play took over: the bar stops where it is."""
        s = self.song
        if s and s.get("state") == "Playing":
            now = time.time()
            position = int(s.get("position_ms") or 0) + int(s.get("position_age_ms") or 0) + int((now - s["at"]) * 1000)
            self.song = {**s, "state": "Paused", "position_ms": position, "at": now}
            self.save()

    def save(self):
        m = self.song
        state = {"crc32": self.crc, "media": m is not None}
        if m is not None:
            playing = m.get("state") == "Playing"
            duration = int(m.get("duration_ms") or 0)
            position = int(m.get("position_ms") or 0) + (int(m.get("position_age_ms") or 0) if playing else 0)
            state.update(bar=duration > 0, position=position, duration=duration, playing=playing, at=m["at"])
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(state), encoding="utf-8")
        replace_with_retry(tmp, self.path)  # if a reader blocks it, the next poll writes it again

    def snapshot(self) -> dict:
        try:
            m = {**self._snapshot(), "at": time.time()}
        except Exception:
            self.freeze()
            raise
        s = self.song
        if not s:
            return m
        known, new = (int(x.get("duration_ms") or 0) for x in (s, m))
        # Spotify sends the next song's length before its title, so another length counts as another song.
        if m.get("present") and all(m.get(k) == s.get(k) for k in SAME_SONG) and (not new or new == known):
            self.song = {**m, "duration_ms": known}
            self.save()
        elif m.get("state") != "Playing":
            self.freeze()
        # Another song that plays: silent until its picture is there, or the old one gets the new position.
        return m

    def render_media(self, media: dict):
        self.song = media if "at" in media else {**media, "at": time.time()}
        return self._render_media(media)

    def render_standby(self, *args):
        self.song = None
        return self._render_standby(*args)

    def render_black(self, *args):
        self.song = None
        return self._render_black(*args)

    def write_display(self, image, reason: str, *args):
        frame = self._write_display(image, reason, *args)
        self.crc = frame[1]
        self.save()
        return frame
