"""Offline tests for tiga_bar_player.py against a simulated keyboard. Nothing here opens Bluetooth."""
from __future__ import annotations

import asyncio
import hashlib
import random
import struct
import unittest
from unittest import mock

from bar_sim import CODE, LOST, PANEL_OFF, REPO, SimulatedKeyboard, picture

import tiga_bar_player as player
import tiga_bar_protocol as bp

RED, GREEN, OTHER = picture(0xF800), picture(0x07E0), picture(0x1234)


class PlayerTests(SimulatedKeyboard):
    def setUp(self):
        super().setUp()
        self.said, self.saved, self.delivered = [], [], []
        self.show = player.Show()
        self.new_player()
        self.song(RED)

    def new_player(self):
        self.p = player.Player(CODE, self.show, self.said.append, self.saved.append, lambda frame, s: self.delivered.append((frame, s)))

    def song(self, pic, position=0, duration=200000, playing=True, bar=True):
        self.show.picture, self.show.frame = pic, (f"f{len(self.delivered)}", "crc")
        self.now(position, duration, playing, bar)

    def now(self, position, duration=200000, playing=True, bar=True):
        self.show.bar, self.show.position, self.show.duration, self.show.playing = bar, position, duration, playing
        self.show.at = self.kb.clock

    def play(self, seconds, *events, links=99):
        """events: (second, function). Several may share a second."""
        self.kb.events = {self.kb.clock + s + i * 1e-6: f for i, (s, f) in enumerate(events)}
        end = self.kb.clock + seconds
        left = [links]

        async def connect(session):
            if not left[0] or self.kb.drops and self.kb.m[0x110038BE]:
                raise OSError("no advertisement")
            left[0] -= 1
            if self.kb.kind in ("drop", "once") and self.kb.at and self.kb.n >= self.kb.at:
                self.kb.at = None  # a new connection works
            await session(self.kb)

        async def wait(s):
            self.kb.pass_time(s)

        with mock.patch("asyncio.sleep", wait):
            asyncio.run(player.play(self.p, connect, lambda: self.kb.clock < end))

    @property
    def log(self):
        return " ".join(self.said)

    def owner(self):
        return self.c.status()[5]

    def assertGone(self):
        self.assertFalse(self.kb.on or self.p.slow or self.kb.events)
        self.assertNotIn("damaged", self.log)

    # ---- normal use

    def test_plays_and_puts_the_jump_back(self):
        seen = []
        before = dict(self.kb.m)
        self.play(25, (20, lambda: seen.append((self.is_shown(RED, 20), self.kb.on, self.owner()))))
        self.assertEqual(seen, [(None, True, 1)])
        changed = {a for a in before if before[a] != self.kb.m[a]}
        self.assertTrue(all(bp.CODE <= a < bp.CODE + len(CODE) for a in changed))
        self.assertTrue(self.p.clean and self.p.touched)

    def test_a_picture_counts_as_delivered_once_it_is_shown(self):
        seen = []
        self.play(45, (3, lambda: seen.append(len(self.delivered))), (20, lambda: (seen.append(len(self.delivered)), self.song(GREEN))))
        self.assertEqual((seen, [f for f, _ in self.delivered]), ([0, 1], [("f0", "crc"), ("f1", "crc")]))

    def test_a_second_run_recognises_its_own_memory(self):
        self.play(20)
        first = self.kb.n
        self.new_player()
        self.play(20)
        self.assertEqual(len(self.saved), 1)
        self.assertLess(self.kb.n - first, first)
        self.assertGone()

    def test_next_song_sends_only_what_changed(self):
        b, c, d = picture(0x07E0, 0xFFFF), picture(0x07E0, 0x1234), picture(0x07E0, 0x4321)
        sizes = []

        def count():
            sizes.append(sum(1 for a, _, _ in self.kb.writes if a >= bp.PICTURES))

        self.play(80, (20, lambda: (count(), self.song(b))), (40, lambda: (count(), self.is_shown(b), self.song(c))),
                  (60, lambda: (count(), self.is_shown(c), self.song(d))), (75, count))
        self.assertEqual(sizes[1] - sizes[0], 475)  # second buffer: nothing known about it
        self.assertLess(sizes[2] - sizes[1], 300)  # another cover and text
        self.assertEqual(sizes[3] - sizes[2], 3)  # same cover, three lines of text

    def test_pause_seek_and_steady_play_need_few_messages(self):
        def messages():
            return sum(1 for a, n, _ in self.kb.writes if (a, n) == (bp.MAILBOX, 48))

        counts, seen = [], []
        self.play(75, (40, lambda: (counts.append(messages()), self.now(40000, playing=False))),
                  (50, lambda: seen.append(self.filled())), (52, lambda: self.now(150000)),
                  (55, lambda: seen.append(self.filled())))
        self.assertAlmostEqual(seen[0], 61, delta=1)
        self.assertAlmostEqual(seen[1], 233, delta=2)
        self.assertLessEqual(counts[0], 6)  # one per 10 s

    def test_other_page_gets_the_stock_screen(self):
        seen = []

        def look():
            seen.append((self.owner(), self.kb.on))

        self.play(45, (20, lambda: (look(), self.kb.page(2))), (25, lambda: (look(), self.kb.page(4))), (30, look))
        self.assertEqual(seen, [(1, True), (0, True), (1, True)])

    def test_the_knob_works_while_the_bar_is_shown(self):
        seen = []
        self.play(30, (20, self.kb.knob), (22, lambda: seen.append((self.owner(), self.c.status()[7], self.kb.on))))
        self.assertEqual(seen, [(0, 5, True)])

    def test_picture_without_a_bar_changes_no_pixel(self):
        seen = []
        self.play(75, (20, lambda: self.song(GREEN)), (40, lambda: self.song(OTHER, 0, 0, bar=False)),
                  (60, lambda: seen.append(self.on_screen() == struct.unpack(f">{bp.W * bp.H}H", OTHER))))
        self.assertEqual(seen, [True])
        self.assertGone()

    def test_skipping_twice_never_mixes_two_songs(self):
        seen = []

        def look():
            seen.append((self.on_screen()[10 * bp.W + 20], self.filled()))

        def skip_again(address, data):
            if address >= bp.PICTURES and self.show.picture == GREEN:
                self.song(OTHER, 150000)  # while GREEN is being sent

        self.kb.after_write = skip_again
        self.play(40, (20, lambda: self.song(GREEN)), *((20.5 + i / 4, look) for i in range(40)))
        self.assertTrue(any(v == 0x07E0 for v, _ in seen), "GREEN was never shown, so nothing was tested")
        self.assertTrue(all(n < 60 for v, n in seen if v != 0x1234), seen)
        self.assertTrue(any(v == 0x1234 and n > 225 for v, n in seen))

    # ---- while the clock is showing: everything but the jump is loaded ahead

    def wait_for_music(self):
        self.show.picture = None

    def test_a_song_after_the_clock_only_needs_its_picture(self):
        seen = []
        self.wait_for_music()
        self.play(60, (39, lambda: seen.append((self.kb.on, self.p.touched, self.said.count("The bar is on the keyboard.")))),
                  (40, lambda: self.song(RED)), (46, lambda: seen.append((self.is_shown(RED, 6), self.owner()))))
        self.assertEqual(seen, [(False, False, 0), (None, 1)])
        self.assertGone()

    def test_waiting_for_music_needs_little_traffic(self):
        self.wait_for_music()
        counts = []
        self.play(140, (20, lambda: counts.append(self.kb.n)), (139, lambda: counts.append(self.kb.n)))
        self.assertLess(counts[1] - counts[0], 119 * 6)  # 6 reads a second are about a fifth of the time
        self.assertEqual([a for a, _, _ in self.kb.writes if a >= bp.PICTURES or a == bp.PATCH], [])

    def test_memory_that_changes_while_waiting_is_noticed_and_never_runs(self):
        for address in (bp.CODE, bp.CODE + len(CODE) - 1):
            with self.subTest(address=hex(address)):
                self.again()
                self.wait_for_music()
                with self.assertRaisesRegex(player.Stop, "changed while"):
                    self.play(80, (20, lambda: self.kb.poke(address, b"\xEE")), (60, lambda: self.song(RED)))
                self.assertNotIn(bp.PATCH, [a for a, _, _ in self.kb.writes])

    def test_asleep_at_any_moment_while_waiting(self):
        for start in (0.3, 3, 6, 8, 12, 20):
            for length in (1, LOST - 0.5, LOST + 0.5, 20):
                for song in (start + 0.1, start + length + 0.1, 45):
                    with self.subTest(start=start, length=length, song=song):
                        self.again()
                        self.kb.forgetful = True
                        self.wait_for_music()
                        self.play(75, (start, lambda: self.kb.sleep_display(PANEL_OFF)), (start + length, lambda: self.kb.wake_display(PANEL_OFF)),
                                  (song, lambda: self.song(RED)), (73, lambda: self.is_shown(RED, 73 - song)))
                        self.assertGone()

    # ---- the display falls asleep

    def test_sleep_takes_the_bar_out_and_the_picture_page_brings_it_back(self):
        for lost in (False, True):
            with self.subTest(lost=lost):
                self.again()
                self.kb.forgetful = lost
                seen = []
                self.play(80, (20, self.kb.sleep_display), (40, self.kb.wake_display), (50, lambda: self.kb.page(4)),
                          (70, lambda: seen.append((self.is_shown(RED, 70), self.owner()))))
                self.assertEqual(seen, [(None, 1)])
                self.assertGone()
                self.assertEqual("lost while" in self.log, lost)
                self.assertEqual(self.p.count["left"], 1)

    def test_panel_switched_off_with_the_link_up(self):
        for lost in (False, True):
            for start in (0.3, 6, 9, 11, 13, 20):
                for length in (0.3, 4, LOST - 0.5, LOST + 0.5, 20):
                    with self.subTest(lost=lost, start=start, length=length):
                        self.again()
                        self.kb.forgetful = lost
                        seen = []
                        self.play(65, (start, lambda: self.kb.sleep_display(PANEL_OFF)), (start + length, lambda: self.kb.wake_display(PANEL_OFF)),
                                  (63, lambda: seen.append((self.is_shown(RED, 63), self.owner()))))
                        self.assertEqual(seen, [(None, 1)])
                        self.assertGone()

    def test_asleep_at_any_moment_of_the_first_upload(self):
        """With memory that is lost during a longer sleep, and for sleeps that end while the PC is still busy."""
        for slow in (False, True):
            for start in (0.3, 2, 6, 9, 11, 13, 15):
                for length in (1, LOST - 0.5, LOST + 0.5, 30):
                    with self.subTest(slow=slow, start=start, length=length):
                        self.again()
                        self.kb.forgetful = True
                        self.p.slow = slow
                        self.play(65, (start, self.kb.sleep_display), (start + length, self.kb.wake_display),
                                  (start + length + 1, lambda: self.kb.page(4)), (63, lambda: self.is_shown(RED, 63)))
                        self.assertFalse(self.kb.on or self.kb.events)
                        self.assertNotIn("damaged", self.log)

    def test_every_guard_against_a_sleeping_display_works_alone(self):
        """The display falls asleep right after one particular write of the first upload."""
        packets = -(-bp.FRAME_BYTES // bp.DATA_PER_WRITE)
        for moment in ("first packet", "last packet", "message", "stalled message"):
            with self.subTest(moment=moment):
                self.again()
                kb = self.kb
                kb.forgetful = True
                late, count, slept = [], [0], []

                def after(address, data):
                    if kb.dark:
                        late.append((address, len(data)))
                    count[0] += address >= bp.PICTURES
                    now = {"first packet": count[0] == 1, "last packet": count[0] == packets}.get(
                        moment, address == bp.MAILBOX and len(data) == 48)
                    if slept or not now:
                        return
                    slept.append(True)
                    kb.sleep_display()
                    if moment == "stalled message":
                        kb.pass_time(LOST + 0.2)
                        kb.wake_display()
                        kb.page(4)
                        self.assertFalse(late)
                        return
                    kb.events.update({kb.clock + 5: kb.wake_display, kb.clock + 6: lambda: kb.page(4)})

                kb.after_write = after
                self.play(60, (58, lambda: self.is_shown(RED, 58)))
                self.assertTrue(slept)
                self.assertFalse(kb.on or kb.events)
                self.assertTrue(all(a >= bp.PICTURES for a, _ in late), late)
                self.assertLessEqual(len(late), player.LOOK if moment == "first packet" else 0)

    def test_relaxed_link(self):
        """Windows may give the link a 60 ms interval: about 126 ms per read."""
        self.kb.reading = 0.126
        self.kb.forgetful = True
        seen = []
        self.play(150, (68, lambda: seen.append(self.is_shown(RED, 68))), (70, self.kb.sleep_display), (75, self.kb.wake_display),
                  (76, lambda: self.kb.page(4)), (148, lambda: seen.append(self.is_shown(RED, 148))))
        self.assertEqual(len(seen), 2)
        self.assertFalse(self.kb.on)

    def sleeps(self, before=None, after=None, start=30):
        """Like the real keyboard: no link while the display sleeps, then page 0 and page 1. Returns (page, owner) at the end."""
        end = []
        self.kb.drops = True
        more = [(25, lambda: self.kb.page(before))] if before is not None else []
        more += [(54, lambda: self.kb.page(after))] if after is not None else []
        self.play(100, (start, self.kb.sleep_display), (50, self.kb.wake_display),
                  (98, lambda: end.append((self.c.var("t_page"), self.owner()))), *more)
        self.assertGone()
        self.assertTrue(self.p.clean)
        return end[0]

    def test_the_bar_comes_back_by_itself_after_waking(self):
        for lost, animation in ((False, 1.8), (True, 1.8), (False, 25)):
            with self.subTest(lost=lost, animation=animation):
                self.again()
                self.kb.forgetful, self.kb.animation = lost, animation
                self.assertEqual(self.sleeps(), (4, 1))
                self.assertEqual(self.p.count["link lost"], 1)
        for start in (3, 8, 13):  # before the payload was ever asked for the page
            with self.subTest(start=start):
                self.again()
                self.assertEqual(self.sleeps(start=start), (4, 1))

    def test_after_waking_another_page_is_left_alone(self):
        for before, after, page in ((2, None, 1), (1, None, 1), (None, 3, 3)):  # 3: the user was faster than the PC
            with self.subTest(before=before, after=after):
                self.again()
                self.assertEqual(self.sleeps(before, after), (page, 0))

    def test_page_1_picked_by_hand_stays(self):
        seen = []
        self.play(60, (35, lambda: self.kb.page(1)), (58, lambda: seen.append((self.c.var("t_page"), self.owner()))))
        self.assertEqual(seen, [(1, 0)])

    def test_link_lost_by_a_sleep_during_the_installation(self):
        kb = self.kb
        kb.drops = kb.forgetful = True
        slept = []

        def after(address, data):
            if bp.CODE <= address < bp.CODE + len(CODE) and not slept:
                slept.append(True)
                kb.sleep_display()
                kb.events[kb.clock + 20] = kb.wake_display

        kb.after_write = after
        self.play(80, (78, lambda: self.is_shown(RED, 78)))
        self.assertTrue(slept)
        self.assertGone()
        self.assertIn("lost while", self.log)

    def test_sleep_that_the_pc_did_not_see(self):
        def away():
            self.kb.sleep_display()
            self.kb.pass_time(35)
            self.kb.wake_display()
            self.kb.page(4)

        self.kb.forgetful = True
        self.play(80, (20, away), (78, lambda: self.is_shown(RED, 78)))
        self.assertGone()
        self.assertIn("lost while", self.log)

    def test_new_song_during_a_sleep_that_loses_the_memory(self):
        self.kb.forgetful = True
        self.play(80, (20, lambda: self.song(GREEN)), (35, self.kb.sleep_display), (40, lambda: self.song(OTHER)),
                  (50, self.kb.wake_display), (51, lambda: self.kb.page(4)), (78, lambda: self.is_shown(OTHER, 38)))
        self.assertGone()

    # ---- things go wrong

    def test_damaged_picture_is_never_shown(self):
        self.kb.lose = 5
        seen = []
        self.play(40, (35, lambda: seen.append(self.is_shown(RED, 35))))
        self.assertEqual((len(seen), self.p.count["damaged"]), (1, 1))
        self.assertFalse(any([fast for a, _, fast in self.kb.writes if a >= bp.PICTURES][475:]))

    def test_code_that_arrives_garbled_never_runs(self):
        self.kb.garble = True
        with self.assertRaisesRegex(player.Stop, "Readback"):
            self.play(20)
        self.assertFalse(any(a == bp.PATCH for a, _, _ in self.kb.writes))

    def test_payload_that_stands_still_or_does_not_listen_is_taken_out(self):
        with self.assertRaisesRegex(player.Stop, "stands still"):
            self.play(30, (20, lambda: setattr(self.kb, "still", True)))
        self.assertFalse(self.kb.on)
        self.assertTrue(self.p.clean)
        self.again()
        self.kb.deaf = True
        self.play(20)
        self.assertFalse(self.kb.on)

    def test_undo_touches_only_our_jump(self):
        asyncio.run(player.undo(self.kb))
        self.assertEqual(self.kb.writes, [])
        self.kb.still = True
        self.kb.poke(bp.CODE, CODE)
        self.kb.poke(bp.PATCH, bp.PATCH_NEW)
        asyncio.run(player.undo(self.kb))
        self.assertEqual((self.kb.peek(bp.JUMP, 10), len(self.kb.writes)), (bp.JUMP_ORIGINAL, 1))
        self.kb.m[bp.PATCH] ^= 1
        with self.assertRaises(player.Stop):
            asyncio.run(player.undo(self.kb))
        self.assertEqual(len(self.kb.writes), 1)

    def test_lost_connection_ends_by_itself(self):
        self.play(20)
        n = self.kb.n  # how many operations 20 s take
        self.again()
        self.kb.kind, self.kb.at = "drop", n - 20  # the bar is on, and not yet being taken out
        with self.assertRaises(OSError):
            self.play(20, links=1)
        self.assertTrue(self.kb.on and self.p.lost and self.p.touched and not self.p.clean)
        self.kb.run(31)
        self.assertFalse(self.kb.on)

    def one_fault_while_waiting(self, kind):
        def run():
            self.wait_for_music()
            self.play(24, (16, lambda: self.song(RED)))

        run()
        total = self.kb.n
        for at in {*range(1, 420, 5), *range(total - 120, total + 1, 3)}:
            self.again()
            self.kb.kind, self.kb.at = kind, at
            try:
                run()
            except (OSError, player.Stop, asyncio.CancelledError):
                pass
            self.kb.kind = None
            self.kb.run(31)
            self.assertFalse(self.kb.on, (kind, at))

    def test_one_lost_operation_while_waiting(self):
        self.one_fault_while_waiting("once")

    def test_ctrl_c_while_waiting(self):
        self.one_fault_while_waiting("cancel")

    def one_fault_anywhere(self, kind):
        """The simulator checks what runs and what is overwritten; afterwards the stock screen must come back."""
        self.play(18)
        total = self.kb.n
        self.assertGreater(total, 600)
        # shortcut: every 7th operation and every 2nd outside the picture; all of them if this ever fails
        for at in sorted({*range(1, total, 7), *range(1, 160, 2), *range(total - 120, total + 1, 2)}):
            self.again()
            self.kb.kind, self.kb.at = kind, at
            try:
                self.play(18)
            except (OSError, player.Stop, asyncio.CancelledError):
                pass
            self.kb.kind = None
            if self.p.clean or not self.p.touched:
                self.assertFalse(self.kb.on, (kind, at))
            self.kb.run(31)
            self.assertFalse(self.kb.on, (kind, at))

    def test_one_lost_operation_anywhere(self):
        self.one_fault_anywhere("once")

    def test_ctrl_c_anywhere(self):
        self.one_fault_anywhere("cancel")

    def test_new_program_run_after_a_crash(self):
        async def crash():
            self.p.kb = self.kb
            for _ in range(6):
                await self.p.step()
                await self.kb.sleep(1)

        asyncio.run(crash())
        self.assertTrue(self.kb.on)
        self.new_player()
        self.play(15)
        self.assertFalse(self.kb.on)
        self.assertIn("earlier run", self.log)
        self.assertEqual(len(self.saved), 1)

    def test_unknown_firmware_or_changed_jump_writes_nothing(self):
        for address in (0x11001433, bp.JUMP, bp.PATCH + 3):
            with self.subTest(address=hex(address)):
                self.again()
                self.kb.m[address] ^= 1
                with self.assertRaises(player.Stop):
                    self.play(5)
                self.assertEqual((self.kb.writes, self.saved, self.p.touched), ([], [], False))


class ProtocolTests(unittest.TestCase):
    def test_the_payload_is_the_one_that_was_tested_on_the_keyboard(self):
        code = (REPO / "bar_payload" / "payload.bin").read_bytes()
        self.assertEqual((len(code), hashlib.sha256(code).hexdigest()), (bp.CODE_BYTES, player.CODE_SHA))

    def test_only_the_reviewed_reads_and_writes_are_possible(self):
        for address, data in ((bp.PATCH, b"\0\0\0\0"), (bp.PATCH - 4, bp.PATCH_NEW), (bp.PATCH, bp.PATCH_NEW + b"\0"), (bp.JUMP, bp.PATCH_NEW),
                              (bp.MAILBOX + 255, b"\0\0"), (bp.CODE + bp.CODE_BYTES - 1, b"\0\0"), (bp.CODE - 1, b"\0"),
                              (bp.PICTURES - 1, b"\0"), (bp.PICTURES + 2 * bp.FRAME_BYTES - 1, b"\0\0"), (bp.MAILBOX, b""),
                              (bp.PICTURES, bytes(bp.DATA_PER_WRITE + 1))):
            with self.assertRaises(ValueError):
                bp.write_request(address, data)
        for address in (0, bp.MAILBOX + 8, bp.MAILBOX - 16, bp.PICTURES, 0x11001060):
            with self.assertRaises(ValueError):
                bp.read_request(address)

    def test_the_bar_stays_clear_of_names_and_label(self):
        self.assertTrue(138 <= bp.BAR[1] and bp.BAR[1] + bp.BAR[3] <= 150)

    def test_changes_turn_the_old_picture_into_the_new_one(self):
        r = random.Random(1)
        for n, most in ((0, 0), (1, 1), (300, 300)):
            old = r.randbytes(bp.FRAME_BYTES)
            new = bytearray(old)
            for _ in range(n):
                i = r.randrange(0, bp.FRAME_BYTES, 2)
                new[i:i + 2] = b"\1\2"
            got = bytearray(old)
            parts = list(bp.changes(old, bytes(new)))
            for i, part in parts:
                self.assertTrue(0 < len(part) <= bp.DATA_PER_WRITE and i % 4 == 0 == len(part) % 4)
                got[i:i + len(part)] = part
            self.assertEqual(got, new)
            self.assertLessEqual(len(parts), most)
        self.assertEqual(b"".join(p for _, p in bp.changes(b"", old)), old)


if __name__ == "__main__":
    unittest.main()
