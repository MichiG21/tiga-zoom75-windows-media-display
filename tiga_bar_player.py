"""Puts the live progress bar on the keyboard and keeps it right. Used by tiga_bar.py.

A small program (bar_payload/) runs in unused RAM of the display chip and draws the bar. This
side sends it the picture and the playback position, and puts the stock jump back at the end.
The program takes itself out when the display falls asleep or nothing arrives for 30 s.
"""
from __future__ import annotations

import asyncio
import collections
import copy
import functools
import hashlib
import struct
import time
from typing import Awaitable, Callable

import tiga_bar_protocol as bp

MAIN_LOOP_SHA = "72dc901ce743f2bbf56f43312e18faedd9c95400902f78fc1ed714a7eb3b736c"
CODE_SHA = "10e83abc37dec5721c2d5ca9904a6bdfbcb6bf46b7b77755cc85991321945b7f"  # the build that ran on the keyboard

BURST = 16  # every 16th picture packet waits for its answer, like the stock 4 KB blocks
REPEAT = 10  # seconds between messages when nothing changes; the payload leaves after 30
DRIFT = 1.5  # seconds the bar may be off before it is corrected
LOOK = 64  # picture packets between two looks whether the display sleeps
SAFE = 5  # the payload's RAM may be lost 8-9 s after the display falls asleep
WAIT = 3  # seconds between two looks while waiting for music; with the reads it must stay below SAFE

LINK = (OSError, RuntimeError, asyncio.TimeoutError)  # a lost connection: tried again


class Stop(Exception):
    """Something is not as expected. Unlike a lost connection, this is never tried again."""


class Show:
    """What the screen should show now. `at` is the time.time() at which `position` was true."""

    def __init__(self):
        self.picture: bytes | None = None  # RGB565, big-endian, as in the stream; None: no music yet
        self.frame = ("", "")  # frame ID and CRC of the stream it came from
        self.bar = self.playing = False
        self.position = self.duration = 0
        self.at = 0.0

    def now(self) -> int:
        return self.position + (int((time.time() - self.at) * 1000) if self.playing else 0)


async def read(kb, address: int, size: int) -> bytes:
    """Any span, from aligned 16-byte reads."""
    first = address & ~15
    data = b""
    for a in range(first, address + size, 16):
        data += await kb.read16(a)
    return data[address - first:address - first + size]


async def write(kb, address: int, data: bytes):
    """Write and read back."""
    for a, part in bp.pieces(address, data):
        await kb.write(bp.write_request(a, part))
    if await read(kb, address, len(data)) != data:
        raise Stop(f"Readback differs at {address:#x}")


async def unpatch(kb):
    """The most important write: up to three tries."""
    for left in (2, 1, 0):
        try:
            await write(kb, bp.PATCH, bp.PATCH_ORIGINAL)
            return
        except Exception:
            if not left:
                raise


async def undo(kb):
    """Only the jump. The payload's memory stays, unused."""
    now = await read(kb, bp.JUMP, len(bp.JUMP_ORIGINAL))
    if now == bp.JUMP_ORIGINAL:
        return
    if now != bp.JUMP_PATCHED:
        raise Stop(f"The jump is neither the original nor ours ({now.hex()}); nothing was written")
    await unpatch(kb)


class Player:
    def __init__(self, code: bytes, show: Show, say: Callable[[str], None], save: Callable[[dict], None] = lambda saved: None,
                 delivered: Callable[[tuple, float], None] = lambda frame, seconds: None):
        self.code, self.show, self.say, self.save, self.delivered = code, show, say, save, delivered
        self.kb = None
        self.begun = self.running = self.slow = self.slept = self.clean = False
        self.touched = False  # the jump may be ours
        self.loaded = False  # state and code were read back, and no look since then was dark or too late
        self.awake = 0.0  # when the last look was
        self.lost = True  # no link
        self.parts = bp.pieces(bp.MAILBOX, bytes(bp.STATE_BYTES)) + bp.pieces(bp.CODE, code)
        self.ticks = self.key = self.sent = self.page = self.shown = None
        self.mem = [b"", b""]  # what the two picture buffers hold, as far as the PC knows
        self.art = self.on_screen = self.accepted = 0
        self.told = ""
        self.undelivered = None  # (frame, start) of the newest picture until the keyboard has taken it
        self.count = collections.Counter()
        self.seq = int(time.time()) & 0x3FFFFFFF  # never the number of an earlier run's last message

    def tell(self, text: str):
        if text != self.told:
            self.told = text
            self.say(text)

    async def jump(self) -> bool:
        now = await read(self.kb, bp.JUMP, len(bp.JUMP_ORIGINAL))
        if now not in (bp.JUMP_ORIGINAL, bp.JUMP_PATCHED):
            raise Stop(f"The jump is neither the original nor ours ({now.hex()})")
        self.touched |= now == bp.JUMP_PATCHED
        return now == bp.JUMP_PATCHED

    async def asleep(self) -> bool:
        flags = await read(self.kb, bp.FLAGS, bp.FLAGS_BYTES)
        page, before = flags[10:12]
        # Page 0 is only the animation after waking, and page 1 follows it by itself: nobody picked those.
        if page and page != self.page and (self.page is None or (page, before) != (1, 0)):
            self.page = page
            self.say(f"The keyboard is on page {page}" + ("" if page == bp.MEDIA_PAGE else f"; the bar waits for page {bp.MEDIA_PAGE}"))
        dark, now = bool(flags[14] or flags[27]), time.monotonic()
        # Two looks less than SAFE apart, both awake: no sleep in between was long enough to lose the memory.
        if dark or now - self.awake > SAFE:
            self.loaded = False
        self.awake = now
        return dark

    async def begin(self):
        """Only while the display is awake."""
        if hashlib.sha256(await read(self.kb, bp.MAIN_LOOP, bp.MAIN_LOOP_BYTES)).hexdigest() != MAIN_LOOP_SHA:
            raise Stop("The keyboard has another firmware than the one the bar was made for; nothing was written")
        if await self.jump():
            self.say("An earlier run is still on the keyboard; asking it to leave.")
            await self.leave()
        magic = await read(self.kb, bp.STATUS, 4)
        if magic != struct.pack("<I", bp.MAGIC) and await read(self.kb, bp.CODE, 16) != self.code[:16]:
            # The first run since the display had no power: the memory must be unused and hold still.
            saved: dict[int, bytes] = {}
            for address, size in ((bp.MAILBOX, bp.STATE_BYTES), (bp.CODE, len(self.code))) * 2:
                if await self.asleep():
                    return
                data = await read(self.kb, address, size)
                if saved.setdefault(address, data) != data:
                    raise Stop(f"Two reads of {address:#x} differ; nothing was written")
            self.save(saved)
        self.say("Firmware recognised.")
        self.begun = True

    def left(self):
        """The payload has taken itself out. Nobody knows what the memory holds now."""
        self.running = False
        self.slept = True
        self.mem = [b"", b""]
        self.count["left"] += 1

    async def alive(self) -> bool:
        """Reads the payload's status. False: it has taken itself out."""
        magic, ticks, seq, art, _, _, bad = struct.unpack("<7I", await read(self.kb, bp.STATUS, 28))
        if magic != bp.MAGIC or ticks == self.ticks:
            if not await self.jump():
                self.left()
                self.tell("The bar took itself out: no message for 30 s, or the display slept for a moment.")
                return False
            await self.kb.sleep(0.5)
            if (await read(self.kb, bp.STATUS, 8))[4:] == struct.pack("<I", ticks):
                raise Stop("The bar's program stands still but the jump is in place")
        self.ticks, self.on_screen, self.accepted = ticks, art, seq
        if bad == self.seq and self.key:  # without a key a new picture is already on its way
            if self.slept:
                self.say("The picture was lost while the display slept; sending it again.")
            else:
                self.count["damaged"] += 1
                self.say("The picture arrived damaged; sending it again, slowly.")
                self.slow = True
            self.mem = [b"", b""]
            self.key = None
        elif self.undelivered and self.key and seq == self.seq and (art == self.art or self.page != bp.MEDIA_PAGE):
            frame, start = self.undelivered
            self.undelivered = None
            self.delivered(frame, time.monotonic() - start)
        return True

    async def picture(self) -> bool:
        """False: the display fell asleep before the picture was complete."""
        s = copy.copy(self.show)
        key = (s.picture, s.bar)
        if key == self.key:
            return True
        art = self.art + 1
        # shortcut: a picture that was sent while another page is open is not protected yet. If that page is
        # left in the same tenths of a second in which a new song starts, two pictures mix until the new one is complete.
        if art & 1 == self.on_screen & 1:
            art += 1  # never the buffer that is on the screen
        if art & 1 == self.art & 1:
            self.key = None  # overwrites the newest one, which was never shown
        address, data = bp.PICTURES + (art & 1) * bp.FRAME_BYTES, bp.framebuffer(s.picture)
        old = self.mem[art & 1]
        self.mem[art & 1] = b""
        start = time.monotonic()
        n = size = 0
        if old and not s.bar:  # the payload may have drawn a bar there
            a, b = bp.BAR[1] * 2 * bp.W, (bp.BAR[1] + bp.BAR[3]) * 2 * bp.W
            old = old[:a] + bytes(255 - v for v in data[a:b]) + old[b:]
        for offset, part in bp.changes(old, data):
            n += 1
            size += len(part)
            if n % LOOK == 0 and await self.asleep():
                return False
            await self.kb.write(bp.write_request(address + offset, part), fast=not self.slow and n % BURST != 0)
        self.mem[art & 1] = data
        self.slept = False
        self.art, self.key, self.sent, self.shown = art, key, None, s
        self.undelivered = (s.frame, start)
        if s.bar:
            self.look = {"bar": bp.BAR, "art_sum": bp.checksum(data)}
        else:
            pixel, = struct.unpack("<H", data[:2])
            self.look = {"bar": bp.NO_BAR, "art_sum": bp.checksum(data, bp.NO_BAR), "fill": pixel, "track": pixel}
        self.count["pictures"] += 1
        self.say(f"PICTURE frame={s.frame[0]} crc32={s.frame[1]}: {size} of {bp.FRAME_BYTES} bytes in {time.monotonic() - start:.2f}s")
        return True

    def current(self) -> Show:
        """The live state, as long as it belongs to the picture that was sent."""
        return self.show if (self.show.picture, self.show.bar) == self.key else self.shown

    def due(self) -> bool:
        s = self.current()
        if self.sent is None or self.accepted != self.seq:
            return True
        at, position, *state = self.sent
        gone = time.time() - at
        expected = position + (gone * 1000 if s.playing else 0)
        return state != [s.duration, s.playing] or gone > REPEAT or abs(expected - s.now()) > DRIFT * 1000

    async def message(self, active: bool = True):
        self.seq += 1
        if not active:
            await self.kb.write(bp.write_request(bp.MAILBOX, bp.mailbox(self.seq, 0, 0, 0, False, active=False)))
            self.sent = None
            return
        s = self.current()
        position, duration = (min(max(v, 0), 0xFFFFFFFF) for v in (s.now(), s.duration))
        await self.kb.write(bp.write_request(bp.MAILBOX, bp.mailbox(
            self.seq, self.art, position, duration, s.playing, back=self.page == bp.MEDIA_PAGE, **self.look)))
        self.sent = (time.time(), position, s.duration, s.playing)

    async def load(self):
        """Everything but the jump. Only while the original one is in place: nothing runs in this memory."""
        if await self.asleep():
            return
        self.loaded = True
        for address, data in self.parts:
            await write(self.kb, address, data)
            if await self.asleep():
                return
            if not self.loaded:
                self.tell("The connection is very slow; trying again.")
                return

    async def recheck(self):
        """While waiting for music: one part of what was loaded, all of them about every 25 s."""
        self.parts.append(self.parts.pop(0))
        address, data = self.parts[-1]
        same = await read(self.kb, address, len(data)) == data
        if not await self.asleep() and self.loaded and not same:
            raise Stop(f"The memory at {address:#x} changed while the bar was waiting for music")

    async def install(self):
        if not self.loaded:
            await self.load()
        if not self.loaded:
            return
        await self.message()
        await self.asleep()
        if not self.loaded:
            return
        self.ticks = None
        self.loaded = False  # once it has run, the state is no longer zero
        self.touched = True
        await self.kb.write(bp.write_request(bp.PATCH, bp.PATCH_NEW))
        self.running = await self.jump()
        if self.running:
            self.count["installed"] += 1
            self.tell("The bar is on the keyboard.")

    async def step(self):
        """One look at the keyboard, then whatever has to change."""
        waiting = self.show.picture is None
        if waiting and self.loaded and time.monotonic() - self.awake < WAIT:
            return
        # Everything except the jump and these flags is in RAM that may be off while the display sleeps.
        if await self.asleep():
            if self.running:
                self.left()
            self.slept = True
            self.mem = [b"", b""]
            self.tell("The display is asleep; the bar comes back after waking if the picture page was open.")
            return
        if not self.begun:
            await self.begin()
            return
        if self.running and not await self.alive():
            return
        if not self.running:
            if await self.jump():
                self.running = True  # the link dropped right after the jump was written
            elif waiting:
                await (self.recheck() if self.loaded else self.load())
            elif await self.picture():
                await self.install()
            return
        if await self.picture() and self.due():
            await self.message()

    async def leave(self):
        """Ask the payload to take itself out; do it from here if it does not."""
        if await self.asleep():
            await unpatch(self.kb)
            self.running = False
            return
        await self.message(active=False)
        for _ in range(5):
            await self.kb.sleep(0.2)
            if not await self.jump():
                break
        else:
            await unpatch(self.kb)
        a = await read(self.kb, bp.STATUS, 8)
        await self.kb.sleep(0.5)
        if await self.jump() or await read(self.kb, bp.STATUS, 8) != a:
            raise Stop("The bar's program still runs; its memory is left alone")
        self.running = False

    async def end(self):
        """The payload's memory stays as it is, unused: the next run then knows it and starts faster."""
        if self.begun and await self.jump():
            self.say("Taking the bar out.")
            await self.leave()
        self.clean = True


async def play(player: Player, connect: Callable[[Callable], Awaitable], wanted: Callable[[], bool], pause: float = 1.0):
    """While `wanted()`. A lost connection is opened again; the payload survives 30 s without us."""

    async def session(kb):
        player.kb, player.lost = kb, False
        try:
            while wanted():
                await player.step()
                await kb.sleep(pause if player.show.picture else pause / 4)
            await player.end()
        except LINK:
            player.lost = True
            player.loaded = False  # perhaps only half of it
            if not player.running:
                player.mem = [b"", b""]
                player.slept = True  # a sleep also ends the link; the payload checks the picture
            raise
        except BaseException:  # Stop or Ctrl+C: they stay what they are
            try:
                await player.end()
            except LINK:
                player.lost = True
            raise

    while True:
        try:
            await connect(session)
            return
        except LINK as e:
            if player.told[:7] != "No link":
                player.count["link lost"] += 1
            player.tell(f"No link to the keyboard; trying again until it is back ({type(e).__name__}: {str(e).split(';')[0]})")
            if not wanted():
                raise
            await asyncio.sleep(3 * pause)


def as_link_error(method):
    """bleak's own error class would leak into everything that handles a lost connection."""

    @functools.wraps(method)
    async def wrapped(*args, **kwargs):
        from bleak.exc import BleakError
        try:
            return await method(*args, **kwargs)
        except BleakError as e:
            raise OSError(f"{type(e).__name__}: {e}") from e

    return wrapped


class Keyboard:
    """The real one."""

    sleep = staticmethod(asyncio.sleep)

    def __init__(self, client, trace: collections.deque):
        self.client, self.trace = client, trace

    def note(self, what: str):
        self.trace.append(f"{time.time():.3f} {what}")

    @as_link_error
    async def read16(self, address: int) -> bytes:
        packet = bp.read_request(address)
        await asyncio.wait_for(self.client.write_gatt_char(bp.REQUEST, packet, response=True), 10)
        data = bytes(await asyncio.wait_for(self.client.read_gatt_char(bp.RESPONSE, use_cached=False), 10))
        self.note(f"read {address:#x} {data.hex()}")
        if len(data) != 16:
            raise Stop(f"Unexpected answer of {len(data)} bytes at {address:#x}")
        return data

    @as_link_error
    async def write(self, packet: bytes, fast: bool = False):
        address, = struct.unpack_from("<I", packet, 3)
        self.note(f"write {address:#x} {len(packet) - 9} bytes" if address >= bp.PICTURES else f"write {packet.hex()}")
        await asyncio.wait_for(self.client.write_gatt_char(bp.REQUEST, packet, response=not fast), 10)


@as_link_error
async def connected(address: str, trace: collections.deque, action: Callable[[Keyboard], Awaitable]):
    """Connects to exactly this keyboard, without pairing, and hands it to `action`."""
    from bleak import BleakClient, BleakScanner

    device = await BleakScanner.find_device_by_address(address, timeout=15)
    if device is None:
        raise OSError("no advertisement within 15 s")
    async with BleakClient(device, timeout=15, pair=False) as client:
        c = client.services.get_characteristic(bp.REQUEST)
        if c is None or not {"write", "write-without-response"} <= set(c.properties):
            raise Stop("The keyboard's memory service was not found")
        for _ in range(50):
            if not client.is_connected:
                raise OSError("the link dropped")  # mtu_size would raise AttributeError
            if client.mtu_size >= bp.DATA_PER_WRITE + 12:
                break
            await asyncio.sleep(0.1)
        else:
            raise OSError(f"MTU {client.mtu_size} is too small")
        return await action(Keyboard(client, trace))
