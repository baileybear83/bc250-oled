# How it works

## The display bus

On the BC-250, the OLED isn't driven over USB or a GPIO header. It's wired to
the **TPMS1** header, which goes to the chipset's **PIIX4 SMBus** controller
(`i2c_piix4`, port 0, usually `/dev/i2c-4`).

The PIIX4 is an SMBus controller, not a full I2C controller, so it **can't do
I2C block writes**. That breaks the luma.oled library out of the box, because it
pushes each frame as large block transfers. `oled_temps.py` replaces luma's I2C
interface with `SMBusI2C`, which:

1. sends commands one byte at a time (`write_byte_data`)
2. sends pixel data two bytes at a time (`write_word_data`)
3. **only sends the parts of the screen that changed.** It compares each frame
   with the previous one, finds the changed column spans on each 8-pixel page,
   merges spans that are close together, and sets the controller's column/page
   window around each one before writing.

Step 3 is what makes smooth animation possible on a bus this slow. A full frame
is 1 KB, sent two bytes per transaction. A typical frame where only the
numbers, bars and fan change is a small fraction of that.

## Readings

All the sensor reading happens in a background thread once a second, so slow
`/proc` scans never hold up the animation.

| Reading | Source |
|---|---|
| CPU temp | `hwmon` `k10temp` → `temp1_input` |
| GPU temp, power, clock | `hwmon` `amdgpu` → `temp1_input`, `power1_average` (or `power1_input`), `freq1_input` (falls back to `pp_dpm_sclk`) |
| GPU load | DRM fdinfo, see below |
| CPU load | `/proc/stat` |
| Fan | `hwmon` `nct6686` → highest `fan*_input` |
| SSD temp | `hwmon` `nvme` |
| RAM | `/proc/meminfo` (`MemTotal − MemAvailable`) |

**GPU load:** the usual `gpu_busy_percent` file isn't available for the BC-250's
GPU. Instead, the service reads `drm-engine-gfx` from
`/proc/<pid>/fdinfo/*` for every process that has the GPU open. That number is
the total nanoseconds of GPU time each client has used. Each `drm-client-id` is
counted once, even when a process has the GPU open on several file descriptors.
The change over one second divided by one second gives the load. This measures
GPU time used by programs, so it may not exactly match other monitoring tools. The list of GPU clients is
refreshed every 10 seconds. This is also why the service runs as root: it needs
to read other users' `/proc` entries.

## Game detection

- **Steam games:** the service looks for a process whose command line contains
  `SteamLaunch AppId=<n>`, then gets the game's name from the matching
  `appmanifest_<n>.acf` in any Steam library, including Flatpak Steam installs.
  The session ends once the game has been gone for 8 seconds.
- **Everything else:** if GPU load stays above `game_detect_gpu` for 15 seconds,
  the service treats it as a game, shown as "GAME". It treats the game as over
  when GPU load stays under 15 % for 20 seconds.

While a game is running, peak temperatures and average GPU load are tracked for
the session summary.

## Talking to the app

The service writes its readings to `/run/oled-temps/stats.json` every second, and
the app reads that file for its live preview. The app writes settings and layouts
to `/var/lib/oled-temps/config/`. That folder is owned by your user, so the app
doesn't need root. The service checks the files' modification times every
second and reloads them when they change.
