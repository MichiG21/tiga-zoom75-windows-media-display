"""The progress bar's contract with the keyboard: addresses, packets and pictures.

Everything here was read from one keyboard with one firmware version; the player checks the
firmware before it writes. Sources of the code that runs on the keyboard: bar_payload/.
"""
from __future__ import annotations

import struct
from typing import Iterator

REQUEST = "02f00000-0000-0000-0000-00000000ff01"
RESPONSE = "02f00000-0000-0000-0000-00000000ff00"

W, H = 320, 172
FRAME_BYTES = W * H * 2

# In the display's external RAM, unused by the stock firmware.
MAILBOX = 0x220EE000
STATUS = 0x220EE040
STATE_BYTES = 0x100
CODE = 0x220EE76C
CODE_BYTES = 1024
PICTURES = 0x220EF000

MAGIC = 0x50474954
ACTIVE, PLAYING, BACK = 1, 2, 4

BAR = (8, 140, 305, 5)  # long names reach down to row 137, the label starts at row 150
NO_BAR = (0, 0, 1, 1)  # one pixel, sent in the colour that is there anyway
FILL, TRACK = 0xFFFF, 0x3186  # white on dark grey
MEDIA_PAGE = 4  # the stock page with the uploaded picture

# The main loop's jump to the stock GUI: movw ip,#0xE76D ; movt ip,#0x1001 ; bx ip.
# Only the movt changes, one aligned 4-byte write.
JUMP = 0x1100108C
JUMP_ORIGINAL = bytes.fromhex("4ef26d7cc1f2010c6047")
PATCH = JUMP + 4
PATCH_ORIGINAL = JUMP_ORIGINAL[4:8]
PATCH_NEW = bytes.fromhex("c2f20e2c")  # movt ip,#0x220E
JUMP_PATCHED = JUMP_ORIGINAL[:4] + PATCH_NEW + JUMP_ORIGINAL[8:]

MAIN_LOOP, MAIN_LOOP_BYTES = 0x11001400, 96
FLAGS, FLAGS_BYTES = 0x110038B0, 32  # +10: page of the stock GUI, +11: the one before, +14 and +27: display asleep

DATA_PER_WRITE = 232  # MTU 247 - 3 ATT - 9 header, rounded down to 8

READABLE = (
    (0x11001080, 32),  # around JUMP
    (MAIN_LOOP, MAIN_LOOP_BYTES),
    (FLAGS, FLAGS_BYTES),
    (MAILBOX, 4096),
)


def read_request(address: int) -> bytes:
    """Asks for 16 bytes. Any address the bar does not need raises."""
    if address % 16 or not any(start <= address and address + 16 <= start + size for start, size in READABLE):
        raise ValueError(f"Read outside the reviewed set: {address:#x}")
    return b"\x08\x00\x06" + struct.pack("<IH", address, 16)


def write_request(address: int, data: bytes) -> bytes:
    """The complete list of what may ever be written. Anything else raises."""
    end = address + len(data)
    if not data or len(data) > DATA_PER_WRITE or not (
        (address == PATCH and data in (PATCH_NEW, PATCH_ORIGINAL))
        or (MAILBOX <= address and end <= MAILBOX + STATE_BYTES)
        or (CODE <= address and end <= CODE + CODE_BYTES)
        or (PICTURES <= address and end <= PICTURES + 2 * FRAME_BYTES)
    ):
        raise ValueError(f"Write outside the reviewed set: {address:#x}, {len(data)} bytes")
    return struct.pack("<BHIH", 7, len(data) + 6, address, len(data)) + data


def pieces(address: int, data: bytes) -> list[tuple[int, bytes]]:
    return [(address + i, data[i:i + DATA_PER_WRITE]) for i in range(0, len(data), DATA_PER_WRITE)]


def mailbox(seq: int, art_seq: int, position_ms: int, duration_ms: int, playing: bool, *, active: bool = True,
            bar=BAR, fill: int = FILL, track: int = TRACK, art_sum: int = 0, page: int = MEDIA_PAGE,
            back: bool = False) -> bytes:
    """One message to the code on the keyboard (np_mailbox_t in bar_payload/nowplaying.h)."""
    if not seq or (active and not art_seq):
        raise ValueError("seq and art_seq start at 1")
    flags = (ACTIVE if active else 0) | (PLAYING if playing else 0) | (BACK if back else 0)
    return struct.pack("<6I6H3I", seq, MAGIC, flags, position_ms, duration_ms, art_seq, *bar, fill, track, art_sum, page, seq)


def checksum(framebuffer: bytes, bar=BAR) -> int:
    """np_sum over every pixel that the bar does not cover."""
    x, y, w, h = bar
    row = 2 * W
    beside = b"".join(framebuffer[r:r + 2 * x] + framebuffer[r + 2 * (x + w):r + row] for r in range(y * row, (y + h) * row, row))
    s = 2166136261
    for px in struct.unpack(f"<{W * H - w * h}H", framebuffer[:y * row] + beside + framebuffer[(y + h) * row:]):
        s = (s ^ px) * 16777619 & 0xFFFFFFFF
    return s


def framebuffer(rgb565_be: bytes) -> bytes:
    """The stream is big-endian, the keyboard's memory is not."""
    if len(rgb565_be) != FRAME_BYTES:
        raise ValueError("Expected a 320x172 RGB565 picture")
    data = bytearray(rgb565_be)
    data[0::2], data[1::2] = rgb565_be[1::2], rgb565_be[0::2]
    return bytes(data)


def changes(old: bytes, new: bytes) -> Iterator[tuple[int, bytes]]:
    """(offset, bytes) pieces of at most one packet that turn old into new; old=b"" sends everything."""
    i = 0
    while i < len(new):
        if old[i:i + DATA_PER_WRITE] == new[i:i + DATA_PER_WRITE]:
            i += DATA_PER_WRITE
            continue
        while old[i:i + 4] == new[i:i + 4]:
            i += 4
        part = new[i:i + DATA_PER_WRITE]
        n = len(part)
        while old[i + n - 4:i + n] == part[n - 4:n]:
            n -= 4
        yield i, part[:n]
        i += DATA_PER_WRITE
