# Custom screens

Custom screens are the easiest to make in the **Layouts** tab of OLED Control.
The tab has a pixel-accurate preview that uses live readings. You can drag
elements to move them, and the arrow keys nudge the selected one by a pixel
(Shift moves 5 pixels).

Each screen is stored as a JSON file in `/var/lib/oled-temps/config/layouts/`.
To share a screen, send someone that file. To install one, copy it into that
folder. The [`examples/layouts`](../examples/layouts) folder has two to start from.

## File format

```json
{
  "name": "Minimal temps",
  "elements": [
    {"type": "pill",  "text": "CPU", "x": 2, "y": 0, "filled": true},
    {"type": "value", "field": "cpu_t", "x": 2, "y": 44, "size": 30, "suffix": "°"}
  ]
}
```

The screen is 128 × 64 pixels, with `(0, 0)` at the top left. Elements are drawn
in order, so later ones are drawn on top. For text, `y` is the **baseline**.

## Elements

| `type` | Properties |
|---|---|
| `text` | `text`, `x`, `y`, `size`, `align` (`left`/`center`/`right`) |
| `value` | `field`, `x`, `y`, `size`, `align`, `prefix`, `suffix`, `decimals` |
| `bar` | `field`, `x`, `y`, `w`, `h`, `max` (value that fills the bar), `style` (`segments`/`solid`) |
| `pill` | `text`, `x`, `y`, `filled`: a small rounded tag like the CPU/GPU labels |
| `face` | `x`, `y` (centre): the mood face, driven by the busier of CPU and GPU load |
| `fan` | `x`, `y` (centre), `r`: a spinning fan that turns faster under load |
| `graph` | `field` (`cpu_t` or `gpu_t`), `x`, `y`, `w`, `h`: the 2-minute temperature history |
| `line` | `x`, `y`, `x2`, `y2`, `dotted` |
| `rect` | `x`, `y`, `w`, `h`, `filled` |

## Fields

| Field | Shows |
|---|---|
| `cpu_t`, `gpu_t`, `ssd_t` | Temperatures in °C |
| `cpu_load`, `gpu_load` | Load % |
| `cpu_ghz`, `gpu_ghz` | Current clocks |
| `ram_used`, `ram_total`, `ram_pct` | Memory in GB, or % used |
| `fan` | Fan RPM |
| `gpu_w` | GPU power in watts |
| `uptime`, `clock`, `clock12`, `date` | Text values |
| `game_name`, `game_time` | The running game and how long it has been running (`--` when no game is running) |

If an element has a bad value, only that element is skipped, so a mistake in a
file never blanks the whole screen.
