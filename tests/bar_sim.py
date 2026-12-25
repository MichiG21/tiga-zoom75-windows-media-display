"""A simulated keyboard that runs the bar's real C code (bar_payload/), compiled for this PC. No Bluetooth."""
from __future__ import annotations

import asyncio
import ctypes
import hashlib
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import tiga_bar_player as player  # noqa: E402
import tiga_bar_protocol as bp  # noqa: E402

CODE = bytes(range(256)) * 3 + b"\x11" * 256  # as long as the real one
MAIN_LOOP = bytes((i * 11 + 5) & 255 for i in range(bp.MAIN_LOOP_BYTES))  # stands in for the stock firmware's
NOISE = bytes((i * 7 + 3) & 255 for i in range(4096))
LOST = 7  # seconds of display sleep after which the RAM may be gone: 8-9 in the firmware, one less if its ticks run fast
DISPLAY_OFF, PANEL_OFF, KNOB = 0x110038BE, 0x110038CB, 0x110038B7

HOST_C = """
#define __attribute__(x)
#include "nowplaying.c"
u32 t_ms, t_idle = 1, t_draws, t_asleep, t_page = 4, t_before, t_input; const u16 *t_fb;
u32  np_millis(void)        { return t_ms; }
int  np_lcd_idle(void)      { return t_idle; }
int  np_asleep(void)        { return t_asleep; }
u32  np_page(void)          { return t_page; }
u32  np_page_before(void)   { return t_before; }
void np_open_page(u32 page) { if (t_page != page) t_before = t_page; t_page = page; }
int  np_input(void)         { return t_input; }
void t_reset(void)          /* the PC zeroes the state before it installs the payload */
{
    static const np_mailbox_t m; static const np_status_t s;
    np_mailbox = m; np_status = s; cur = m; last_ms = since_ms = drawn = checked = row = sum = 0; dirty = 0;
}
void np_draw(const u16 *fb) { t_draws++; t_fb = fb; }
"""
EXPORTS = ("np_tick", "t_reset", "np_open_page", "np_mailbox,DATA", "np_status,DATA", "np_fb,DATA", "t_ms,DATA",
           "t_idle,DATA", "t_draws,DATA", "t_asleep,DATA", "t_page,DATA", "t_before,DATA", "t_input,DATA")


def find_vcvars() -> Path | None:
    for base in (Path(r"C:\Program Files\Microsoft Visual Studio"), Path(r"C:\Program Files (x86)\Microsoft Visual Studio")):
        for found in sorted(base.glob("*/*/VC/Auxiliary/Build/vcvars64.bat"), reverse=True):
            return found
    return None


VCVARS = find_vcvars()
HAVE_COMPILER = bool(shutil.which("cl") or VCVARS)


def picture(cover: int, text: int = 0) -> bytes:
    """A cover in one colour and three text lines in another."""
    p = bytearray(b"\x08\x61" * (bp.W * bp.H))
    for y in range(7, 129):
        p[y * 640 + 16:y * 640 + 260] = struct.pack(">H", cover) * 122
    for y in (20, 40, 60):
        p[y * 640 + 276:y * 640 + 476] = struct.pack(">H", text) * 100
    return bytes(p)


class Payload:
    """The compiled C code with its own memory."""

    def __init__(self, dll: Path):
        self.dll = ctypes.CDLL(str(dll))
        self.at = {bp.MAILBOX: self.addr("np_mailbox"), bp.PICTURES: self.addr("np_fb")}
        self.result = 0

    def unload(self):
        free = ctypes.windll.kernel32.FreeLibrary
        free.argtypes = [ctypes.c_void_p]
        free(self.dll._handle)

    def addr(self, name: str) -> int:
        return ctypes.addressof(ctypes.c_ubyte.in_dll(self.dll, name))

    def var(self, name: str, value: int | None = None) -> int:
        v = ctypes.c_uint32.in_dll(self.dll, name)
        if value is not None:
            v.value = value
        return v.value

    def write(self, address: int, data: bytes):
        base = max(b for b in self.at if b <= address)
        ctypes.memmove(self.at[base] + address - base, data, len(data))

    def tick(self, ms: int):
        self.var("t_ms", self.var("t_ms") + ms)
        self.result = self.dll.np_tick()

    def status(self) -> tuple:
        """magic, ticks, seq, art_seq, frames, owner, bad, page"""
        return struct.unpack("<8I", ctypes.string_at(self.addr("np_status"), 32))

    def pixels(self, buffer: int) -> tuple:
        return struct.unpack(f"<{bp.W * bp.H}H", ctypes.string_at(self.at[bp.PICTURES] + buffer * bp.FRAME_BYTES, bp.FRAME_BYTES))


class Sim:
    """Memory plus a main loop. Pictures and messages live in the DLL, everything else in a dict."""

    def __init__(self, payload: Payload):
        self.c = payload
        self.m: dict[int, int] = {}
        self.writes: list[tuple[int, int, bool]] = []  # address, length, without answer
        self.events: dict[float, object] = {}
        self.clock = 1000.0
        self.n = 0  # operations so far; `at` and `kind` make one of them fail
        self.at = self.kind = None
        self.lose = 0  # fast picture packets that get lost
        self.garble = self.still = self.deaf = self.forgetful = self.drops = False
        self.slept_at = 0.0
        self.woke = None
        self.reading, self.animation = 0.037, 1.8
        self.after_write = lambda address, data: None
        self.poke(0x11001080, bytes(range(12)) + bp.JUMP_ORIGINAL + bytes(10))
        self.poke(bp.MAIN_LOOP, MAIN_LOOP)
        self.poke(bp.FLAGS, bytes(10) + b"\4" + bytes(21))
        self.state: bytes | None = None
        self.scramble(pictures=False)

    def poke(self, address: int, data: bytes):
        self.m.update((address + i, b) for i, b in enumerate(data))

    def peek(self, address: int, size: int) -> bytes:
        return bytes(self.m[address + i] for i in range(size))

    @property
    def on(self) -> bool:
        return self.peek(bp.PATCH, 4) == bp.PATCH_NEW

    @property
    def dark(self) -> bool:
        return bool(self.m[DISPLAY_OFF] or self.m[PANEL_OFF])

    # ---- what the user does

    def page(self, page: int):
        self.c.dll.np_open_page(page)

    def knob(self):
        self.poke(KNOB, b"\5")
        self.c.var("t_input", 5)

    def sleep_display(self, flag: int = DISPLAY_OFF):
        self.poke(flag, b"\1")
        self.c.var("t_asleep", 1)
        self.slept_at = self.clock
        self.run(0.01)
        assert self.still or not self.on, "still installed while the display sleeps"

    def wake_display(self, flag: int = DISPLAY_OFF):
        self.poke(flag, b"\0")
        self.c.var("t_asleep", 0)
        if self.forgetful and self.clock - self.slept_at >= LOST:
            self.scramble()
        if flag == DISPLAY_OFF:  # real sleep ends with the start animation on page 0
            self.page(0)
            self.woke = self.clock

    # ---- what the keyboard does

    def scramble(self, pictures: bool = True):
        """What deep sleep may do to the RAM."""
        self.poke(bp.MAILBOX + 256, NOISE[256:])
        self.state = NOISE[:256]
        for b in (0, 1) if pictures else ():
            ctypes.memset(self.c.at[bp.PICTURES] + b * bp.FRAME_BYTES, 0xA5, bp.FRAME_BYTES)

    def ram(self, address: int):
        assert not self.dark or self.clock - self.slept_at < LOST, f"RAM touched after {LOST} s of sleep"

    def run(self, seconds: float):
        for _ in range(int(seconds * 200)):
            if self.on:
                assert self.peek(bp.CODE, len(CODE)) == CODE, "garbage would run"
                if self.still:
                    continue
                self.c.tick(5)
                if self.c.result == 2:
                    self.poke(bp.PATCH, bp.PATCH_ORIGINAL)
            else:
                self.c.var("t_ms", self.c.var("t_ms") + 5)
            if not (self.on and self.c.result == 1) and self.m[KNOB]:  # the stock GUI task takes the knob
                self.poke(KNOB, b"\0")
                self.c.var("t_input", 0)
                self.page(5)

    def pass_time(self, seconds: float):
        self.clock += seconds
        self.run(seconds)
        if self.woke and self.clock - self.woke > self.animation:
            self.woke = None
            if not self.c.var("t_page"):
                self.page(1)
        for when in sorted(self.events):
            if self.clock >= when:
                self.events.pop(when)()

    def fault(self, kinds: tuple):
        if self.drops and self.m[DISPLAY_OFF]:
            raise OSError("link down")  # the keyboard disconnects when its display sleeps
        if self.kind == "drop" and self.at is not None and self.n >= self.at:
            raise OSError("link down")
        if self.n == self.at and self.kind in kinds:
            raise asyncio.CancelledError() if self.kind == "cancel" else OSError(self.kind)

    def state_bytes(self) -> bytes:
        if self.state is not None:
            return self.state
        return ctypes.string_at(self.c.at[bp.MAILBOX], 48) + bytes(16) + ctypes.string_at(self.c.addr("np_status"), 32) + bytes(160)

    # ---- the interface of tiga_bar_player.Keyboard

    async def sleep(self, seconds: float):
        self.pass_time(seconds)

    async def read16(self, address: int) -> bytes:
        bp.read_request(address)
        self.n += 1
        self.fault(("drop", "once", "cancel"))
        self.pass_time(self.reading)
        if address >= 0x22000000:
            self.ram(address)
        if address == bp.FLAGS:
            self.poke(address + 10, bytes([self.c.var("t_page"), self.c.var("t_before")]))
        if bp.MAILBOX <= address < bp.MAILBOX + 256:
            return self.state_bytes()[address - bp.MAILBOX:][:16]
        return self.peek(address, 16)

    async def write(self, packet: bytes, fast: bool = False):
        self.n += 1
        self.fault(("drop", "once"))
        self.pass_time(0.005 if fast else 0.015)
        op, n6, address, n = struct.unpack_from("<BHIH", packet)
        data = packet[9:]
        assert (op, n6, len(packet)) == (7, n + 6, n + 9) and len(packet) <= 244
        bp.write_request(address, data)
        self.writes.append((address, len(data), fast))
        if address >= 0x22000000:
            self.ram(address)
        if bp.CODE <= address < bp.CODE + len(CODE):
            assert not self.on, "code overwritten while it runs"
            if self.garble:
                data = b"\xEE" + data[1:]
        if bp.MAILBOX <= address < bp.MAILBOX + 256:
            self.write_state(address, data)
        elif address >= bp.PICTURES:
            if fast and self.lose:
                self.lose -= 1
            else:
                status = self.c.status()
                if self.on and status[5]:
                    assert (address - bp.PICTURES) // bp.FRAME_BYTES != status[3] & 1, "wrote into the picture on the screen"
                self.c.write(address, data)
        else:
            self.poke(address, data)
        self.after_write(address, data)
        self.fault(("cancel",))

    def write_state(self, address: int, data: bytes):
        if len(data) == 48:
            if self.deaf and not data[8] & bp.ACTIVE:
                pass
            elif self.state is None:
                self.c.write(address, data)
            else:
                self.state = data + self.state[48:]
            return
        assert not self.on
        s = bytearray(self.state_bytes())
        s[address - bp.MAILBOX:address - bp.MAILBOX + len(data)] = data
        self.state = bytes(s)
        if self.state == bytes(256):
            self.c.dll.t_reset()
            self.state = None


@unittest.skipUnless(HAVE_COMPILER, "needs the Visual Studio C++ build tools")
class SimulatedKeyboard(unittest.TestCase):
    """Compiles the payload once per class and gives every test a fresh keyboard as self.kb."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(cls.tmp.cleanup)
        d = Path(cls.tmp.name)
        (d / "host.c").write_text(HOST_C)
        (d / "fr_types.h").write_text("typedef unsigned char u8; typedef unsigned short u16; typedef unsigned int u32;\n")
        setup = "" if shutil.which("cl") else f'@call "{VCVARS}" >nul\n'
        exports = " ".join("/EXPORT:" + n for n in EXPORTS)
        (d / "b.bat").write_text(f'{setup}@cl /nologo /std:c11 /W3 /WX /LD /I"{REPO / "bar_payload"}" /I"{d}" host.c /link {exports}\n')
        r = subprocess.run(["cmd", "/c", str(d / "b.bat")], cwd=d, capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(r.stdout + r.stderr)
        cls.image = (d / "host.dll").read_bytes()

    def setUp(self):
        d = Path(tempfile.mkdtemp(dir=self.tmp.name))
        (d / "np.dll").write_bytes(self.image)  # a copy per test: the payload keeps its state in globals
        self.c = Payload(d / "np.dll")
        self.addCleanup(self.c.unload)
        self.kb = Sim(self.c)
        for name in ("time.time", "time.monotonic"):
            p = mock.patch(name, lambda: self.kb.clock)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(player, "MAIN_LOOP_SHA", hashlib.sha256(MAIN_LOOP).hexdigest())
        p.start()
        self.addCleanup(p.stop)

    def again(self):
        """A fresh keyboard within one test."""
        self.doCleanups()
        self.setUp()

    def on_screen(self) -> tuple:
        return self.c.pixels(self.c.status()[3] & 1)

    def filled(self) -> int:
        """Pixels of the bar that are filled on the screen."""
        x, y, w, h = bp.BAR
        p = self.on_screen()
        rows = [p[r * bp.W + x:r * bp.W + x + w] for r in range(y, y + h)]
        n = rows[0].count(bp.FILL)
        for row in rows:
            self.assertEqual(row, (bp.FILL,) * n + (bp.TRACK,) * (w - n))
        return n

    def is_shown(self, pic: bytes, playing_for: float | None = None):
        want = struct.unpack(f">{bp.W * bp.H}H", pic)
        _, y, _, h = bp.BAR
        got = self.on_screen()
        same = got[:y * bp.W] + got[(y + h) * bp.W:] == want[:y * bp.W] + want[(y + h) * bp.W:]
        self.assertTrue(same, "another picture is on the screen")  # assertEqual compares for minutes
        if playing_for is not None:
            self.assertAlmostEqual(self.filled(), int(playing_for / 200 * 305), delta=2)
