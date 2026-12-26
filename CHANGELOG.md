# Bundle changelog

## v0.4.0-beta.1 (2026-12-26)

### Live progress bar (experimental, off by default)

- **Songs can now show a progress bar that moves.** A small program in unused memory of the display
  chip draws it, so only the position is sent, and a new song's picture arrives in about 1 to 2.5 s.
  While the clock is showing, everything but the picture is loaded in advance. The clock itself still
  goes through the normal upload. It runs only on the one firmware it was made for; on
  anything unexpected the bar is taken out and songs are shown the normal way until the next start.
  `STATUS_STACK.ps1` counts its runs. How to turn it on: `bar_payload/README.md`. Not in the
  installer yet. Tested with 50 uploads in a row on one keyboard, without a problem.

### Speed

- **One frame per upload instead of two identical ones: about 5 to 6 s instead of 8 to 10 s.** The
  keyboard shows the image fully and still accepts the two-frame layout. `$DlxFrames` in
  `tiga_supervisor_common.ps1` switches back to two frames. Since 2026-11-14, 10 of 833 uploads were
  interrupted on the development PC, and all of them recovered through the automatic retries.
- **Far fewer failed first uploads after connecting.** The uploader now asks Windows for a fast,
  steady Bluetooth link as soon as it connects. In a test over five weeks, 0 of 23 first uploads
  failed with it and 5 of 20 without. Since it is always on, 1 of 11 failed. It may use more battery
  while the keyboard is unplugged.
- **About 0.12 s less wait before each upload after the first on a connection.** The uploader paused
  there to discard leftover messages, but in 1,436 such uploads none was ever logged. It keeps the
  pause for the first upload and within a second of the previous one. None of the 87 uploads without
  it failed.

### Display Control

- **"Standby + Shut Down" is now called "Standby, then shut down PC".** A tester found the old name unclear:
  it shuts Windows down, not the keyboard. What it does is unchanged.

### Renderer

- **A command is no longer lost when its acknowledgement is being read.** Windows won't replace a
  file another program has open, so if Display Control or the soak tool was reading the ack at that
  moment, the renderer crashed. At restart it treats the command file as stale, so the command (for
  example Standby) was dropped and never acknowledged, and Display Control waited out its timeout.
  The renderer now retries for about a second, then again on every poll until the ack lands. The
  frame record and the stream get the same retry.
- **The clock comes back when Spotify gets stuck at the end of a song.** Spotify can go on reporting
  "Playing" while it stands still at the end, so the last song stayed on the display, and at startup
  it replaced the clock after 15 s. A song standing still at its end now counts as stopped.
- **No more upload of the old title with the next song's length.** Spotify often reports the new length
  1 to 2 s before the new title, and each of these mixed pictures (about 1 in 10) held up the real one.
  Videos that switch between a length and "unknown" are no longer uploaded again each time (PR #60).

### Uploads and recovery

- **An upload cut off by the PC going to sleep or shutting down is now retried,** like a sudden
  failure: 120 s, sharing the 3 retries. It used to halt and wait for a battery disconnect, so one
  shutdown during an upload left the display dark for days. The supervisor finds the sleep or
  shutdown in Windows' System log. If it went down with the PC, it picks the retry up at the next
  login. Whether such a retry completes without a reset isn't proven yet
  (`docs/design/RETRY_RECOVERY.md`).
- **A slowing failure now gets automatic retries too,** with no power-off: 300 s apart, sharing the 3
  retries per incident with sudden failures, which still wait 120 s. It used to halt at once and wait
  for a person. Running out of retries, code 21 and unclassified failures still halt, and a delivered
  frame still resets the count. Whether a retry clears a real slowdown without a reset isn't proven
  yet (`docs/design/RETRY_RECOVERY.md`). The display doesn't update during the waits, up to about 15
  minutes in all.
- **An upload that stalls before block 5 now counts as sudden, whatever its pace.** One or two blocks
  can't show a sustained slowdown: healthy uploads often start slowly, and two halts on 2026-11-02
  rested on a single block of about 990 ms. It waits 120 s, where a slowing failure waits 300 s
  (PR #41).

### Release workflow

- **A manual installer run builds the tag it names,** not the branch it was started from, and fails
  at once on a tag that doesn't exist. It used to build the branch and let `gh release create` make
  the missing tag on the default branch.

## v0.3.0-beta.1 (2026-11-02)

### License

- **The project is now licensed GPL-2.0-only** (previously MIT), matching
  [meletricks](https://github.com/athdesk/meletricks), which the planned work on the
  keyboard's display MCU builds on. v0.1.0 and v0.2.0-beta.1 remain under MIT. `LICENSE`
  and `THIRD_PARTY_NOTICES.md` updated (#27).

### Uploads and recovery

- An interrupted upload no longer leads to a retry every 8 s against a keyboard stuck
  mid-transfer. The uploader exits with a class (codes 10, 11, 20, 21, 30), writes a
  session marker while a transfer is open, and the supervisor halts instead of restarting;
  `logs\uploader_halted.json` records why and what to do. `START_STACK.ps1` clears a halt;
  `STATUS_STACK.ps1` shows it (#4, PR #13).
- **Automatic retry after a sudden failure:** a code 20 whose transfer ran at a normal pace
  and then got no PROGRESS (`SIGNATURE sudden`) is retried after 120 s, up to 3 times per
  incident, without a power-off. Slowing or unclassified failures, code 21 and a killed or
  crashed uploader still halt at once (PR #28).
- An unreachable keyboard (codes 10 and 11) is retried after 8, 16, 32 and 60 s, then every
  5 minutes, and never halts (PR #16).
- Device selection by the display's GATT service instead of by name, rejecting
  `Zoom75 Tiga BT1`, with the last working address cached (#14, PR #16).
- The BLE scan stops once the keyboard is selected and connected (PR #26).
- **Clean stop:** `STOP_STACK.ps1` asks the uploader to stop and waits up to 30 s; an upload
  in progress is finished before it disconnects. Only then does it force-kill. The
  supervisor doesn't restart an uploader that stopped on request (PR #20).
- The block timeout is back to 2500 ms (it was 10000 ms for a day on `main`; it never
  rescued an upload) (PR #18).
- **No more red/green template upload at startup.** A stream with no `.frame` sidecar at
  all, which only the seeded template is, is held (`UPLOAD HELD`, logged once) until the
  renderer writes its first frame, then that frame is uploaded. On the first packaged start
  the template went out for 64 s while the renderer took 36 s to its first frame (Phase 8,
  2026-10-25). A sidecar that exists but doesn't match is handled as before.
  `--allow-no-sidecar` uploads the template anyway, for a manual test. Setup deletes a
  `.frame` left by an earlier install, so this also holds after an upgrade or reinstall.

### Renderer and display

- Japanese, Chinese, Korean and symbol characters in titles, artists and albums now
  display instead of empty boxes. Each character is drawn with the first Windows font
  that has it. Japanese and Chinese titles wrap between characters. Plain Latin titles
  render exactly as before (#10, PR #17).
- A title, artist or album written entirely in Morse code gets its decoded text as a
  smaller second line. Turn it off with `--no-morse-subtitle`.
- The renderer logs which fallback fonts it found, and any character no font has.
- Unbroken long titles wrap inside the text area; a long album no longer overlaps a
  two-line artist; new artwork with the same file size is noticed; repeated media-query
  failures fall back to standby after a minute (#10).
- Media already playing at startup releases standby within about 15 s, even if the
  player never reports its position moving (#5).
- Non-Latin titles no longer crash the renderer.

### Display Control

- Reissuing the same command works (#6).
- Every command is checked by read-back and the renderer's acknowledgement; a write that
  never arrived is reported instead of shown as sent (#15, PR #16).
- **Standby + Shut Down** waits for the keyboard to confirm the standby frame before
  shutting down, asks if it doesn't come in time, and cancels if the command never reached
  the renderer (#7, PR #12).

### Diagnostics

- Logs keep their history across restarts and rotate at 5 MB; every frame has an ID shared
  by `renderer.log` and `ble.log`; `STATUS_STACK.ps1` shows the last delivered frame (#9).
- `ble.log` records how long every block took: a `SLOW` line for any block over 1 s, a
  warning when the first upload after connecting is slow by block 5, and a `TIMING`
  summary (median, p90, max, slowest block, CONTROL1/CONTROL2 ACK times) after every
  upload. The same figures go into `<stream>.delivered` (PR #19, #22).
- `ble.log` logs every notification that isn't PROGRESS or COMPLETE, with what the
  uploader was waiting for (PR #25). An identical repeat is counted and summarised in one
  line instead of logged again (PR #30).

### Installer

- **Installing over a running version works.** Setup stops the installed version, with
  that version's own `STOP_STACK.ps1`, before it copies any file, and waits until its
  executables have exited. Installing over a running v0.2.0-beta.1 used to fail with
  "DeleteFile failed; code 5. Access is denied" on `tiga_stream_watch_flow.exe`, because
  the stop ran only after the copy (found in Phase 8, 2026-10-25).
- The Start menu's *Start Display*, *Stop Display* and *Status* windows stay open, so
  their output can be read; they used to close at once. Close them by hand.

### Other fixes

- Development startup works when the checkout path contains spaces (#8).

### Documentation

- Quick start: the keyboard is used wired over USB-C; the display is reached over
  Bluetooth LE without pairing (PR #27).
- README shortened; details moved to `docs/ARCHITECTURE.md` and
  `docs/BUILD_AND_RECOVERY.md`; notes, checklist, CONTRIBUTING and SECURITY moved to
  `docs/` and `.github/` (PR #29).
- `docs/PROJECT_HISTORY.md` records the hardware sessions of 2026-10-15 to 2026-10-22,
  including the upload-failure investigation (PR #24) and the live clean-stop and
  retry results (PR #31).

## 2026-09-09 complete snapshot

- Windows GSMTC generic media source
- static full-duration display when available
- startup stale-session gate
- large standby clock/date screen
- 60-second idle-to-standby behavior
- manual display control utility
- safe standby-then-shutdown option
- flow-controlled BLE uploader using 53 block progress ACKs
- startup supervisor fixed to mirror the proven-good relative-path BLE invocation
- portable scheduled-task installer for this archive
- convenience start/stop/status/build scripts
