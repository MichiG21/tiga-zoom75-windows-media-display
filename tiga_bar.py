#!/usr/bin/env python3
"""Shows songs with a live progress bar. Takes the BLE uploader's place in the stack when the bar is on.

    py tiga_bar.py --stream <stream> --logs <folder> --confirm-flow-watch -- <uploader> <its arguments>

Songs go into the display's RAM together with the bar (tiga_bar_player.py). The clock and the
black screen go through the normal uploader, one at a time, so they stay when the PC is off.
While they are showing, everything but the next song's picture is loaded ahead.
If anything about the bar is not as expected, the normal uploader does everything, as without
the bar. Its exit codes are passed on, so the supervisor needs no second set of rules.

Without --confirm-flow-watch nothing opens Bluetooth.
"""
from __future__ import annotations

import argparse
import asyncio
import collections
import functools
import hashlib
import json
import os
import subprocess
import sys
import time
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

import tiga_bar_protocol as bp
from tiga_bar_player import CODE_SHA, LINK, Player, Show, connected, play, undo
from tiga_render_stream import replace_with_retry

PAYLOAD = Path(__file__).resolve().parent / "bar_payload" / "payload.bin"
POLL = 0.25  # seconds between two looks at the stream
UNMATCHED = 3.0  # seconds the renderer may take to write the files of one frame
LEAVES_AFTER = 40.0  # the bar takes itself out 30 s after the last message
EXIT_STUCK = 20  # the uploader's "disconnect the battery" code: the supervisor halts


class Frame(NamedTuple):
    id: str
    crc: str
    media: dict | None  # position and length; None: the clock or the black screen
    picture: bytes


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def say(text: str):
    print(f"{utc_now()} {text}", flush=True)


class Files:
    """The files beside the stream, in the uploader's formats (windows_ble_probe/.../sidecars.rs)."""

    def __init__(self, stream: Path):
        self.stream = stream
        self.seen = self.unmatched_since = None
        self.crc, self.picture = "", b""

    def path(self, ext: str) -> Path:
        return self.stream.with_name(self.stream.name + ext)

    def values(self, ext: str) -> dict[str, str]:
        try:
            lines = self.path(ext).read_text(encoding="utf-8").splitlines()
        except OSError:
            return {}
        return {k.strip(): v.strip() for k, _, v in (line.partition("=") for line in lines)}

    def write(self, ext: str, **values):
        tmp = self.path(ext + ".tmp")
        tmp.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")
        if not replace_with_retry(tmp, self.path(ext)):
            say(f"warning: could not write {self.path(ext)}")

    def stop_requested(self) -> bool:
        return self.path(".stop").exists()

    def frame(self) -> Frame | None:
        """The newest frame with everything that belongs to it, or None while the renderer is still writing."""
        try:
            stat = self.stream.stat()
            if (stat.st_mtime_ns, stat.st_size) != self.seen:
                data = self.stream.read_bytes()
                self.crc, self.picture = f"{zlib.crc32(data):08x}", data[-4 - bp.FRAME_BYTES:-4]
                self.seen = (stat.st_mtime_ns, stat.st_size)
            media = json.loads(self.path(".media").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            media = {}
        rendered = self.values(".frame")
        if not rendered or not self.crc:
            return None  # the seeded template: nothing is rendered yet
        if rendered.get("crc32") == self.crc == media.get("crc32"):
            self.unmatched_since = None
            return Frame(rendered.get("frame_id", ""), self.crc, media if media.get("media") else None, self.picture)
        now = time.monotonic()
        if self.unmatched_since is None:
            self.unmatched_since = now
        if now - self.unmatched_since < UNMATCHED:
            return None
        return Frame(rendered.get("frame_id", "") if rendered.get("crc32") == self.crc else "", self.crc, None, self.picture)

    def delivered(self, frame: tuple[str, str], seconds: float):
        self.write(".delivered", delivered_at=utc_now(), frame_id=frame[0], crc32=frame[1], elapsed_s=f"{seconds:.2f}",
                   run_id=os.environ.get("TIGA_RUN_ID", ""))


class Display:
    def __init__(self, stream: Path, logs: Path, uploader: list[str], code: bytes, connect=connected, call=subprocess.call,
                 stack: str = ""):
        self.files, self.logs, self.uploader, self.code = Files(stream), logs, uploader, code
        self.connect, self.call = connect, call
        self.trace: collections.deque = collections.deque(maxlen=400)
        self.stack, self.off = stack, logs / "progress_bar_off.txt"
        self.bar_on = not stack or not self.off.exists() or self.off.read_text(encoding="utf-8").split("\n")[0] != stack
        self.ahead = False  # load the bar while the clock is showing: once per clock, so no endless search for the keyboard
        self.done: tuple | None = None  # the last frame the uploader delivered
        self.displayed = ""  # its CRC, while the bar has not been on since

    # ---- the log of runs

    def log_run(self, result: str, started: float, ended: float, details: str):
        self.logs.mkdir(parents=True, exist_ok=True)
        path = self.logs / "progress_bar_runs.log"
        number = len(path.read_text(encoding="utf-8").splitlines()) + 1 if path.exists() else 1
        minutes, seconds = divmod(int(max(0, ended - started)), 60)
        with path.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.fromtimestamp(started):%Y-%m-%d %H:%M:%S}  run {number}  {result}  {minutes} min {seconds:02d} s  {details}\n")

    def earlier_run(self):
        """A marker that is still there: the PC or this program ended while the bar was on."""
        marker = self.files.values(".bar")
        if marker and "logged" not in marker:
            ended = self.files.path(".bar").stat().st_mtime
            say("BAR an earlier run ended without taking the bar out; it does that by itself after 30 s.")
            self.mark_logged()
            self.log_run("CUT OFF", float(marker.get("started_at") or ended), ended, "the PC or the program ended while the bar was on")

    def mark_logged(self):
        """So that a run is counted once. The next upload still waits for the marker, so its time stays."""
        marker = self.files.path(".bar")
        if marker.exists():
            seen = marker.stat().st_mtime_ns
            self.files.write(".bar", logged="yes")
            os.utime(marker, ns=(seen, seen))

    # ---- the main loop

    def run(self) -> int:
        self.earlier_run()
        while not self.files.stop_requested():
            frame = self.files.frame()
            if frame is None:
                pass
            elif (frame.media or self.ahead and (frame.id, frame.crc) == self.done) and self.bar_on \
                    and self.address() and not self.files.path(".session").exists():
                code = self.show_bar()
                if code:
                    return code
                continue
            elif (frame.id, frame.crc) != self.done:
                code = self.upload(frame)
                if code or not self.bar_on:
                    return code
                self.ahead = True
            time.sleep(POLL)
        say("STOP requested; the bar is not on the keyboard.")
        return 0

    def address(self) -> str:
        """The keyboard that took the uploader's last picture."""
        return self.files.values(".device").get("address", "")

    # ---- the normal way

    def bar_is_gone(self) -> bool:
        """Waits until a bar that could not be taken out has left by itself. False: a stop was requested."""
        marker = self.files.path(".bar")
        if marker.exists():
            until = time.time() + min(LEAVES_AFTER, marker.stat().st_mtime + LEAVES_AFTER - time.time())
            if until > time.time():
                say(f"BAR waiting {until - time.time():.0f} s until it has left the keyboard by itself.")
            while time.time() < until:
                if self.files.stop_requested():
                    return False
                time.sleep(POLL)
            marker.unlink(missing_ok=True)
        return True

    def upload(self, frame: Frame) -> int:
        if self.bar_on and frame.crc == self.displayed:  # rendered again within the same minute, say
            say(f"ALREADY DISPLAYED frame={frame.id} crc32={frame.crc} (identical to the last upload)")
            self.files.delivered((frame.id, frame.crc), 0)
            self.done = (frame.id, frame.crc)
            return 0
        if not self.bar_is_gone():
            return 0
        sys.stdout.flush()
        code = self.call(self.uploader + (["--once"] if self.bar_on else []))
        delivered = self.files.values(".delivered")
        if not code and delivered:
            self.done = (delivered.get("frame_id"), delivered.get("crc32"))
            self.displayed = self.done[1]
        return code

    # ---- with the bar

    def show_bar(self) -> int:
        """Waits for music if there is none, then shows it until something else is to be shown.
        Not 0: the keyboard needs its battery disconnected."""
        show, started, marked = Show(), time.time(), False
        player = Player(self.code, show, lambda text: say("BAR " + text), self.save_original, self.files.delivered)
        marker = self.files.path(".bar")
        self.ahead = False

        def wanted() -> bool:
            nonlocal started, marked
            if self.files.stop_requested():
                return False
            frame = self.files.frame()
            if frame is None:
                return True
            if frame.media is None:
                return show.picture is None and not player.lost and (frame.id, frame.crc) == self.done
            if marked and not player.lost and marker.exists():
                os.utime(marker, (time.time(),) * 2)
            elif not player.lost:
                started, marked, self.displayed = started if marked else time.time(), True, ""
                self.files.write(".bar", started_at=started, run_id=os.environ.get("TIGA_RUN_ID", ""))
            show.picture, show.frame = frame.picture, (frame.id, frame.crc)
            show.bar, show.playing, show.at = frame.media["bar"], frame.media["playing"], frame.media["at"]
            show.position, show.duration = frame.media["position"], frame.media["duration"]
            return True

        connect = functools.partial(self.connect, self.address(), self.trace)
        problem = ""
        try:
            asyncio.run(play(player, connect, wanted))
        except LINK:
            say("BAR no link at the end" + ("; the bar takes itself out after 30 s." if player.touched else "."))
        except Exception as e:
            problem = f"{type(e).__name__}: {e}"
        code = self.after_problem(player, connect, problem) if problem else 0
        if player.clean:
            marker.unlink(missing_ok=True)
        if player.count["installed"] or problem:
            c = player.count
            self.log_run("PROBLEM" if problem else "ok", started, time.time(),
                         f"{c['pictures']} pictures, left {c['left']} times by itself, link lost {c['link lost']} times, "
                         f"{c['damaged']} damaged pictures{'; ' + problem if problem else ''}")
        self.mark_logged()
        return code

    def save_original(self, saved: dict[int, bytes]):
        self.logs.mkdir(parents=True, exist_ok=True)
        for address, data in saved.items():
            (self.logs / f"progress_bar_original_{address:08x}.bin").write_bytes(data)

    def after_problem(self, player: Player, connect, problem: str) -> int:
        """The normal uploader takes over, but only once the stock jump is certainly back."""
        self.bar_on = False
        say(f"BAR PROBLEM {problem}. The bar stays off until the stack starts again; songs are shown the normal way.")
        print(f"{utc_now()} BAR PROBLEM {problem}", file=sys.stderr, flush=True)
        self.logs.mkdir(parents=True, exist_ok=True)
        self.off.write_text(f"{self.stack}\n{utc_now()} {problem}\n", encoding="utf-8")
        (self.logs / "progress_bar_trace.log").write_text(f"{utc_now()} {problem}\n" + "\n".join(self.trace) + "\n", encoding="utf-8")
        if player.clean or not player.touched:
            return 0
        for attempt in range(3):
            try:
                asyncio.run(connect(undo))
                player.clean = True
                return 0
            except LINK:
                time.sleep(5)
            except Exception as e:
                problem += f"; {type(e).__name__}: {e}"
                break
        detail = f"the progress bar could not be taken out ({problem})"
        say(f"EXIT code={EXIT_STUCK}: {detail}")
        self.files.write(".exit", exited_at=utc_now(), run_id=os.environ.get("TIGA_RUN_ID", ""), code=EXIT_STUCK,
                         meaning="the progress bar is stuck on the keyboard", detail=detail, signature="unclassified")
        return EXIT_STUCK


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    own, uploader = (argv[:argv.index("--")], argv[argv.index("--") + 1:]) if "--" in argv else (argv, [])
    parser = argparse.ArgumentParser(description="Shows songs with a live progress bar.")
    parser.add_argument("--stream", type=Path, required=True)
    parser.add_argument("--logs", type=Path, required=True)
    parser.add_argument("--stack", default="", help="this start of the stack; after a problem the bar stays off for the rest of it")
    parser.add_argument("--confirm-flow-watch", action="store_true", help="really open Bluetooth")
    args = parser.parse_args(own)
    if not uploader:
        parser.error("the normal uploader's command line must follow after --")
    display = Display(args.stream, args.logs, uploader, PAYLOAD.read_bytes(), stack=args.stack)
    say(f"TIGA progress bar starting (run_id={os.environ.get('TIGA_RUN_ID', '-')}, code {CODE_SHA[:16]})")
    if hashlib.sha256(display.code).hexdigest() != CODE_SHA:
        say(f"BAR PROBLEM {PAYLOAD} is not the reviewed build; songs are shown the normal way.")
        display.bar_on = False
    if not args.confirm_flow_watch:
        print("DRY RUN ONLY: no Bluetooth connection was opened. Live mode requires --confirm-flow-watch.")
        return 0
    return display.run()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
