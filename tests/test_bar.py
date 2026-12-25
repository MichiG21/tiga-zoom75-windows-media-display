"""Offline tests for tiga_bar.py and tiga_bar_state.py. The keyboard is simulated, the uploader is a function."""
from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

from bar_sim import CODE, SimulatedKeyboard, picture

import tiga_bar
import tiga_bar_player as player
import tiga_bar_protocol as bp
import tiga_bar_state

RED, GREEN, CLOCK, CLOCK2 = picture(0xF800), picture(0x07E0), picture(0x0101), picture(0x0202)


class DisplayTests(SimulatedKeyboard):
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.stream = self.dir / "stream.bin"
        self.uploads, self.frames, self.code = [], 0, 0
        self.links, self.linked = 0, False
        self.reachable = lambda: not (self.kb.drops and self.kb.dark)
        self.new_display()
        self.out = io.StringIO()

        async def wait(seconds):
            self.kb.pass_time(seconds)

        for p in (mock.patch.object(tiga_bar.time, "sleep", self.kb.pass_time), mock.patch("asyncio.sleep", wait),
                  contextlib.redirect_stdout(self.out), contextlib.redirect_stderr(io.StringIO())):
            p.__enter__()
            self.addCleanup(p.__exit__, None, None, None)
        self.side(".device", "address=AA\nname=Zoom75 Tiga\n")

    def new_display(self, stack="stack-1"):
        self.display = tiga_bar.Display(self.stream, self.dir / "logs", ["uploader", "--live"], CODE, self.connect, self.uploader, stack)

    # ---- the other programs

    def side(self, ext, text=None):
        path = self.stream.with_name(self.stream.name + ext)
        if text is None:
            return path.read_text(encoding="utf-8") if path.exists() else None
        path.write_text(text, encoding="utf-8")

    async def connect(self, address, trace, action):
        self.assertEqual(address, "AA")
        self.links += 1
        if not self.reachable():
            self.kb.pass_time(15)
            raise OSError("no advertisement")
        self.kb.pass_time(3)
        self.linked = True
        try:
            await action(self.kb)
        finally:
            self.linked = False

    def uploader(self, command):
        """The normal uploader: one frame with --once, otherwise until it is stopped."""
        self.assertFalse(self.kb.on, "a normal upload while the bar is on the keyboard")
        self.assertFalse(self.linked, "a normal upload while this program holds the link")
        self.uploads.append((self.shown(), "--once" in command))
        self.kb.pass_time(5)
        if not self.code:
            values = dict(line.split("=") for line in self.side(".frame").splitlines())
            self.side(".delivered", f"frame_id={values['frame_id']}\ncrc32={values['crc32']}\n")
        return self.code

    def render(self, pic, song=True, name="", **media):
        """What the renderer does for one frame, in its order."""
        self.frames += 1
        data = b"header" + pic + b"\xfc\xff\0\0"
        crc = f"{zlib.crc32(data):08x}"
        self.side(".frame", f"frame_id=f{self.frames}\ncrc32={crc}\n")
        self.stream.write_bytes(data)
        os.utime(self.stream, ns=(self.frames * 10**9,) * 2)
        state = {"crc32": crc, "media": song}
        if song:
            state.update({"bar": True, "position": 0, "duration": 200000, "playing": True, "at": self.kb.clock, **media})
        self.side(".media", json.dumps(state))

    def shown(self):
        pic = self.stream.read_bytes()[6:-4]
        return {RED: "red", GREEN: "green", CLOCK: "clock", CLOCK2: "clock2"}[pic]

    def run_for(self, seconds, *events):
        self.kb.events = {self.kb.clock + s + i * 1e-6: f for i, (s, f) in enumerate(events)}
        self.kb.events[self.kb.clock + seconds] = lambda: self.side(".stop", "x")
        code = self.display.run()
        self.assertFalse(self.kb.events)
        return code

    def delivered(self):
        return dict(line.split("=") for line in self.side(".delivered").splitlines())["frame_id"]

    def runs(self):
        path = self.dir / "logs" / "progress_bar_runs.log"
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    # ---- normal use

    def test_clock_songs_clock(self):
        seen = []

        def look(pic, second):
            return lambda: seen.append((self.is_shown(pic, second), self.kb.on, self.delivered()))

        self.render(CLOCK, song=False)
        code = self.run_for(120, (10, lambda: self.render(RED)), (40, look(RED, 30)), (41, lambda: self.render(GREEN)),
                            (61, look(GREEN, 20)), (62, lambda: self.render(CLOCK2, song=False)))
        self.assertEqual((code, self.uploads), (0, [("clock", True), ("clock2", True)]))
        self.assertEqual(seen, [(None, True, "f2"), (None, True, "f3")])
        self.assertEqual(self.delivered(), "f4")
        self.assertIsNone(self.side(".bar"))
        self.assertEqual(len(self.runs()), 1)
        self.assertRegex(self.runs()[0], r"run 1  ok  0 min (4[89]|5\d) s  2 pictures, left 0 times by itself, link lost 0 times, 0 damaged")

    def test_a_stop_takes_the_bar_out(self):
        self.render(RED)
        self.assertEqual(self.run_for(30), 0)
        self.assertFalse(self.kb.on)
        self.assertEqual((self.uploads, self.side(".bar")), ([], None))

    def test_the_same_clock_again_is_not_sent_twice(self):
        self.render(CLOCK, song=False)
        self.run_for(30, (10, lambda: self.render(CLOCK, song=False)))
        self.assertEqual((len(self.uploads), self.delivered()), (1, "f2"))

    def test_a_clock_after_a_song_is_sent_even_if_it_was_shown_before(self):
        self.render(CLOCK, song=False)
        self.run_for(90, (10, lambda: self.render(RED)), (40, lambda: self.render(CLOCK, song=False)))
        self.assertEqual(self.uploads, [("clock", True)] * 2)

    def test_position_and_pause_reach_the_keyboard(self):
        seen = []

        def state(**media):
            old = json.loads(self.side(".media"))
            self.side(".media", json.dumps({**old, "at": self.kb.clock, **media}))

        self.render(RED)
        self.run_for(60, (30, lambda: state(position=100000)), (35, lambda: seen.append(self.filled())),
                     (36, lambda: state(position=106000, playing=False)), (50, lambda: seen.append(self.filled())))
        self.assertAlmostEqual(seen[0], 160, delta=2)
        self.assertAlmostEqual(seen[1], 161, delta=1)

    def test_nothing_is_sent_before_the_renderer_has_written_a_frame(self):
        self.stream.write_bytes(b"template" + RED)
        self.assertEqual(self.run_for(10), 0)
        self.assertEqual((self.uploads, self.kb.writes), ([], []))

    def test_half_written_frames_wait(self):
        self.render(RED)
        old = self.side(".media")
        self.render(GREEN)
        new = self.side(".media")
        self.side(".media", old)
        self.run_for(30, (2, lambda: self.side(".media", new)), (28, lambda: self.is_shown(GREEN)))
        self.assertEqual(self.uploads, [])

    def test_without_a_known_keyboard_the_uploader_finds_it(self):
        self.stream.with_name(self.stream.name + ".device").unlink()
        self.render(RED)
        self.run_for(30, (10, lambda: self.side(".device", "address=AA\n")), (29, lambda: self.assertTrue(self.kb.on)))
        self.assertEqual(self.uploads, [("red", True)])

    def test_music_that_starts_while_the_keyboard_is_still_searched_for(self):
        seen = []

        def back():
            self.reachable = lambda: True

        self.reachable = lambda: False
        self.render(RED)
        self.run_for(120, (50, back), (100, lambda: seen.append((self.is_shown(RED, 100), "logged" in self.side(".bar"), "started_at" in self.side(".bar")))))
        self.assertEqual(seen, [(None, False, True)])
        self.assertIn("run 1  ok  1 min 0", self.runs()[0])  # from the moment it was found
        self.assertIsNone(self.side(".bar"))

    # ---- while the clock is showing

    def test_a_song_after_the_clock_is_there_in_five_seconds(self):
        seen = []
        self.render(CLOCK, song=False)
        self.run_for(90, (40, lambda: seen.append((self.linked, self.kb.on, self.side(".bar"), self.delivered()))), (41, lambda: self.render(RED)),
                     (46, lambda: seen.append(self.is_shown(RED, 5))), (48, lambda: seen.append(self.delivered())))
        self.assertEqual(seen, [(True, False, None, "f1"), None, "f2"])
        self.assertEqual((self.uploads, len(self.runs())), ([("clock", True)], 1))
        self.assertRegex(self.runs()[0], r"run 1  ok  0 min (49|50) s")  # the wait before it does not count

    def test_another_clock_while_waiting_is_uploaded_and_the_wait_goes_on(self):
        self.render(CLOCK, song=False)
        self.run_for(90, (30, lambda: self.render(CLOCK2, song=False)), (60, lambda: self.render(CLOCK2, song=False)),
                     (80, lambda: self.assertTrue(self.linked)))
        self.assertEqual((self.uploads, self.delivered(), self.runs()), ([("clock", True), ("clock2", True)], "f3", []))

    def test_a_link_lost_while_waiting_is_not_searched_for_until_the_music_starts(self):
        def gone():
            self.reachable = lambda: False
            self.kb.kind, self.kb.at = "drop", self.kb.n

        def back():
            self.kb.kind, self.reachable = None, lambda: True
            self.render(RED)

        links = []
        self.render(CLOCK, song=False)
        self.run_for(300, (30, gone), (60, lambda: links.append(self.links)), (240, lambda: links.append(self.links)), (241, back),
                     (270, lambda: self.is_shown(RED, 29)))
        self.assertEqual(links[0], links[1])
        self.assertLessEqual(links[0], 2)
        self.assertEqual(self.uploads, [("clock", True)])

    def test_the_pc_going_off_while_waiting_is_no_run(self):
        self.render(CLOCK, song=False)
        self.kb.events = {self.kb.clock + 30: lambda: (_ for _ in ()).throw(KeyboardInterrupt())}
        with self.assertRaises(KeyboardInterrupt):
            self.display.run()
        self.assertIsNone(self.side(".bar"))
        self.new_display()
        self.run_for(20)
        self.assertEqual(self.runs(), [])

    def test_a_problem_while_waiting_leaves_the_clock_and_the_next_song_goes_the_normal_way(self):
        self.render(CLOCK, song=False)
        self.kb.events = {self.kb.clock + 30: lambda: self.kb.poke(bp.CODE, b"\xEE"), self.kb.clock + 90: lambda: self.render(RED),
                          self.kb.clock + 150: lambda: self.side(".stop", "x")}
        self.assertEqual(self.display.run(), 0)
        self.assertEqual((self.uploads, self.kb.on), ([("clock", True), ("red", False)], False))
        self.assertIn("PROBLEM", self.runs()[0])

    # ---- things go wrong

    def test_unknown_firmware_means_the_normal_uploader_does_everything(self):
        self.kb.m[0x11001433] ^= 1
        self.render(RED)
        self.assertEqual(self.display.run(), 0)
        self.assertEqual((self.uploads, self.kb.writes, self.side(".bar")), ([("red", False)], [], None))
        self.assertIn("PROBLEM", self.runs()[0])
        self.assertIn("another firmware", self.runs()[0])

    def test_after_a_problem_the_bar_stays_off_until_the_stack_starts_again(self):
        self.kb.m[0x11001433] ^= 1
        self.render(RED)
        self.code = 10  # the supervisor starts this program again after such an exit
        self.assertEqual(self.display.run(), 10)
        self.new_display()
        self.assertEqual(self.display.run(), 10)
        self.assertEqual((self.uploads, len(self.runs())), ([("red", False)] * 2, 1))
        self.kb.m[0x11001433] ^= 1
        self.new_display("stack-2")
        self.run_for(30, (25, lambda: self.assertTrue(self.kb.on)))
        self.assertEqual(len(self.uploads), 2)

    def test_bar_that_stands_still_is_taken_out_and_the_uploader_takes_over(self):
        self.render(RED)
        self.kb.events = {self.kb.clock + 20: lambda: setattr(self.kb, "still", True)}
        self.assertEqual(self.display.run(), 0)
        self.assertEqual((self.uploads, self.kb.on), ([("red", False)], False))
        self.assertIn("stands still", self.runs()[0])
        self.assertTrue((self.dir / "logs" / "progress_bar_trace.log").exists())

    def test_bar_that_cannot_be_taken_out_halts_the_stack(self):
        self.render(RED)

        def hang():
            self.kb.still = True
            self.kb.after_write = lambda address, data: address == bp.PATCH and self.kb.poke(bp.PATCH, bp.PATCH_NEW)

        self.kb.events = {self.kb.clock + 20: hang}
        self.assertEqual(self.display.run(), 20)
        self.assertEqual(self.uploads, [])
        self.assertIn("code=20", self.side(".exit"))
        self.assertIsNotNone(self.side(".bar"))

    def test_lost_link_at_the_end_waits_until_the_bar_has_left_by_itself(self):
        def gone():
            self.reachable = lambda: False
            self.kb.kind, self.kb.at = "drop", self.kb.n
            self.render(CLOCK, song=False)

        self.render(RED)
        self.run_for(120, (30, gone))
        self.assertEqual(self.uploads, [("clock", True)])  # self.uploader checks that the bar is gone

    def test_after_a_minute_without_a_link_nothing_waits(self):
        def gone():
            self.reachable = lambda: False
            self.kb.kind, self.kb.at = "drop", self.kb.n

        self.render(RED)
        self.run_for(110, (30, gone), (90, lambda: self.render(CLOCK, song=False)))
        self.assertEqual(self.uploads, [("clock", True)])

    def test_a_run_whose_link_was_lost_at_the_end_is_counted_once(self):
        def gone():
            self.reachable = lambda: False
            self.kb.kind, self.kb.at = "drop", self.kb.n

        self.render(RED)
        self.run_for(40, (30, gone))
        self.assertIsNotNone(self.side(".bar"))  # the next upload still has to wait for it
        self.stream.with_name(self.stream.name + ".stop").unlink()
        self.kb.kind, self.reachable = None, lambda: True
        self.render(CLOCK, song=False)
        self.new_display()
        self.run_for(80)
        self.assertEqual((self.uploads, len(self.runs())), ([("clock", True)], 1))
        self.assertIn("run 1  ok", self.runs()[0])

    def test_an_earlier_run_that_was_cut_off_is_waited_for_and_logged(self):
        self.render(RED)
        self.kb.events = {self.kb.clock + 30: lambda: (_ for _ in ()).throw(KeyboardInterrupt())}
        with mock.patch.object(player.Player, "end", side_effect=OSError("killed")), self.assertRaises(KeyboardInterrupt):
            self.display.run()
        self.assertTrue(self.kb.on)
        self.render(CLOCK, song=False)
        self.new_display()
        self.run_for(80)
        self.assertEqual(self.uploads, [("clock", True)])
        self.assertRegex(self.runs()[0], "run 1  CUT OFF  0 min 2[67] s")

    def test_a_cut_off_run_is_waited_for_even_if_the_keyboard_was_not_found_since(self):
        self.render(RED)
        self.kb.events = {self.kb.clock + 30: lambda: (_ for _ in ()).throw(KeyboardInterrupt())}
        with mock.patch.object(player.Player, "end", side_effect=OSError("killed")), self.assertRaises(KeyboardInterrupt):
            self.display.run()
        self.reachable = lambda: False
        self.new_display()
        self.run_for(80, (10, lambda: self.render(CLOCK, song=False)))
        self.assertEqual((self.uploads, len(self.runs())), ([("clock", True)], 1))  # self.uploader checks that the bar is gone
        self.side(".stop", "x")
        self.new_display()
        self.display.run()
        self.assertEqual(len(self.runs()), 1)

    def test_a_failed_upload_ends_with_the_uploaders_code(self):
        self.code = 20
        self.render(CLOCK, song=False)
        self.assertEqual(self.display.run(), 20)

    def test_no_bar_while_an_upload_is_unfinished(self):
        self.side(".session", "frame_id=f0\n")
        self.code = 20
        self.render(RED)
        self.assertEqual((self.display.run(), self.kb.writes), (20, []))


class MainTests(unittest.TestCase):
    def test_a_damaged_payload_keeps_the_bar_off(self):
        made = []

        def run(display):
            made.append(display.bar_on)
            return 0

        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.TextIOWrapper(io.BytesIO())), \
                contextlib.redirect_stderr(io.TextIOWrapper(io.BytesIO())), mock.patch.object(tiga_bar.Display, "run", run):
            args = ["--stream", d + "/s", "--logs", d, "--stack", "x", "--confirm-flow-watch", "--", "uploader"]
            tiga_bar.main(args)
            (Path(d) / "payload").write_bytes(b"x")
            with mock.patch.object(tiga_bar, "PAYLOAD", Path(d) / "payload"):
                tiga_bar.main(args)
            tiga_bar.main([a for a in args if a != "--confirm-flow-watch"])
        self.assertEqual(made, [True, False])  # and the dry run runs nothing


class StateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "stream.bin.media"
        self.media = {"present": True, "state": "Playing", "title": "A", "source": "s", "position_ms": 1000,
                      "position_age_ms": 500, "duration_ms": 9000}
        self.saves = 0
        self.b = tiga_bar_state.BarState(
            self.path, snapshot=lambda: dict(self.media), render_media=lambda m: m["title"], render_standby=lambda reason="": "clock",
            render_black=lambda: "black", write_display=lambda image, reason: (f"id-{image}", f"crc-{image}"))
        save = self.b.save

        def counted():
            self.saves += 1
            save()

        self.b.save = counted

    def state(self):
        return json.loads(self.path.read_text())

    def start(self):
        self.assertEqual(self.b.write_display(self.b.render_media(self.b.snapshot()), "x"), ("id-A", "crc-A"))
        return self.saves

    def test_position_includes_its_age_only_while_playing(self):
        self.start()
        s = self.state()
        self.assertEqual((s["crc32"], s["media"], s["bar"], s["position"], s["duration"], s["playing"]), ("crc-A", True, True, 1500, 9000, True))
        self.media["state"] = "Paused"
        self.b.snapshot()
        self.assertEqual((self.state()["position"], self.state()["playing"]), (1000, False))

    def test_next_song_is_silent_until_its_picture(self):
        n = self.start()
        self.media.update(title="B", position_ms=0)
        m = self.b.snapshot()
        self.assertEqual(self.saves, n)
        self.b.write_display(self.b.render_media(m), "x")
        self.assertEqual((self.state()["crc32"], self.state()["position"]), ("crc-B", 500))

    def test_bar_stops_when_the_player_is_closed_or_something_paused_takes_over(self):
        def broken():
            raise RuntimeError("helper")

        for change in (lambda: self.media.update(present=False, state=None, title=None), lambda: self.media.update(title="B", state="Paused"),
                       lambda: setattr(self.b, "_snapshot", broken)):
            self.setUp()
            n = self.start()
            change()
            for _ in range(2):
                with contextlib.suppress(RuntimeError):
                    self.b.snapshot()
            self.assertEqual((self.saves, self.state()["playing"]), (n + 1, False))
            self.assertAlmostEqual(self.state()["position"], 1500, delta=300)

    def test_length_changes_before_the_title_are_ignored(self):
        n = self.start()
        self.media.update(position_ms=0, duration_ms=7000)
        self.b.snapshot()
        self.assertEqual(self.saves, n)
        self.media["duration_ms"] = 0
        self.b.snapshot()
        self.assertEqual((self.state()["bar"], self.state()["duration"]), (True, 9000))

    def test_clock_and_black_screen_are_no_songs(self):
        for image in (self.b.render_standby, self.b.render_black):
            self.start()
            self.b.write_display(image(), "x")
            self.assertFalse(self.state()["media"])
            n = self.saves
            self.b.snapshot()
            self.assertEqual(self.saves, n)


if __name__ == "__main__":
    unittest.main()
