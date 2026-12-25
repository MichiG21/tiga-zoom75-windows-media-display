# Live progress bar (experimental)

A small program that runs in unused RAM of the keyboard's display chip and draws the progress bar.
The PC (`tiga_bar.py`) sends it the song's picture and the playback position. Nothing is written to
the keyboard's flash: without power the program is gone, and it takes itself out when the display
falls asleep or the PC is silent for 30 seconds.

**It writes to the display chip's memory.** It checks for the one firmware it was made for and does
nothing on any other. If the display ever hangs, disconnect the keyboard's battery for 30 seconds.

## Turn it on

From source only; the installer doesn't have it yet. In the project folder:

```powershell
py -m pip install -r requirements-bar.txt
```

```powershell
New-Item progress_bar_on.txt
```

Then run `STOP_STACK.ps1` and `START_STACK.ps1`. To turn it off, delete `progress_bar_on.txt` and
restart the same way.

- `STATUS_STACK.ps1` shows how many runs went well. Every run has a line in `logs/progress_bar_runs.log`.
- After a problem the bar stays off until the next start, and songs are shown the normal way. Details
  are in `logs/ble.log` and `logs/progress_bar_trace.log`.
- The bar is only visible on the keyboard's picture page.

## Source and build

GPL-2.0, like the rest of this repository. It is built with the SDK of
[meletricks](https://github.com/athdesk/meletricks) by athdesk (commit `033bef2`), whose way into the
display chip it also uses. To rebuild `payload.bin`, copy this folder into a meletricks checkout and run
there, with the Arm GNU toolchain (`arm-none-eabi-gcc` 14.3.1):

```sh
arm-none-eabi-gcc -mcpu=cortex-m3 -mthumb -Os -ffreestanding -fno-builtin -fno-unwind-tables \
  -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections \
  -Isdk/include -Isdk/boards/zoom75tiga -Ibar_payload \
  -c bar_payload/nowplaying.c bar_payload/port_tiga.c sdk/src/timer.c
arm-none-eabi-ld -T bar_payload/nowplaying.ld --gc-sections nowplaying.o port_tiga.o timer.o -o nowplaying.elf
arm-none-eabi-objcopy -O binary -j .text nowplaying.elf bar_payload/payload.bin
```

`tests/test_bar_player.py` compiles the same C code for the PC and runs it against a simulated
keyboard. Any other `payload.bin` than the reviewed one is refused.
