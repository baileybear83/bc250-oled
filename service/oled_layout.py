# SPDX-License-Identifier: MIT
"""
Shared code for the BC-250 OLED service (oled_temps.py) and the OLED Control
app (oled_control.py): settings, fonts, drawing parts, live-value fields and
custom screen layouts. Installed to /var/lib/oled-temps next to the service.
"""
import copy
import glob
import json
import os
import re
import time

from PIL import ImageFont

W, H = 128, 64

BASE = os.path.dirname(os.path.abspath(__file__))
CONF_DIR = os.path.join(BASE, "config")
CONF_FILE = os.path.join(CONF_DIR, "config.json")
LAYOUT_DIR = os.path.join(CONF_DIR, "layouts")
RUN_DIR = "/run/oled-temps"
STATS_FILE = os.path.join(RUN_DIR, "stats.json")

BUILTIN_PAGES = {"hud": "HUD", "system": "System", "trend": "Trend"}

DEFAULTS = {
    "pages": [{"id": "hud", "enabled": True, "seconds": 12},
              {"id": "system", "enabled": True, "seconds": 4},
              {"id": "trend", "enabled": True, "seconds": 4}],
    "auto_cycle": True,        # rotate through the ticked pages
    "pin": "",                 # page id to show on its own ("" = rotate)
    "show_splash": True,
    "game_page": True,         # take over with the game screen while gaming
    "screen_on": True,
    "brightness": 207,         # 0-255
    "auto_dim_after": 300,     # seconds idle before dimming, 0 = never
    "dim_brightness": 25,
    "sleep_enabled": False,    # screen off between these times
    "sleep_start": "23:30",
    "sleep_end": "08:00",
    "wake_for_games": True,    # ...unless a game is running
    "pixel_shift_seconds": 60,
    "fps": 12,
    "warn_enabled": True,
    "warn_temp": 95,
    "pre_warn": 85,
    "warn_line1": "DANGER TO",
    "warn_line2": "MANIFOLD",
    "face_levels": [30, 60, 85],
    "game_detect_gpu": 40,
}


# ------------------------------ settings files ------------------------------
def load_config():
    cfg = copy.deepcopy(DEFAULTS)
    try:
        with open(CONF_FILE) as f:
            user = json.load(f)
        if isinstance(user, dict):
            for k, v in user.items():
                if k in cfg and type(v) is type(cfg[k]):
                    cfg[k] = v
                elif k in cfg and isinstance(cfg[k], (int, float)) and isinstance(v, (int, float)):
                    cfg[k] = v
    except (OSError, ValueError):
        pass
    return cfg


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


def slugify(name):
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s or "screen"


def load_layouts():
    out = {}
    for p in sorted(glob.glob(os.path.join(LAYOUT_DIR, "*.json"))):
        try:
            with open(p) as f:
                lay = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(lay, dict) and isinstance(lay.get("elements"), list):
            key = os.path.splitext(os.path.basename(p))[0]
            lay.setdefault("name", key)
            out[key] = lay
    return out


def config_stamp():
    """Changes whenever the settings or any layout file changes."""
    st = []
    for p in [CONF_FILE] + glob.glob(os.path.join(LAYOUT_DIR, "*.json")):
        try:
            st.append((p, os.stat(p).st_mtime_ns))
        except OSError:
            pass
    return tuple(sorted(st))


def page_name(pid, layouts):
    """Display name for a page id, or None if that page doesn't exist."""
    if pid in BUILTIN_PAGES:
        return BUILTIN_PAGES[pid]
    if pid.startswith("custom:") and pid[7:] in layouts:
        return layouts[pid[7:]].get("name", pid[7:])
    return None


def _mins(hhmm):
    try:
        h, m = str(hhmm).split(":")
        return int(h) * 60 + int(m)
    except ValueError:
        return None


def in_sleep_window(cfg, t=None):
    if not cfg.get("sleep_enabled"):
        return False
    a, b = _mins(cfg.get("sleep_start")), _mins(cfg.get("sleep_end"))
    if a is None or b is None or a == b:
        return False
    lt = time.localtime(t)
    now = lt.tm_hour * 60 + lt.tm_min
    return a <= now < b if a < b else (now >= a or now < b)


# ------------------------------ fonts ------------------------------
def find_font():
    forced = os.environ.get("OLED_FONT")
    if forced and os.path.exists(forced):
        return forced
    for pattern in ("DejaVuSansMono-Bold.ttf", "AdwaitaMono-Bold.ttf",
                    "DejaVuSansMono.ttf", "*Mono*Bold*.ttf", "*Mono*.ttf"):
        found = glob.glob(f"/usr/share/fonts/**/{pattern}", recursive=True)
        if found:
            return sorted(found)[0]
    return None


FONT_PATH = find_font()
_fonts = {}


def font(size):
    size = int(size)
    if size not in _fonts:
        f = None
        if FONT_PATH:
            try:
                f = ImageFont.truetype(FONT_PATH, size)
            except OSError:
                f = None
        if f is None:
            try:
                f = ImageFont.load_default(size)
            except TypeError:
                f = ImageFont.load_default()
        _fonts[size] = f
    return _fonts[size]


def tw(d, s, f):
    return d.textlength(s, font=f)


def text(d, xy, s, f, fill=1, anchor="ls"):
    d.text(xy, s, font=f, fill=fill, anchor=anchor)


def fit(d, s, max_w, sizes):
    """Largest font from sizes (descending) where s fits in max_w pixels."""
    for size in sizes:
        if tw(d, s, font(size)) <= max_w:
            return font(size)
    return font(sizes[-1])


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def ease(p):
    p = clamp(p, 0.0, 1.0)
    return 1 - (1 - p) ** 3


def fmt_dur(sec):
    sec = int(max(0, sec))
    h, rem = divmod(sec, 3600)
    m, sc = divmod(rem, 60)
    return f"{h}h{m:02d}m" if h else f"{m:02d}:{sc:02d}"


# ------------------------------ drawing parts ------------------------------
def pill(d, x, y, label, filled=True):
    """Rounded tag with a label. Returns its right edge."""
    f = font(9)
    w = int(tw(d, label, f)) + 7
    if filled:
        d.rounded_rectangle((x, y, x + w, y + 9), radius=2, fill=1)
        text(d, (x + 4, y + 8), label, f, fill=0)
    else:
        d.rounded_rectangle((x, y, x + w, y + 9), radius=2, outline=1)
        text(d, (x + 4, y + 8), label, f, fill=1)
    return x + w


def seg_bar(d, x, y, w, h, pct, peak=None, seg=3, gap=1):
    """Segmented level bar with a hollow peak-hold segment."""
    n = max(1, w // (seg + gap))
    on = int(round(clamp(pct, 0, 100) / 100 * n))
    for i in range(n):
        x0 = x + i * (seg + gap)
        if i < on:
            d.rectangle((x0, y, x0 + seg - 1, y + h - 1), fill=1)
        else:
            d.line((x0, y + h - 1, x0 + seg - 1, y + h - 1), fill=1)
    if peak is not None:
        pi = min(n - 1, max(0, int(round(clamp(peak, 0, 100) / 100 * n)) - 1))
        if pi >= on:
            x0 = x + pi * (seg + gap)
            d.rectangle((x0, y, x0 + seg - 1, y + h - 1), outline=1)


def temp_readout(d, x, base, t, size, small=13):
    """Big number + degree ring + small C. Returns right edge."""
    f_big = fit(d, "100", 42 if size >= 20 else 30, list(range(size, 11, -2)))
    f_small = font(small)
    s = "--" if t is None else f"{t:.0f}"
    text(d, (x, base), s, f_big)
    xr = x + tw(d, s, f_big)
    top = base + f_big.getbbox("0", anchor="ls")[1]
    d.ellipse((xr + 2, top, xr + 5, top + 3), outline=1)
    text(d, (xr + 7, base), "C", f_small)
    return xr + 7 + tw(d, "C", f_small)


def mini_fan(d, cx, cy, r, angle):
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=1)
    for k in range(3):
        a = angle + k * 120
        d.pieslice((cx - r, cy - r, cx + r, cy + r), a, a + 50, fill=1)
    d.ellipse((cx - 1, cy - 1, cx + 1, cy + 1), fill=0)


def face_level(load, levels=(30, 60, 85)):
    for n, limit in enumerate(levels):
        if load < limit:
            return n
    return len(levels)


def draw_face(d, level, tick, cx=64, cy=55):
    """16px face centered at (cx, cy)."""
    cx += (tick % 2) * 2 - 1 if level >= 3 else 0     # panic = shaking
    d.ellipse((cx - 8, cy - 8, cx + 8, cy + 8), outline=1)
    blink = (tick % 40) in (0, 1)
    if level in (0, 1):
        if blink:
            d.line((cx - 4, cy - 2, cx - 3, cy - 2), fill=1)
            d.line((cx + 3, cy - 2, cx + 4, cy - 2), fill=1)
        else:
            d.rectangle((cx - 4, cy - 3, cx - 3, cy - 2), fill=1)
            d.rectangle((cx + 3, cy - 3, cx + 4, cy - 2), fill=1)
        if level == 0:                                  # neutral
            d.line((cx - 4, cy + 4, cx + 4, cy + 4), fill=1)
        else:                                           # smile
            d.arc((cx - 4, cy - 2, cx + 4, cy + 5), 20, 160, fill=1)
    elif level == 2:                                    # straining
        d.line((cx - 5, cy - 6, cx - 2, cy - 4), fill=1)
        d.line((cx + 5, cy - 6, cx + 2, cy - 4), fill=1)
        d.rectangle((cx - 4, cy - 2, cx - 3, cy - 1), fill=1)
        d.rectangle((cx + 3, cy - 2, cx + 4, cy - 1), fill=1)
        d.rectangle((cx - 4, cy + 3, cx + 4, cy + 5), outline=1)
        d.line((cx, cy + 3, cx, cy + 5), fill=1)
        sy = cy - 8 + (tick // 2) % 6                   # sweat drop
        d.ellipse((cx + 10, sy, cx + 12, sy + 3), fill=1)
    else:                                               # panic
        d.ellipse((cx - 6, cy - 6, cx - 2, cy - 2), outline=1)
        d.ellipse((cx + 2, cy - 6, cx + 6, cy - 2), outline=1)
        d.point((cx - 4, cy - 4), fill=1)
        d.point((cx + 4, cy - 4), fill=1)
        d.ellipse((cx - 3, cy + 1, cx + 3, cy + 6), outline=1)


def graph(d, x, y, w, h, series, warn=95, lo=30, hi=100):
    """Bracketed temperature graph; newest sample at the right edge."""
    for (cx, cy, sx, sy) in ((x, y, 1, 1), (x + w - 1, y, -1, 1),
                             (x, y + h - 1, 1, -1), (x + w - 1, y + h - 1, -1, -1)):
        d.line((cx, cy, cx + 3 * sx, cy), fill=1)
        d.line((cx, cy, cx, cy + 3 * sy), fill=1)
    px0, py0, pw, ph = x + 2, y + 2, w - 4, h - 4
    if pw < 2 or ph < 2:
        return
    series = list(series)[-pw:]
    wy = py0 + ph - 1 - (warn - lo) / (hi - lo) * (ph - 1)
    for xx in range(px0, px0 + pw, 4):                   # warning line
        d.point((xx, int(round(wy))), fill=1)
    pts = []
    n = len(series)
    for i, v in enumerate(series):
        if v is None:
            continue
        px = px0 + pw - n + i
        py = py0 + ph - 1 - (clamp(v, lo, hi) - lo) / (hi - lo) * (ph - 1)
        pts.append((px, int(round(py))))
    for (px, py) in pts:                                 # dotted fill under the line
        if px % 3 == 0:
            for yy in range(py + 3, py0 + ph, 2):
                d.point((px, yy), fill=1)
    if len(pts) >= 2:
        d.line(pts, fill=1)
    if pts:
        ex, ey = pts[-1]
        d.rectangle((ex - 1, ey - 1, ex + 1, ey + 1), fill=1)


def gamepad(d, x, y):
    """16x9 controller glyph."""
    d.rounded_rectangle((x, y + 1, x + 15, y + 8), radius=3, outline=1)
    d.line((x + 2, y + 4, x + 6, y + 4), fill=1)
    d.line((x + 4, y + 2, x + 4, y + 6), fill=1)
    d.point((x + 11, y + 3), fill=1)
    d.point((x + 13, y + 5), fill=1)


# ------------------------------ live values ------------------------------
FIELDS = {   # key: (label, default decimals, default suffix)
    "cpu_t": ("CPU temp", 0, "°"),
    "gpu_t": ("GPU temp", 0, "°"),
    "cpu_load": ("CPU load", 0, "%"),
    "gpu_load": ("GPU load", 0, "%"),
    "cpu_ghz": ("CPU clock", 1, "G"),
    "gpu_ghz": ("GPU clock", 1, "G"),
    "ram_used": ("RAM used", 1, "G"),
    "ram_total": ("RAM total", 0, "G"),
    "ram_pct": ("RAM used %", 0, "%"),
    "fan": ("Fan RPM", 0, ""),
    "ssd_t": ("SSD temp", 0, "°"),
    "gpu_w": ("GPU power", 0, "W"),
    "uptime": ("Uptime", 0, ""),
    "clock": ("Clock (24h)", 0, ""),
    "clock12": ("Clock (12h)", 0, ""),
    "date": ("Date", 0, ""),
    "game_name": ("Game name", 0, ""),
    "game_time": ("Game time", 0, ""),
}
TEXT_FIELDS = {"uptime", "clock", "clock12", "date", "game_name", "game_time"}
NUM_FIELDS = [k for k in FIELDS if k not in TEXT_FIELDS]
GRAPH_FIELDS = ["cpu_t", "gpu_t"]


def field_num(vals, key):
    if key == "ram_pct":
        u, t = vals.get("ram_used"), vals.get("ram_total")
        return u / t * 100 if u is not None and t else None
    v = vals.get(key)
    return float(v) if isinstance(v, (int, float)) else None


def field_text(vals, key, decimals=None, prefix="", suffix=None):
    _, dec, suf = FIELDS.get(key, (key, 0, ""))
    decimals = dec if decimals is None else decimals
    suffix = suf if suffix is None else suffix
    g = vals.get("game")
    if key == "uptime":
        s = vals.get("uptime") or "--"
    elif key == "clock":
        s = time.strftime("%H:%M")
    elif key == "clock12":
        s = time.strftime("%I:%M").lstrip("0")
    elif key == "date":
        s = time.strftime("%a %d %b")
    elif key == "game_name":
        s = g["name"] if g else "--"
    elif key == "game_time":
        s = fmt_dur(time.monotonic() - g["since"]) if g else "--"
    else:
        v = field_num(vals, key)
        if v is None:
            return f"{prefix}--"
        s = f"{v:.{int(decimals)}f}"
    return f"{prefix}{s}{suffix}"


# ------------------------------ custom layouts ------------------------------
ANCH = {"left": "ls", "center": "ms", "right": "rs"}

ELEMENT_DEFAULTS = {
    "text":  {"text": "LABEL", "x": 2, "y": 12, "size": 10, "align": "left"},
    "value": {"field": "cpu_t", "x": 2, "y": 30, "size": 16, "align": "left",
              "prefix": "", "suffix": "°", "decimals": 0},
    "bar":   {"field": "cpu_load", "x": 2, "y": 40, "w": 56, "h": 6, "max": 100,
              "style": "segments"},
    "pill":  {"text": "CPU", "x": 2, "y": 0, "filled": True},
    "face":  {"x": 64, "y": 55},
    "fan":   {"x": 64, "y": 5, "r": 4},
    "graph": {"field": "cpu_t", "x": 2, "y": 24, "w": 60, "h": 39},
    "line":  {"x": 0, "y": 32, "x2": 127, "y2": 32, "dotted": False},
    "rect":  {"x": 0, "y": 0, "w": 20, "h": 10, "filled": False},
}


def new_element(kind):
    e = {"type": kind}
    e.update(copy.deepcopy(ELEMENT_DEFAULTS[kind]))
    return e


STARTER_LAYOUT = {"name": "My screen", "elements": [
    {"type": "pill", "text": "CPU", "x": 2, "y": 0, "filled": True},
    {"type": "pill", "text": "GPU", "x": 69, "y": 0, "filled": True},
    {"type": "fan", "x": 62, "y": 5, "r": 4},
    {"type": "value", "field": "cpu_t", "x": 2, "y": 33, "size": 24, "align": "left",
     "prefix": "", "suffix": "°", "decimals": 0},
    {"type": "value", "field": "gpu_t", "x": 69, "y": 33, "size": 24, "align": "left",
     "prefix": "", "suffix": "°", "decimals": 0},
    {"type": "bar", "field": "cpu_load", "x": 3, "y": 37, "w": 56, "h": 6, "max": 100,
     "style": "segments"},
    {"type": "bar", "field": "gpu_load", "x": 70, "y": 37, "w": 56, "h": 6, "max": 100,
     "style": "segments"},
    {"type": "value", "field": "cpu_load", "x": 3, "y": 59, "size": 14, "align": "left",
     "prefix": "", "suffix": "%", "decimals": 0},
    {"type": "value", "field": "gpu_load", "x": 125, "y": 59, "size": 14, "align": "right",
     "prefix": "", "suffix": "%", "decimals": 0},
    {"type": "face", "x": 64, "y": 55},
]}


def _i(e, k, dflt=0):
    try:
        return int(e.get(k, dflt))
    except (TypeError, ValueError):
        return dflt


def element_string(e, vals):
    if e.get("type") == "text":
        return str(e.get("text", ""))
    return field_text(vals, e.get("field", "cpu_t"), _i(e, "decimals", 0),
                      str(e.get("prefix", "")), str(e.get("suffix", "")))


def draw_element(e, vals, ctx, img, d):
    k = e.get("type")
    x, y = _i(e, "x"), _i(e, "y")
    if k in ("text", "value"):
        s = element_string(e, vals)
        if s:
            text(d, (x, y), s, font(clamp(_i(e, "size", 10), 6, 64)),
                 anchor=ANCH.get(e.get("align"), "ls"))
    elif k == "bar":
        v = field_num(vals, e.get("field", "cpu_load")) or 0
        pct = v / max(1, _i(e, "max", 100)) * 100
        w, h = max(1, _i(e, "w", 56)), max(1, _i(e, "h", 6))
        if e.get("style") == "solid":
            d.rectangle((x, y, x + w - 1, y + h - 1), outline=1)
            fw = int(round((w - 2) * clamp(pct, 0, 100) / 100))
            if fw > 0 and h > 2:
                d.rectangle((x + 1, y + 1, x + fw, y + h - 2), fill=1)
        else:
            seg_bar(d, x, y, w, h, pct)
    elif k == "pill":
        pill(d, x, y, str(e.get("text", "")), filled=bool(e.get("filled", True)))
    elif k == "face":
        lvl = face_level(ctx.get("smooth", 0), ctx.get("face_levels", (30, 60, 85)))
        draw_face(d, lvl, ctx.get("tick", 0), x, y)
    elif k == "fan":
        mini_fan(d, x, y, max(2, _i(e, "r", 4)), ctx.get("angle", 0))
    elif k == "graph":
        idx = 1 if e.get("field") == "gpu_t" else 0
        hist = vals.get("hist") or []
        graph(d, x, y, max(8, _i(e, "w", 60)), max(8, _i(e, "h", 39)),
              [hp[idx] if hp else None for hp in hist], warn=ctx.get("warn_temp", 95))
    elif k == "line":
        x2, y2 = _i(e, "x2", x), _i(e, "y2", y)
        if e.get("dotted"):
            n = max(abs(x2 - x), abs(y2 - y))
            for t in range(0, n + 1, 2):
                d.point((x + (x2 - x) * t // max(n, 1), y + (y2 - y) * t // max(n, 1)), fill=1)
        else:
            d.line((x, y, x2, y2), fill=1)
    elif k == "rect":
        w, h = max(1, _i(e, "w", 20)), max(1, _i(e, "h", 10))
        d.rectangle((x, y, x + w - 1, y + h - 1), outline=1,
                    fill=1 if e.get("filled") else None)


def render_layout(layout, vals, ctx, img, d):
    for e in layout.get("elements", []):
        try:
            draw_element(e, vals, ctx, img, d)
        except Exception as ex:   # one bad element shouldn't blank the screen
            print("layout element error:", ex, flush=True)


def element_bbox(e, vals, d):
    """Pixel box (x0, y0, x1, y1) an element covers, for the editor."""
    k = e.get("type")
    x, y = _i(e, "x"), _i(e, "y")
    if k in ("text", "value"):
        s = element_string(e, vals) or " "
        return d.textbbox((x, y), s, font=font(clamp(_i(e, "size", 10), 6, 64)),
                          anchor=ANCH.get(e.get("align"), "ls"))
    if k == "pill":
        return (x, y, x + int(tw(d, str(e.get("text", "")), font(9))) + 7, y + 9)
    if k == "face":
        return (x - 9, y - 8, x + 9, y + 8)
    if k == "fan":
        r = max(2, _i(e, "r", 4))
        return (x - r, y - r, x + r, y + r)
    if k == "line":
        x2, y2 = _i(e, "x2", x), _i(e, "y2", y)
        return (min(x, x2) - 1, min(y, y2) - 1, max(x, x2) + 1, max(y, y2) + 1)
    w, h = _i(e, "w", 10), _i(e, "h", 10)
    return (x, y, x + w - 1, y + h - 1)
