# bc250-oled

**A status display for the AMD BC-250: a 128×64 OLED showing CPU/GPU temperatures,
load and game stats, plus a desktop app to configure it and design your own screens.**

![All built-in screens](docs/images/screens.png)

[![CI](https://github.com/Baileybear83/bc250-oled/actions/workflows/ci.yml/badge.svg)](https://github.com/Baileybear83/bc250-oled/actions/workflows/ci.yml)
![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)

The display connects to a header that's already on the board. It needs no USB
port, no microcontroller and no extra driver board.

<p align="center">
  <img src="docs/images/photo.jpg" width="600" alt="bc250-oled running on a BC-250 in a 3D-printed bezel">
  <br><em>Running a custom screen made in OLED Control, in a 3D-printed bezel.</em>
</p>

## Features

- **HUD:** big CPU/GPU temperatures, clocks, load bars with peak hold, a spinning
  fan and a mood face that reacts to load.
- **System:** RAM, fan RPM, SSD temperature, GPU power and uptime.
- **Trend:** CPU and GPU temperature history for the last 2 minutes.
- **Game mode:** a *Now Playing* banner with the Steam game's name, a gaming screen
  with RAM pressure and a session timer, and a summary with peak temperatures when
  you quit. Non-Steam games are detected from sustained GPU load.
- **Over-temperature warning:** the whole screen flashes, with your own text.
- **Easy on the panel:** idle dimming, a night-time sleep window and burn-in pixel
  shift.
- **OLED Control app:** a native Qt app for choosing which screens rotate,
  adjusting brightness and thresholds, and designing custom screens by dragging
  elements around a live preview.
- **Smooth on a slow bus:** only the parts of the screen that change are redrawn,
  which works around the BC-250's SMBus-only I2C controller.
  [How it works →](docs/how-it-works.md)

| | |
|---|---|
| ![HUD](docs/images/screen-hud.png) | ![Game](docs/images/screen-game.png) |
| ![Now playing](docs/images/screen-now-playing.png) | ![Session summary](docs/images/screen-session-summary.png) |

## Hardware

| Part | Notes |
|---|---|
| AMD BC-250 board | Any OS with Python 3.9+ and systemd. Developed on Bazzite. |
| 128×64 I2C OLED, SSD1306 or SSD1309 | Tested with a 0.96″ SSD1306 module and a larger 128×64 module. Address `0x3C` (default) or `0x3D`. |
| 2.0 mm-pitch jumper wires | The header is 2.0 mm. Standard 2.54 mm Dupont wires fit loosely and can short neighbouring pins. |

### Wiring

The OLED connects to the BC-250's **TPMS1** header, an 18-pin 2.0 mm LPC header
that also carries the chipset's SMBus (`i2c_piix4`, port 0). Pin 1 is marked by
a triangle on the silkscreen.

| OLED pin | TPMS1 pin | Signal |
|---|---|---|
| GND | 2 | Ground |
| VCC | 9 | 3.3 V (on only while the board is on) |
| SCL | 4 | SMB_CLK_MAIN |
| SDA | 6 | SMB_DATA_MAIN |

> [!WARNING]
> Power off before wiring, and check the pins with a multimeter first.
> **Don't use pin 15 (3VSB)** or the board's `I2C_HEADER1`, which carries PMBus
> to the power regulators.
> The full pinout and checks are in [docs/hardware.md](docs/hardware.md).

> [!TIP]
> If the display isn't found, the most common causes are SDA and SCL swapped
> (swapping them back is safe) or every wire shifted by one pin because pin 1
> was misread.

## Install

```bash
git clone https://github.com/Baileybear83/bc250-oled.git
cd bc250-oled

# 1. Find the bus your display is on (usually 4)
sudo modprobe i2c-dev
sudo python3 tools/find_oled.py

# 2. Install the service and the app
./install.sh                    # or: OLED_BUS=5 OLED_ADDR=0x3D ./install.sh
```

Then open **OLED Control** from your app launcher.

The installer:

- puts the service in `/var/lib/oled-temps` with its own Python virtual environment
- enables `oled-temps.service` and loads `i2c-dev` at boot
- installs the app per-user in `~/.local/share/oled-control`

It works on immutable distros like Bazzite and other Fedora Atomic systems,
because nothing gets layered into the OS image. Running it again updates
everything and backs up the previous service script first.

Options: `--service-only` skips the desktop app (useful on a headless setup), and
`--app-only` reinstalls just the app.

### Uninstall

```bash
./uninstall.sh            # keeps your settings and custom screens
./uninstall.sh --purge    # removes everything
```

## Using it

| | |
|---|---|
| **Screens** tab | Tick, reorder and time the screens in the rotation, or pin one screen. |
| **Display** tab | Brightness, idle dimming, night-time sleep and pixel shift. |
| **Warnings** tab | Warning temperature and text, and the load levels for each face. |
| **Layouts** tab | Design custom screens. *Show on OLED now* sends the one you're editing to the display. |

Changes take effect within a second. All settings are documented in
[docs/configuration.md](docs/configuration.md), and the custom screen format in
[docs/custom-screens.md](docs/custom-screens.md).

## Troubleshooting

| Symptom | Fix |
|---|---|
| Service won't start | `journalctl -u oled-temps -n 50` |
| `No such file or directory: '/dev/i2c-4'` | Run `sudo modprobe i2c-dev`, then `sudo python3 tools/find_oled.py` and re-install with the right `OLED_BUS`. |
| `OSError: [Errno 6]` or `[Errno 121]` | The display isn't answering. Check the wiring and the address (`0x3C` vs `0x3D`). |
| Screen shows garbage after a crash | `sudo systemctl restart oled-temps`. The first frame is always sent in full. |
| GPU load always shows 0 % | Nothing is using the GPU, or the kernel doesn't report `drm-engine-gfx` in fdinfo. Check with `grep -l drm-engine-gfx /proc/*/fdinfo/* 2>/dev/null`. |
| App says the service isn't running | The preview shows demo numbers until `/run/oled-temps/stats.json` is being updated. Check the service. |
| App can't save settings | Re-run `./install.sh` so `/var/lib/oled-temps/config` is owned by your user. |
| Fan RPM shows `--` | The fan reading needs the `nct6686` hwmon driver. |

## Development

You don't need the hardware to work on the screens:

```bash
pip install pillow
python3 tools/render_previews.py      # writes every screen to docs/images/
ruff check .
```

```
service/   oled_temps.py   - the display service: sensors, screens, bus driver
           oled_layout.py  - shared drawing code, settings and the custom-screen renderer
app/       oled_control.py - the Qt settings app and screen designer
systemd/   unit template filled in by install.sh
tools/     find_oled.py, render_previews.py
examples/  custom screen layouts
```

Pull requests are welcome, especially for other boards and displays.

## License

[MIT](LICENSE). This project isn't affiliated with AMD.
