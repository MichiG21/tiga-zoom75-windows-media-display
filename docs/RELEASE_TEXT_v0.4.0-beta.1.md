### TIGA Windows Media Display v0.4.0-beta.1

Shows what Windows is playing on the LCD of a Meletrix / Wuque Studio **Zoom75 TIGA**:
title, artist, album and artwork, now about **5 s** after each change instead of 8–10 s.
Install with the setup file below; no Python, Rust or Visual Studio needed. **Beta:** it has
been tested on one keyboard and one PC.

#### What's new since v0.3.0-beta.1

**Faster and steadier uploads**

- **A new song is on the keyboard after about 5 s instead of 8–10 s.** Each picture is sent
  once; it used to be sent twice. Thanks to [atjohnson23](https://github.com/atjohnson23), who found that once is enough.
- **Far fewer interrupted uploads right after the start.** The PC asks for a steady
  Bluetooth link as soon as it connects. In a five-week test, none of 23 first uploads
  failed with it, and 5 of 20 without. Since then, 1 of 11 failed. It may use more battery
  while the keyboard is unplugged.
- **The old title no longer appears with the next song's length.** Spotify often reports the
  new length first, and that picture held up the real one.

**Recovery**

- **More interrupted uploads recover by themselves:** also when the upload had been getting
  slower, and when the PC went to sleep or was shut down in the middle of it. If three
  retries don't help, it still stops and *Status* tells you what to do.
- **The clock comes back when Spotify gets stuck at the end of a song.**
- **"Standby + Shut Down" is now called "Standby, then shut down PC",** because that is what it
  does.
- A click in Display Control no longer gets lost when another program was reading the same
  file at that moment.

**New and experimental: a live progress bar (not in the setup file yet)**

- Songs can show a progress bar that moves. A small program in the memory of the keyboard's
  display chip draws it.
- **Off by default, and only if you run the project from source.** It writes to the display
  chip's memory, works on one TIGA firmware only, and has run on one keyboard. Read
  [bar_payload/README.md](https://github.com/MichiG21/tiga-zoom75-windows-media-display/blob/v0.4.0-beta.1/bar_payload/README.md)
  before you turn it on.
- It builds on [meletricks](https://github.com/athdesk/meletricks) by hdesk / athdesk.

#### How it was tested

On one keyboard and one PC:

- **Normal uploads:** 833 since mid-November. 10 were interrupted, and all of them recovered by
  themselves within a few minutes.
- **Progress bar:** 50 uploads in a row without a problem, all in one session.
- **Setup file:** installed over a running v0.3.0-beta.1. The update, Status, a Japanese title, Display Control,
  Stop and Start Display and uninstalling all worked, and so did all 13 uploads with it, at about 5 s each.

#### Known problems

- **Uploads are still occasionally interrupted, cause unknown.** Most recover by themselves
  within a few minutes. If *Status* says `HALTED`, see below.
- A game controller connected over Bluetooth can make uploads much slower while you play.
  Connecting it by cable fixed that on the development PC.
- **The only way to reset a stuck keyboard is to disconnect its battery.** The TIGA has no
  power switch, and unplugging USB doesn't reset it.
- **Bluetooth must be on**, even with the keyboard plugged in over USB-C.
- After a restart the keyboard can be invisible for 20–70 s. The software keeps trying.
- **Close Display Control before updating**, or Setup can't replace its file.
- **Norton CyberCapture may hold the setup file and the programs** for a minute or so the first time. Setup can then
  stop with "Unable to execute file in the temporary directory. Error 5: Access is denied". Click *OK* and
  wait: when Norton has finished, setup may open by itself. If it doesn't, start it again. If several setup windows
  open, use one and cancel the others.
- Uninstalling leaves the logs and a few files in
  `%LOCALAPPDATA%\Programs\TIGA Windows Media Display`.

#### If the display stops updating and Status says HALTED

1. Open the keyboard's case and **disconnect the battery from the PCB for at least 30 s**,
   pressing a few keys while it's disconnected. Reconnect it.
2. Run **Start Display** from the Start menu.

If it happens again right away, please open an issue and attach the files in `logs\`.

#### Installing

Download `TIGA-Windows-Media-Display-Setup-v0.4.0-beta.1.exe` and run it. It installs for
your user only (no admin) and starts at sign-in. The keyboard is plugged in over USB-C as
usual; the display is reached over Bluetooth, with no pairing needed. The installer is not
code-signed, so Windows SmartScreen may warn; choose *More info → Run anyway*.

To update, run the new setup file over the installed version. **From v0.2.0-beta.1:** run it
only while nothing is being sent (the current song has been showing for 15 s).
