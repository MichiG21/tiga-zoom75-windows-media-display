# Release checklist — v0.4.0-beta.1

**This one is for you, by hand.** Not a Claude Code task file. Every step needs either
your eyes on the keyboard screen or a decision only you can make.

Named `RELEASE_CHECKLIST.md` rather than `TASKS_*` so Claude Code doesn't mistake it for
a job to run.

Work top to bottom. **If a step marked STOP fails, don't continue** — go to Rollback.

---

## What's left for v0.4.0-beta.1

**STOP: no tag before 50 uploads with the bar without a problem** (Michi's decision, 2026-12-24; changed from 50 runs to 50 uploads on 2026-12-26).

- [x] The pull request with the progress bar is merged (#64, `3dac95b`, 2026-12-25).
- [x] The live copy has it: pulled, `tiga_windows_media_snapshot.exe` rebuilt and `progress_bar_on.txt` created on 2026-12-25. Started through the normal stack on
      2026-12-26: clock uploaded, firmware recognised, first song shown with the bar (from the log).
- [x] **50 uploads with the bar: reached on 2026-12-26, all in one run, no `BAR PROBLEM`.** Counted as `BAR PICTURE` lines in the live copy's `logs/ble.log`, with the code that gets released. They may all be
      in one run. A `BAR PROBLEM`, or a change to the bar's code, starts the count again. Good to see, not required: a wait of hours
      before a song, and the 10-minute sleep on battery.
- [x] Several days of upload logs (next section): done, 2026-12-26.
- [ ] **The setup file test** (next section, "The installed refactors"). By hand, with the setup file of the release pull request.
- [x] `CHANGELOG.md` has the date (2026-12-26; change it if the tag is made on another day) and the release text has the result of the 50 uploads.
- [ ] Release text: replace the comment with the result of the setup file test.
- [ ] Then Phase 8 with the pull request's setup file, and Phase 7.

---

## Before the next tag: live logs with PR #41, and the installed refactors

**Two requirements: the logs are done (2026-12-26), the setup file test is not. STOP: no tag until both have passed.**

### Several days of live logs, from the rebuild with PR #41

On 2026-11-02 the old-vs-new comparison couldn't be made: too few uploads, and most of them on a weak
signal because the Bluetooth adapter was behind the PC case (PROJECT_HISTORY §7.1, eleventh to
thirteenth parts). So the count starts again here.

- [x] Pull PR #41 into `tiga-fresh-test` and rebuild the uploader, with the adapter in the open near
      the keyboard. Note the time: **the count starts at that rebuild.**
- [x] Let it run for several days of normal use. A docs-only pull doesn't matter; if the uploader,
      renderer or scripts change, or the adapter moves, the count starts again.
- [x] **Count failures, not halts.** PR #41 turned some halts into retries, so halts aren't comparable
      with earlier days. From `tiga-fresh-test\logs`: `UPLOAD FAILED` against all `UPLOAD START`,
      split into first upload of a run and later uploads. Add sudden and slowing, retry outcomes, and
      failures that come in a row. Count `tools/upload_soak.ps1` uploads separately.
- [x] Compare them with the earlier rates, and record the result in §7.1:

      | Period | Signal (dBm) | First upload of a run | Later uploads |
      |---|---|---|---|
      | up to 2026-10-18 (`docs/investigations/`) | -55 to -71, mostly | 9 of 24 | 3 of 91 |
      | 2026-10-22 21:23 to 2026-11-02 15:52 (§7.1, tenth part) | -56 to -96 | 6 of 19 | 7 of 78 |
      | 2026-11-02, up to the adapter move at about 18:20 | -72 to -96 | 3 of 12 | 8 of 32 |
      | 2026-11-02, 18:21 to 20:36, adapter moved, before PR #41 | -56, -57 | 2 of 5 | 2 of 78, of which 32 were soak |
      | 2026-11-14 22:13 to 2026-12-26, one picture per upload | -44 to -84 | 9 of 65 | 5 of 768, of which 97 were soak |
      | - of those, the uploader being released (from 2026-12-24 13:39) | -51 to -84 | 1 of 11 | 0 of 91 |

      The second row overlaps the third. If the rate is clearly worse than the last row, or clusters
      like 20:26–20:31 keep coming, don't tag: find out why first.

### The installed refactors

**Not run yet.** The refactors #36–#38 (`b1fc213`) have run only from the
development install (`tiga-fresh-test`, 2026-11-02, PROJECT_HISTORY §7.1, eleventh part). The
installed version never has: the frozen renderer with its new modules, and the packaged
supervisor and Start/Stop/Status scripts. Every step below must pass.

- [ ] **Get a new setup file**, built from a commit that includes PR #41: the
      `TIGA-Windows-Media-Display-Setup-vpr-<N>` artifact of a PR opened after it merged. `main` gets
      no artifact of its own, because the workflow runs on PRs and tags. Don't use "Run
      workflow" for this: it builds the tag you type, not the branch, and uploads to that
      tag's release. A tag that isn't pushed yet fails at checkout. The v0.3.0-beta.1 setup file
      is older than these refactors and doesn't count.
- [ ] Stop the development stack with its own `STOP_STACK.ps1` first (see Phase 8), then install
      v0.3.0-beta.1 from the release page and let it upload a frame, so a `.frame` is left behind.
- [ ] Run the new setup file over it. Expect no "file in use" or "DeleteFile failed" message.
      In `logs\ble.log`, the first `UPLOAD START` is not `unknown(sidecar-is-…)`: that is the first
      real test of `[InstallDelete]`, which the retest didn't reach.
- [ ] *Status*: the window stays open and shows `OK` and a "Last delivered" frame.
- [ ] A real track, and a Japanese title: Now Playing appears, with glyphs, not boxes.
- [ ] *Display Control*: Lock Standby, then Resume Automatic; both confirmed and shown on the LCD.
- [ ] *Stop Display*: the window stays open, and `startup_supervisor.log` says `exited on request`.
- [ ] *Start Display*: the window stays open, and `startup_supervisor.log` says `TIGA packaged
      startup supervisor launched`, then an upload completes.
- [ ] Uninstall, then re-register the development task, as in Phase 8.

---

## Phase 0 — Protect the working setup

- [ ] Zip `C:\Users\Regal\source\tiga_ble_re_tools` to somewhere **outside** `source\`,
      e.g. `C:\Users\Regal\Documents\tiga_ble_re_tools_backup_2026-10-15.zip`

That folder is still the only installation known to work on real hardware, and it has
compiled binaries matching the old code. Everything below can replace its scheduled task.

- [ ] Note which keyboard screen you're on now, so you can tell if something changes

- [ ] Allow PowerShell scripts to run, once, for your user:

```
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

Windows blocks `.ps1` files by default — without this every `START_STACK` /
`STOP_STACK` / `STATUS_STACK` call fails with `UnauthorizedAccess`. No admin needed.
The one-off alternative is `powershell -ExecutionPolicy Bypass -File .\SCRIPT.ps1`
in front of every script below.

---

## Phase 1 — Fresh clone and build

- [ ] Open **Developer PowerShell for VS 2022** (not plain PowerShell — the C++ and Rust
      builds need it)

```
cd C:\Users\Regal\source
git clone https://github.com/MichiG21/tiga-zoom75-windows-media-display tiga-fresh-test
cd tiga-fresh-test
```

- [ ] Confirm you're on `main` and it includes tonight's work:

```
git log --oneline -8
```

You should see the bug A commits (`Classify uploader failures…`, `Stop restarting the
uploader…`) and the merge.

- [ ] Run the offline tests before installing anything:

Run these **one at a time**. Note the `cd` lines — several of these only work from the
right folder, and the error you get otherwise ("the argument … does not exist") looks
like a failure but isn't one.

```
cd C:\Users\Regal\source\tiga-fresh-test
py -m unittest discover -s tests
```

```
cd C:\Users\Regal\source\tiga-fresh-test\windows_ble_probe
cargo test --release --locked --bin tiga_stream_watch_flow
```

```
cd C:\Users\Regal\source\tiga-fresh-test
powershell -ExecutionPolicy Bypass -File .\tests\test_supervisor_logging.ps1
```

```
cd C:\Users\Regal\source\tiga-fresh-test
powershell -ExecutionPolicy Bypass -File .\tests\test_supervisor_retry.ps1
```

Expect roughly (`main`, 2026-10-16): 68 Python cases, 40 Rust tests, and the two
PowerShell suites all green.

**STOP if any genuinely fail.** A fresh clone failing tests that passed locally means
something didn't get committed. A "file does not exist" error is a wrong-folder problem,
not a test failure — fix the `cd` and rerun.

- [ ] **Build the uploader first.** `cargo test` does not produce
      `target\release\tiga_stream_watch_flow.exe` — it builds a separate test binary
      under `deps\`. In a fresh clone that `.exe` does not exist yet, and you will get
      "is not recognized as the name of a cmdlet" if you skip this.

```
cd C:\Users\Regal\source\tiga-fresh-test\windows_ble_probe
cargo build --release
```

First run takes a minute or two.

- [ ] **Seed the stream file.** A fresh clone has no
      `extracted\session_01_bulk_stream.bin` — it is gitignored now and seeded from the
      committed template. The supervisors do this automatically at startup; a manual dry
      run does not, and you will get `EXIT code=30 … cannot find the file specified`.

```
cd C:\Users\Regal\source\tiga-fresh-test
Copy-Item .\extracted\session_01_bulk_stream.redgreen-backup.bin .\extracted\session_01_bulk_stream.bin
```

- [ ] Dry run the **new** uploader (this is the one that was never run):

```
cd C:\Users\Regal\source\tiga-fresh-test\windows_ble_probe
.\target\release\tiga_stream_watch_flow.exe --stream ..\extracted\session_01_bulk_stream.bin
```

Expect a timestamp and `run_id=` on the first line — that's how you know it's the new
build. Then `Validated: 220649 bytes, 1239 writes, 53 x 4096-byte progress blocks`.
Compare against `docs/design/RETRY_RECOVERY.md` step 0.3.

**STOP if the first line has no run_id** — you're running an old binary again.

- [ ] Stop the current stack before installing over it:

```
cd C:\Users\Regal\source\tiga_ble_re_tools
.\STOP_STACK.ps1
```

- [ ] Install from the fresh clone:

```
cd C:\Users\Regal\source\tiga-fresh-test
.\BUILD_AND_INSTALL.ps1
```

This re-points the scheduled task at the new folder.

---

## Phase 2 — Does it work at all

- [ ] Start playing something
- [ ] `.\START_STACK.ps1`
- [ ] Within about 10 seconds, Now Playing should appear on the keyboard

**STOP if nothing appears after a minute.** Check `.\STATUS_STACK.ps1` and the logs —
which now actually keep their history.

- [ ] `.\STATUS_STACK.ps1` — should show a rendered frame and a delivered frame, verdict OK
- [ ] Change track → display updates in roughly 8 seconds

---

## Phase 3 — The fixes you can check quickly

**Bug B — already-playing media** (the one most likely to have hit Taylor)

- [ ] Music playing → `.\STOP_STACK.ps1` → wait → `.\START_STACK.ps1`
- [ ] Now Playing should appear within ~15 seconds, not stay on standby

**Bug G — the crash nobody knew about**

- [ ] Play something with a Japanese or Cyrillic title
- [ ] It should render (characters may be boxes — that's a font issue, not a crash)
- [ ] `.\STATUS_STACK.ps1` still OK, renderer still running

This is the `UnicodeEncodeError` that killed the renderer in a restart loop. If the
display freezes here, that fix didn't take.

- [ ] Play something with a very long unbroken title → text should wrap, not run off

**Bug C — repeated commands**

- [ ] Open the display control, press Standby, wait for it, press Standby again
- [ ] Second press should be acted on, not silently ignored

**Bug F — logging**

- [ ] Open `logs\` and confirm files have `===== <time> … run=<id> start =====` markers
      and history from more than one run

---

## Phase 4 — Bug A, the real test

**Skipped for v0.3.0-beta.1 by Michi's decision; it isn't required for this beta.** The
killed-uploader halt below has never been run on hardware and is covered by offline tests
only; the release text says so.

Full steps with expected log lines are in **`docs/design/RETRY_RECOVERY.md`**. The one
that matters:

- [ ] Change track to start an upload
- [ ] About 3 seconds after `UPLOAD START` appears in the log:
      `Stop-Process -Name tiga_stream_watch_flow -Force`
- [ ] Expect within ~2 s: **HALTED**, no restart, renderer still running
- [ ] `.\STATUS_STACK.ps1` shows the halt, with frame and block number
- [ ] `logs\uploader_halted.json` exists with those fields
- [ ] Note what the LCD shows — **don't touch the keyboard yet**
- [ ] Reset the keyboard. **The TIGA has no power switch, and unplugging USB doesn't
      reset it** — it has a battery. Open the case, disconnect the battery from the PCB,
      and wait at least 30 seconds, pressing a few keys while it's disconnected.
      Reconnect. A 10–15 second disconnect was not enough in testing.
- [ ] `.\START_STACK.ps1` → clears the halt → display recovers

**This is the whole point of bug A.** Before tonight it would have retried every 8
seconds against a keyboard mid-transfer.

- [ ] **Unreachable keyboard. A separate test, not halt recovery.** The TIGA has no power
      switch, so "off" means disconnecting the battery from the PCB. Do it only while no
      upload is running: `.\STATUS_STACK.ps1` says OK, and the last line of
      `logs\ble.log` is `UPLOAD COMPLETE`. A disconnect mid-upload halts. Disconnect,
      change track, and keep it disconnected for **1–2 minutes** → expect code-10
      retries at 8/16/32/60 s, then every 5 minutes, and never a halt (since `dc30996`).
      Reconnect → expect an upload within 5 minutes, with no `START_STACK.ps1`. The
      at-least-30-s rule above is for halt recovery only (§7.1).

---

## Phase 5 — Retry policy (decided)

Decided on 2026-10-15 and on `main` since #16 (`dc30996`): an unreachable keyboard
(codes 10 and 11) is retried after 8, 16, 32 and 60 s, then every 5 minutes, and never
halts. Halting is reserved for an interrupted transfer (20, 21, or a session marker) and
for configuration errors (30). Nothing to do here; the Phase 4 "unreachable keyboard" step checks it.

---

## Phase 6 — Optional: the 4-second upload

Only if Phases 2–4 were clean. See `docs/DLX_FORMAT.md`.

- [ ] Generate a single-frame stream (renderer needs `--dlx-frames 1`)
- [ ] Dry run the uploader on it first — expect ~621 writes, 26 progress blocks
- [ ] Live run with `--allow-single-frame`
- [ ] Watch the screen: correct image, no corruption, no tearing

This is the first real test of whether the 452-byte header model is right. If the image
comes out wrong or the LCD misbehaves, that answers the `index` vs `fixed` question from
the notes — write down exactly what you saw.

---

## Phase 7 — Cut the release

Only once the phases above are clean, and "Before the next tag" at the top has passed.

- [ ] `CHANGELOG.md` has a `v0.4.0-beta.1` section with the day of the tag as its date.
- [x] `docs/RELEASE_TEXT_<tag>.md` is committed before tagging (a draft is there; see the top): the workflow reads it from the
      tagged commit. Without it, a new release gets generated notes.
- [ ] Tag and push:

```
git tag v0.4.0-beta.1
git push origin v0.4.0-beta.1
```

- [ ] Wait for the installer workflow: it runs the offline tests, builds, and creates the release
- [ ] Check the release text. If a release with that tag already existed, its text was left
      alone, so edit it by hand if needed
- [ ] Mark the release as **latest** (not pre-release) if you want people to get it by default
- [ ] Issues: nothing to close; #4–#10, #14 and #15 were all closed by 2026-10-18

---

## Phase 8 — The real end-to-end test

This is what a user actually experiences. Worth doing even though you just tested from
source — the installer path is different code. Do it before Phase 7 with the release PR's
CI artifact (`TIGA-Windows-Media-Display-Setup-vpr-<N>`), and once more afterwards with
the file from the release page.

**What the installer does** (`installer/TIGA-Windows-Media-Display.iss`), which shapes
the test:

- Installs per user to `%LOCALAPPDATA%\Programs\TIGA Windows Media Display` (no admin).
  The AppId is unchanged since v0.2.0-beta.1, so it upgrades an installed v0.2.0-beta.1
  in place.
- **Stops an installed version before copying anything** (since `e0add1b`, 2026-10-25):
  `PrepareToInstall` runs the installed `STOP_STACK.ps1` (v0.2's force-kills; later ones
  stop cleanly) and waits until no uploader, renderer or media helper runs from the install
  folder. After the copy it still runs its own `STOP_STACK.ps1` (`CloseApplications=no`).
  Before the fix, installing over a running v0.2 failed on a locked
  `tiga_stream_watch_flow.exe` (Phase 8 result below).
- Then runs `install_tiga_startup.ps1` and **starts the task. The task name is the same as
  the development install's** ("TIGA Windows Media Display"), so installing takes the
  task over from `tiga-fresh-test`.
- **The packaged STOP_STACK stops any process with these names**, the dev stack's too.
  Its stop request goes to the installed folder, which a dev uploader doesn't watch, so a
  running dev uploader is force-killed after 30 s, possibly mid-upload. **Stop the dev
  stack with its own `STOP_STACK.ps1` first.**
- Logs are in `<install folder>\logs`. Start menu: *Display Control*, *Start Display*,
  *Stop Display*, *Status*.
- **Uninstall stops the stack and unregisters the task.** Afterwards nothing starts at
  sign-in until the dev install re-registers it. The uninstaller leaves runtime files in
  `app\` (the stream's sidecars, `session_01_bulk_stream.windows_nowplaying.bin`, the
  thumbnail and preview) and all of `logs\`. Setup deletes a leftover `.frame` sidecar
  before copying (`[InstallDelete]`), so after a reinstall or upgrade the uploader holds
  the template until the renderer's first frame, as on a first install.

Checks (results of the 2026-10-25 run with build `vpr-32` at `4d06fdf`, and of the
2026-11-02 run with `vpr-32` at `b0c207b`, installer CI run 40182232342):

- [x] Install v0.2.0-beta.1, then this release **over** it while v0.2 is running; note any
      "file in use" message.
      **2026-10-25: failed** with "DeleteFile failed; code 5. Access is denied" on
      `app\_internal\tiga_stream_watch_flow.exe`; worked after v0.2's *Stop Display*.
      Fixed in `e0add1b`. **2026-11-02: OK** (setup log #005): `STOP_STACK.ps1 exit code:
      0`, `waited 0 ms`, all before `Starting the installation process`; no DeleteFile
      error. Earlier that day the old build (setup log #003) failed the same way, on
      `app\tiga_windows_nowplaying.exe`.
- [x] An upload completes (`ble.log`: `UPLOAD COMPLETE`); *Status* shows `OK` and a "Last
      delivered" frame. **2026-10-25: OK** (8.6–10.7 s). The first upload was the
      red/green template (`frame=unknown(no-sidecar)`, 64 s) while the renderer took 36 s
      to its first frame; fixed in `319b426`. **2026-11-02: OK**: `UPLOAD HELD` on the
      template (crc32 `57e8e0cf`), `RENDERER sidecar appeared after 3.2s`, no red/green
      flash; first upload 9.08 s, *Status* `OK`.
- [x] A Japanese title displays as glyphs, not boxes (`renderer.log`: `FONT fallbacks: …`).
      **2026-10-25: OK** (`トーキョーレギー`; no `FONT no font has` line).
- [x] It works without you touching PowerShell (Start menu shortcuts only).
      **2026-10-25: the *Start Display*, *Stop Display* and *Status* windows closed at
      once**, so their output couldn't be read. Fixed in `7d086bc` (`-NoExit`).
      **2026-11-02: OK**: the *Status* window stays open and shows `OK`. The other two
      shortcuts have the same fix.
- [x] The packaged clean stop: **2026-10-25: OK** (*Stop Display* at 09:41:21, uploader
      exited on request after 0.3 s, `Disconnected cleanly`).
- [x] The packaged automatic retry (not a planned check): **2026-10-25, first time on the
      packaged build:** sudden failure at 09:50:44, retry 1 of 3 at 09:52:44 succeeded.
- [x] Uninstall, then re-register the dev install's task (`install_tiga_startup.ps1`
      in the dev folder) and start it. **2026-10-25: done**: the task points at
      `tiga-fresh-test` again, and its stack (started 09:57) completes uploads. Runtime
      files were left behind (see above).

Also seen: v0.2.0-beta.1 crash-loops on Japanese titles (bug G, fixed in this release):
its renderer exited 16 times in four minutes, and v0.2 completed 14 uploads meanwhile.

Step-by-step for this release: `docs/NOTES_FOR_MICHI.md`, "Phase 8 test steps for
v0.3.0-beta.1".

---

## Rollback

If anything goes badly wrong, point the scheduled task back at your known-good copy:

```
cd C:\Users\Regal\source\tiga_ble_re_tools
powershell -File .\install_tiga_startup.ps1
.\START_STACK.ps1
```

If that folder is itself damaged, restore the zip from Phase 0.

If the keyboard is stuck: the TIGA has no power switch, and unplugging USB doesn't
reset it — it has a battery. Open the case, disconnect the battery from the PCB, and
wait at least 30 seconds (30–60 s in older notes), pressing a few keys while it's
disconnected. Reconnect, then run `START_STACK.ps1`. A 10–15 second disconnect was not
enough in testing. See `docs/PROJECT_HISTORY.md` §7.1.

---

## Afterwards

- [ ] Delete `tiga-fresh-test` once you're happy, or keep it as the new working copy
- [ ] If you keep it: decide what happens to `tiga_ble_re_tools`. Having two copies is
      what caused the drift confusion in the first place.
- [ ] Add anything you learned to `docs/PROJECT_HISTORY.md` — especially Phase 6 results
