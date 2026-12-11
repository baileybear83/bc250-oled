# Configuration

The easiest way to change settings is the **OLED Control** app. Everything it
changes is saved to `/var/lib/oled-temps/config/config.json`. The service checks
that file every second and applies changes straight away, with no restart.

You can also edit the file by hand. A setting you leave out keeps its default,
and a value of the wrong type is ignored.

## Settings

| Key | Default | What it does |
|---|---|---|
| `pages` | HUD 12 s, System 4 s, Trend 4 s | Screens in the rotation: `[{"id", "enabled", "seconds"}]`. Custom screens use the id `custom:<file-name>`. |
| `auto_cycle` | `true` | Rotate through the enabled screens. |
| `pin` | `""` | Show only this screen id. `""` means rotate. |
| `show_splash` | `true` | Show the boot splash when the service starts. |
| `game_page` | `true` | Switch to the game screens while a game is running. |
| `screen_on` | `true` | Master on/off. |
| `brightness` | `207` | 0–255. |
| `auto_dim_after` | `300` | Seconds of idle (CPU and GPU under 8 %) before dimming. `0` = never. |
| `dim_brightness` | `25` | Brightness while dimmed, 0–255. |
| `sleep_enabled` | `false` | Turn the screen off between `sleep_start` and `sleep_end`. |
| `sleep_start` / `sleep_end` | `"23:30"` / `"08:00"` | 24-hour local time. Can cross midnight. |
| `wake_for_games` | `true` | Keep the screen on during the sleep window while a game is running. |
| `pixel_shift_seconds` | `60` | Shift the image by one pixel this often to reduce burn-in. `0` = off. |
| `fps` | `12` | Frame rate, 1–30. |
| `warn_enabled` | `true` | Full-screen warning when a temperature passes `warn_temp`. |
| `warn_temp` | `95` | °C, applies to both CPU and GPU. |
| `pre_warn` | `85` | °C at which the CPU/GPU tag starts blinking. |
| `warn_line1` / `warn_line2` | `"DANGER TO"` / `"MANIFOLD"` | Warning text, up to 14 characters per line. |
| `face_levels` | `[30, 60, 85]` | Load % where the face changes: neutral → happy → straining → panic. |
| `game_detect_gpu` | `40` | GPU load % that counts as a non-Steam game when it lasts 15 seconds or more. |

## Environment variables

These are set in the systemd unit by `install.sh`. To change them, re-run it, for
example `OLED_BUS=5 ./install.sh --service-only`.

| Variable | Default | Used by |
|---|---|---|
| `OLED_BUS` | `4` | Service: the I2C bus number (`/dev/i2c-N`). |
| `OLED_ADDR` | `0x3C` | Service: the display's I2C address. |
| `OLED_HOME` | `/var/lib/oled-temps` | Installer and app: where the service and its config live. |
| `OLED_FONT` | auto | Service and app: path to a `.ttf` file to use instead of the bundled search for a bold monospace font. |
