#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""
Render every built-in screen to PNG using the real drawing code and demo
readings -- no OLED or BC-250 needed. Used for the README images.

    python3 tools/render_previews.py [output_dir]
"""
import os
import sys

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "service"))

import oled_temps as T  # noqa: E402

SCALE = 4
GAP = 1                      # dark gap between pixels, like a real panel
ON = (225, 235, 255)
OFF = (14, 16, 22)
BEZEL = (6, 6, 8)
PAD = 10


def demo_stats():
    s = T.new_stats()
    s.update(cpu_t=63.0, gpu_t=72.0, cpu_load=38.0, gpu_load=81.0,
             cpu_ghz=3.5, gpu_ghz=1.9, ram_used=9.3, ram_total=16.0,
             fan=1480, ssd_t=42.0, gpu_w=118.0, uptime="3h12m")
    for i in range(56):
        s["hist"].append((52 + (i * 7) % 12 + i * 0.12, 60 + (i * 5) % 9 + i * 0.2))
    return s


def to_panel(img):
    w, h = img.size
    cell = SCALE
    out = Image.new("RGB", (w * cell + 2 * PAD, h * cell + 2 * PAD), BEZEL)
    d = ImageDraw.Draw(out)
    px = img.load()
    for y in range(h):
        for x in range(w):
            x0, y0 = PAD + x * cell, PAD + y * cell
            d.rectangle((x0, y0, x0 + cell - 1 - GAP, y0 + cell - 1 - GAP),
                        fill=ON if px[x, y] else OFF)
    return out


def render(name, draw):
    img = Image.new("1", (T.W, T.H), 0)
    draw(img, ImageDraw.Draw(img))
    return name, img


def main():
    out_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "docs", "images")
    os.makedirs(out_dir, exist_ok=True)
    T.CFG["pixel_shift_seconds"] = 0

    stats = demo_stats()
    ui = T.UI(stats, 0.0)
    ui.bar = {"cpu": stats["cpu_load"], "gpu": stats["gpu_load"]}
    ui.peak = {"cpu": (52.0, 0.0), "gpu": (90.0, 0.0)}
    ui.smooth, ui.angle, ui.tick = 70.0, 25.0, 5
    ui.page_start = 0.0
    ui.session = {"since": -2843.0, "name": "Cyberpunk 2077", "end": None,
                  "pk_c": 78.0, "pk_g": 84.0, "gsum": 82.0 * 100, "n": 100}

    frames = [
        render("splash", lambda img, d: ui.splash(d, img, 2.6)),
        render("hud", lambda img, d: ui.page_hud(d, 1.0)),
        render("system", lambda img, d: ui.page_system(d, 1.0)),
        render("trend", lambda img, d: ui.page_trend(d, 1.0)),
        render("now-playing", lambda img, d: ui.page_toast(d, img, 1.0)),
        render("game", lambda img, d: ui.page_game(d, img, 1.0)),
        render("session-summary", lambda img, d: ui.page_summary(d, img, 0.5)),
    ]
    hot = dict(stats, cpu_t=97.0, gpu_t=99.0)
    ui.s = hot
    frames.append(render("warning", lambda img, d: ui.danger(d, 0.0)))

    panels = []
    for name, img in frames:
        p = to_panel(img)
        p.save(os.path.join(out_dir, f"screen-{name}.png"))
        panels.append(p)

    cols = 4
    pw, ph = panels[0].size
    rows = (len(panels) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * pw + (cols + 1) * 8, rows * ph + (rows + 1) * 8),
                      (255, 255, 255))
    for i, p in enumerate(panels):
        r, c = divmod(i, cols)
        sheet.paste(p, (8 + c * (pw + 8), 8 + r * (ph + 8)))
    sheet.save(os.path.join(out_dir, "screens.png"))
    print(f"wrote {len(panels)} screens + screens.png to {out_dir}")


if __name__ == "__main__":
    main()
