#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""
BC-250 OLED HUD
128x64 SSD1306/SSD1309 on the PIIX4 SMBus (no I2C block writes, so partial updates).

Boot splash, then it cycles through the pages ticked in OLED Control:
  HUD     CPU/GPU temp, clock, load bars with peak-hold, and the mood face
  SYSTEM  RAM, fan RPM, SSD temp, GPU power, uptime
  TREND   2-minute CPU/GPU temperature history
  custom  any screens designed in the OLED Control app
While a game is running it locks onto a GAME screen (banner when it starts,
live temps/loads/RAM, session timer, summary when you quit).
Above the warning temperature the whole screen flashes the warning.

Settings live in config/config.json next to this file and custom screens in
config/layouts/. Both are edited by the OLED Control app and picked up live.
Live readings are published to /run/oled-temps/stats.json for the app.
"""
import collections
import glob
import json
import os
import re
import threading
import time

from PIL import Image, ImageDraw

from oled_layout import (
    W, H, RUN_DIR, STATS_FILE, FONT_PATH,
    font, tw, text, fit, clamp, ease, fmt_dur,
    pill, seg_bar, temp_readout, mini_fan, face_level, draw_face, graph, gamepad,
    load_config, load_layouts, config_stamp, page_name, in_sleep_window, render_layout,
)

# Bus and address can be overridden from the systemd unit (see install.sh).
BUS = int(os.environ.get("OLED_BUS", "4"))
ADDR = int(os.environ.get("OLED_ADDR", "0x3C"), 0)

# fixed timings (everything else is set in the OLED Control app)
SPLASH_LEN = 3.4
WIPE_SECONDS = 0.6
GAME_DETECT_SECS = 15        # non-Steam games: GPU load held this long = "gaming"
GAME_END_SECS = 8            # Steam game must be gone this long before the session ends
GAME_TOAST_SECONDS = 6       # "NOW PLAYING" banner when a game starts
SUMMARY_SECONDS = 8          # session summary after the game ends
BOTTOM_ROTATE = (6, 3)       # game screen bottom strip: seconds on RAM, seconds on timer

CFG = load_config()
LAYOUTS = load_layouts()


# ------------------------------ display bus ------------------------------
def make_device():
    from luma.core.interface.serial import i2c
    from luma.oled.device import ssd1306

    class SMBusI2C(i2c):
        """PIIX4 SMBus can't do I2C block writes, so send byte/word at a time.
        Only the parts of the screen that changed are sent."""
        PW, PAGES = 128, 8
        _prev = None

        def command(self, *cmd):
            for c in cmd:
                self._bus.write_byte_data(self._addr, 0x00, c)

        def _write(self, chunk):
            n = len(chunk)
            i = 0
            while i + 1 < n:
                self._bus.write_word_data(self._addr, 0x40,
                                          chunk[i] | (chunk[i + 1] << 8))
                i += 2
            if i < n:
                self._bus.write_byte_data(self._addr, 0x40, chunk[i])

        def data(self, data):
            PW, PAGES = self.PW, self.PAGES
            data = bytes(data)
            if len(data) != PW * PAGES or self._prev is None:
                self._write(data)
                self._prev = data if len(data) == PW * PAGES else None
                return
            prev = self._prev
            rects = []   # [first_page, last_page, first_col, last_col]
            for p in range(PAGES):
                a = prev[p * PW:(p + 1) * PW]
                b = data[p * PW:(p + 1) * PW]
                if a == b:
                    continue
                spans = []   # changed column spans; small gaps are merged
                for c in range(PW):
                    if a[c] != b[c]:
                        if spans and c - spans[-1][1] <= 12:
                            spans[-1][1] = c
                        else:
                            spans.append([c, c])
                for c0, c1 in spans:
                    for r in rects:
                        if r[1] == p - 1 and c0 <= r[3] + 4 and c1 >= r[2] - 4:
                            u0, u1 = min(c0, r[2]), max(c1, r[3])
                            merged = 6 + ((p - r[0] + 1) * (u1 - u0 + 1) + 1) // 2
                            apart = (12 + ((r[1] - r[0] + 1) * (r[3] - r[2] + 1) + 1) // 2
                                     + (c1 - c0 + 2) // 2)
                            if merged <= apart:
                                r[1], r[2], r[3] = p, u0, u1
                                break
                    else:
                        rects.append([p, p, c0, c1])
            for p0, p1, c0, c1 in rects:
                self.command(0x21, c0, c1, 0x22, p0, p1)
                chunk = bytearray()
                for p in range(p0, p1 + 1):
                    chunk += data[p * PW + c0: p * PW + c1 + 1]
                self._write(chunk)
            self._prev = data

    return ssd1306(SMBusI2C(port=BUS, address=ADDR))


# ------------------------------ pages from settings ------------------------------
def valid_page(pid):
    return isinstance(pid, str) and page_name(pid, LAYOUTS) is not None


def rotation():
    """Pages to show, in order."""
    pin = CFG.get("pin") or ""
    if valid_page(pin):
        return [pin]
    out = [p.get("id") for p in CFG.get("pages", [])
           if isinstance(p, dict) and p.get("enabled", True) and valid_page(p.get("id"))]
    return out or ["hud"]


def page_seconds(pid):
    for p in CFG.get("pages", []):
        if isinstance(p, dict) and p.get("id") == pid:
            try:
                return max(1.0, float(p.get("seconds", 8)))
            except (TypeError, ValueError):
                break
    return 8.0


# ------------------------------ sensors ------------------------------
def read(path):
    with open(path) as f:
        return f.read().strip()


_hw = {}


def hwmon(name):
    d = _hw.get(name)
    if d and os.path.isdir(d):
        return d
    for p in glob.glob("/sys/class/hwmon/hwmon*"):
        try:
            if read(p + "/name") == name:
                _hw[name] = p
                return p
        except OSError:
            pass
    return None


def hw_num(name, fname, scale=1.0):
    d = hwmon(name)
    if not d:
        return None
    try:
        return float(read(f"{d}/{fname}")) / scale
    except (OSError, ValueError):
        return None


def cpu_times():
    v = list(map(int, open("/proc/stat").readline().split()[1:]))
    return sum(v), v[3] + v[4]  # total, idle+iowait


def scan_gpu_paths():
    """Full (slow) scan: which fdinfo files belong to GPU clients."""
    found = []
    for p in glob.glob("/proc/[0-9]*/fdinfo/*"):
        try:
            if "drm-engine-gfx" in open(p).read():
                found.append(p)
        except OSError:
            continue
    return found


def read_gpu_ns(paths):
    """Total GPU time (ns) used by all DRM clients.

    A client can be open on several file descriptors (dup'd fds, threads), and
    each one reports the same counter, so every drm-client-id is counted once.
    """
    per_client = {}
    for p in paths:
        try:
            cid = ns = None
            for line in open(p).read().splitlines():
                if line.startswith("drm-client-id:"):
                    cid = line.split()[1]
                elif line.startswith("drm-engine-gfx:"):
                    ns = int(line.split()[1])
        except (OSError, ValueError, IndexError):
            continue
        if ns is not None:
            key = cid if cid is not None else p
            per_client[key] = max(ns, per_client.get(key, 0))
    return sum(per_client.values())


def gpu_ghz():
    v = hw_num("amdgpu", "freq1_input", 1e9)
    if v:
        return v
    for p in glob.glob("/sys/class/drm/card*/device/pp_dpm_sclk"):
        try:
            for line in open(p):
                if line.strip().endswith("*"):
                    m = re.search(r"(\d+)\s*[Mm][Hh][Zz]", line)
                    if m:
                        return int(m.group(1)) / 1000
        except OSError:
            pass
    return None


def cpu_ghz():
    best = 0.0
    for p in glob.glob("/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq"):
        try:
            best = max(best, float(read(p)) / 1e6)
        except (OSError, ValueError):
            pass
    if best:
        return best
    try:
        mhz = [float(m) for m in re.findall(r"cpu MHz\s*:\s*([\d.]+)",
                                            open("/proc/cpuinfo").read())]
        return max(mhz) / 1000 if mhz else None
    except OSError:
        return None


def fan_rpm():
    d = hwmon("nct6686")
    if not d:
        return None
    best = 0
    for p in glob.glob(d + "/fan*_input"):
        try:
            best = max(best, int(read(p)))
        except (OSError, ValueError):
            pass
    return best or None


def ram_gb():
    try:
        info = {}
        for line in open("/proc/meminfo"):
            k, v = line.split(":")
            info[k] = int(v.split()[0])
        total = info["MemTotal"] / 1048576
        used = total - info["MemAvailable"] / 1048576
        return used, total
    except (OSError, KeyError, ValueError):
        return None, None


def uptime_str():
    try:
        s = int(float(read("/proc/uptime").split()[0]))
    except (OSError, ValueError):
        return "--"
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m = s // 60
    if d:
        return f"{d}d{h}h"
    if h:
        return f"{h}h{m:02d}m"
    return f"{m}m"


STEAM_ROOTS = ("/var/home/*/.local/share/Steam", "/home/*/.local/share/Steam",
               "/var/home/*/.var/app/com.valvesoftware.Steam/.local/share/Steam",
               "/home/*/.var/app/com.valvesoftware.Steam/.local/share/Steam")
APPID_RE = re.compile(rb"AppId=(\d+)")
_names = {}


def find_steam_appid():
    """AppId of the running Steam game (from its SteamLaunch process), or None."""
    for p in glob.glob("/proc/[0-9]*/cmdline"):
        try:
            with open(p, "rb") as f:
                c = f.read(2048)
        except OSError:
            continue
        if b"SteamLaunch" in c:
            m = APPID_RE.search(c)
            if m and int(m.group(1)):
                return int(m.group(1))
    return None


def steam_libraries():
    libs = []
    for pat in STEAM_ROOTS:
        for root in glob.glob(pat):
            libs.append(root + "/steamapps")
            try:
                txt = read(root + "/steamapps/libraryfolders.vdf")
            except OSError:
                continue
            libs += [m + "/steamapps" for m in re.findall(r'"path"\s+"([^"]+)"', txt)]
    seen, out = set(), []
    for lib in libs:
        if lib not in seen and os.path.isdir(lib):
            seen.add(lib)
            out.append(lib)
    return out


def steam_name(appid):
    if appid in _names:
        return _names[appid]
    for lib in steam_libraries():
        try:
            txt = read(f"{lib}/appmanifest_{appid}.acf")
        except OSError:
            continue
        m = re.search(r'"name"\s+"([^"]+)"', txt)
        if m:
            _names[appid] = re.sub("[\u2122\u00ae\u00a9]", "", m.group(1)).strip()
            return _names[appid]
    return f"Steam app {appid}"


class GameDetector:
    """Turns once-a-second samples into 'a game is running' (name + start time)."""

    def __init__(self):
        self.hot = self.low = self.gone = 0
        self.src = None            # None | "steam" | "heur"
        self.since = None
        self.appid = None
        self.name = None

    def update(self, now, appid, gpu_load, name_of):
        self.hot = self.hot + 1 if gpu_load >= CFG["game_detect_gpu"] else 0
        self.low = self.low + 1 if gpu_load < 15 else 0
        if appid:
            self.gone = 0
            self.appid = appid
            if self.src is None:
                self.since = now
            self.src = "steam"
            self.name = name_of(appid)
        else:
            self.gone += 1
            if self.src == "steam" and self.gone >= GAME_END_SECS:
                self.src, self.since, self.appid = None, None, None
                self.hot = 0       # needs a fresh stretch of load to count as a new game
            elif self.src is None and self.hot >= GAME_DETECT_SECS:
                self.src, self.since, self.name = "heur", now, "GAME"
            elif self.src == "heur" and self.low >= 20:
                self.src, self.since = None, None
        if self.src is None:
            return None
        return {"name": self.name, "since": self.since,
                "appid": self.appid if self.src == "steam" else None}


def new_stats():
    return {"cpu_load": 0.0, "gpu_load": 0.0,
            "cpu_t": None, "gpu_t": None,
            "cpu_ghz": None, "gpu_ghz": None,
            "ram_used": None, "ram_total": None,
            "fan": None, "ssd_t": None, "gpu_w": None, "uptime": "--",
            "game": None, "page": "",
            "hist": collections.deque(maxlen=56)}   # (cpu_t, gpu_t) every 2 s


def write_stats(stats):
    """Publish the readings for the OLED Control app's live preview."""
    try:
        os.makedirs(RUN_DIR, exist_ok=True)
        snap = {k: v for k, v in stats.items() if k != "hist"}
        snap["hist"] = list(stats["hist"])
        tmp = STATS_FILE + ".tmp"
        with open(tmp, "w") as f:
            json.dump(snap, f)
        os.chmod(tmp, 0o644)
        os.replace(tmp, STATS_FILE)
    except (OSError, TypeError, ValueError):
        pass


def sampler(stats):
    """Background thread so the animation never waits on /proc scans."""
    pt, pi = cpu_times()
    paths = scan_gpu_paths()
    scanned = time.monotonic()
    pg, pw = read_gpu_ns(paths), time.monotonic()
    n = 0
    det = GameDetector()
    steam_id = None
    while True:
        time.sleep(1)
        try:
            now = time.monotonic()
            if now - scanned > 10:
                paths = scan_gpu_paths()
                scanned = time.monotonic()
            t, i = cpu_times()
            stats["cpu_load"] = clamp(100 * (1 - (i - pi) / max(t - pt, 1)), 0, 100)
            pt, pi = t, i
            g = read_gpu_ns(paths)
            now = time.monotonic()
            stats["gpu_load"] = clamp(100 * (g - pg) / max((now - pw) * 1e9, 1), 0, 100)
            pg, pw = g, now
            stats["cpu_t"] = hw_num("k10temp", "temp1_input", 1000)
            stats["gpu_t"] = hw_num("amdgpu", "temp1_input", 1000)
            stats["cpu_ghz"] = cpu_ghz()
            stats["gpu_ghz"] = gpu_ghz()
            stats["ram_used"], stats["ram_total"] = ram_gb()
            stats["fan"] = fan_rpm()
            stats["ssd_t"] = hw_num("nvme", "temp1_input", 1000)
            w = hw_num("amdgpu", "power1_average", 1e6)
            if w is None:
                w = hw_num("amdgpu", "power1_input", 1e6)
            stats["gpu_w"] = w
            stats["uptime"] = uptime_str()
            if n % 3 == 0:
                steam_id = find_steam_appid()
            stats["game"] = det.update(time.monotonic(), steam_id,
                                       stats["gpu_load"], steam_name)
            n += 1
            if n % 2 == 0:
                stats["hist"].append((stats["cpu_t"], stats["gpu_t"]))
            write_stats(stats)
        except Exception as e:   # never let the sampler die
            print("sampler error:", e, flush=True)


# ------------------------------ the UI ------------------------------
class UI:
    def __init__(self, stats, t0):
        self.s = stats
        self.t0 = t0
        self.tick = 0
        self.angle = 0.0
        self.smooth = 0.0
        self.bar = {"cpu": 0.0, "gpu": 0.0}
        self.peak = {"cpu": (0.0, t0), "gpu": (0.0, t0)}
        self.idle_since = None
        self.last_img = None
        self.old_img = None
        self.trans_start = None
        self.page_start = t0
        self.logo = None
        self.session = None
        self._strips = {}
        self.page = "splash" if CFG["show_splash"] else rotation()[0]

    def _switch(self, page, now):
        self.page = page
        self.page_start = now
        self.old_img = self.last_img
        self.trans_start = now

    def _update_pages(self, now):
        g = self.s["game"]
        p = self.page
        pages = rotation()
        if p == "splash":
            if now - self.page_start >= SPLASH_LEN:
                self._switch(pages[0], now)
            return
        if CFG["game_page"]:
            if g and p not in ("toast", "game"):
                self._switch("toast", now)
                return
            if not g and p in ("toast", "game"):
                if self.session:
                    self.session["end"] = now
                self._switch("summary", now)
                return
            if p == "toast":
                if now - self.page_start >= GAME_TOAST_SECONDS:
                    self._switch("game", now)
                return
            if p == "summary":
                if now - self.page_start >= SUMMARY_SECONDS:
                    self.session = None
                    self._switch(pages[0], now)
                return
            if p == "game":
                return
        if p not in pages:                    # settings changed, or game screen turned off
            self._switch(pages[0], now)
            return
        if (CFG["auto_cycle"] and len(pages) > 1
                and now - self.page_start >= page_seconds(p)):
            self._switch(pages[(pages.index(p) + 1) % len(pages)], now)

    def _track_session(self, now):
        g = self.s["game"]
        if not g:
            return
        ses = self.session
        if ses is None or ses["since"] != g["since"]:
            ses = self.session = {"since": g["since"], "name": g["name"], "end": None,
                                  "pk_c": 0.0, "pk_g": 0.0, "gsum": 0.0, "n": 0}
        ses["name"] = g["name"]
        ses["end"] = None
        for key, t in (("pk_c", self.s["cpu_t"]), ("pk_g", self.s["gpu_t"])):
            if t is not None:
                ses[key] = max(ses[key], t)
        ses["gsum"] += self.s["gpu_load"]
        ses["n"] += 1

    def marquee(self, img, d, x, base, width, s, f, t):
        """Name that scrolls when it is wider than the space."""
        w = int(tw(d, s, f))
        if w <= width:
            text(d, (x + (width - w) // 2, base), s, f)
            return
        gap, h = 28, 24
        key = (s, id(f))
        strip = self._strips.get(key)
        if strip is None:
            strip = Image.new("1", ((w + gap) * 2, h), 0)
            sd = ImageDraw.Draw(strip)
            text(sd, (0, h - 6), s, f)
            text(sd, (w + gap, h - 6), s, f)
            if len(self._strips) > 8:
                self._strips.clear()
            self._strips[key] = strip
        off = int(max(0.0, t) * 28) % (w + gap)
        img.paste(strip.crop((off, 0, off + width, h)), (x, base - (h - 6)))

    # ---- pages ----
    def page_hud(self, d, now):
        s = self.s
        f10 = font(10)
        blink = int(now * 3) % 2
        sides = (("CPU", 2, s["cpu_t"], s["cpu_ghz"], "cpu"),
                 ("GPU", 69, s["gpu_t"], s["gpu_ghz"], "gpu"))
        for label, x0, t, ghz, key in sides:
            warm = t is not None and t >= CFG["pre_warn"]
            right = pill(d, x0, 0, label, filled=not (warm and blink))
            g = "--" if not ghz else f"{ghz:.1f}G"
            text(d, (right + 4, 8), g, f10)
            temp_readout(d, x0 + 1, 34, t, 24)
            seg_bar(d, x0 + 1, 37, 56, 6, self.bar[key], self.peak[key][0])
        mini_fan(d, 62, 5, 4, self.angle)
        for y in range(13, 45, 3):                       # divider
            d.point((64, y), fill=1)
        f14 = font(14)
        text(d, (3, 59), f"{self.bar['cpu']:.0f}%", f14)
        text(d, (125, 59), f"{self.bar['gpu']:.0f}%", f14, anchor="rs")
        draw_face(d, face_level(self.smooth, CFG["face_levels"]), self.tick)

    def page_system(self, d, now):
        s = self.s
        pill(d, 2, 0, "SYSTEM")
        text(d, (125, 8), "UP " + s["uptime"], font(9), anchor="rs")
        f9 = font(9)
        used, total = s["ram_used"], s["ram_total"]
        text(d, (2, 21), "RAM", f9)
        if used is None:
            text(d, (125, 21), "--", f9, anchor="rs")
            pct = 0
        else:
            text(d, (125, 21), f"{used:.1f}/{total:.0f}G", f9, anchor="rs")
            pct = used / total * 100
        seg_bar(d, 2, 24, 124, 7, pct, seg=4, gap=1)
        for x in (43, 86):
            for y in range(36, 62, 3):
                d.point((x, y), fill=1)
        f8 = font(8)
        text(d, (2, 42), "FAN", f8)
        mini_fan(d, 28, 38, 4, self.angle)
        fan = s["fan"]
        f_val = font(15)
        text(d, (2, 59), "--" if fan is None else f"{fan}", f_val)
        text(d, (47, 42), "SSD", f8)
        temp_readout(d, 47, 59, s["ssd_t"], 15, small=9)
        text(d, (90, 42), "GPU PWR", f8)
        w = s["gpu_w"]
        if w is None:
            text(d, (90, 59), "--", f_val)
        else:
            sv = f"{w:.0f}"
            text(d, (90, 59), sv, f_val)
            text(d, (90 + tw(d, sv, f_val) + 2, 59), "W", font(11))

    def page_trend(self, d, now):
        s = self.s
        pill(d, 2, 0, "TREND")
        text(d, (125, 8), "LAST 2 MIN", font(9), anchor="rs")
        hist = list(s["hist"])
        f9 = font(9)
        for label, x0, idx, key in (("CPU", 2, 0, "cpu_t"), ("GPU", 66, 1, "gpu_t")):
            t = s[key]
            text(d, (x0, 21), f"{label} " + ("--" if t is None else f"{t:.0f}C"), f9)
            graph(d, x0, 24, 60, 39, [h[idx] for h in hist], warn=CFG["warn_temp"])

    def page_custom(self, d, img, pid):
        lay = LAYOUTS.get(pid[7:])
        if not lay:
            return
        vals = dict(self.s)
        vals["cpu_load"], vals["gpu_load"] = self.bar["cpu"], self.bar["gpu"]
        ctx = {"tick": self.tick, "angle": self.angle, "smooth": self.smooth,
               "warn_temp": CFG["warn_temp"], "face_levels": CFG["face_levels"]}
        render_layout(lay, vals, ctx, img, d)

    # ---- game pages ----
    def _bottom_strip(self, d, now):
        s = self.s
        used, total = s["ram_used"], s["ram_total"]
        pct = used / total * 100 if used is not None and total else None
        pinned = pct is not None and pct >= 92        # memory pressure -> stay on RAM
        a, b = BOTTOM_ROTATE
        show_ram = pinned or (now - self.page_start) % (a + b) < a
        f9 = font(9)
        if show_ram:
            warn = pinned and int(now * 3) % 2
            right = pill(d, 2, 54, "RAM", filled=not warn)
            seg_bar(d, right + 4, 55, 64, 7, pct or 0)
            val = "--" if used is None else f"{used:.1f}G"
            text(d, (125, 62), val, f9, anchor="rs")
        else:
            ses = self.session
            right = pill(d, 2, 54, "TIME")
            el = (now - ses["since"]) if ses else 0
            text(d, (right + 4, 62), fmt_dur(el), font(10))
            if ses:
                pk = f"PK C{ses['pk_c']:.0f} G{ses['pk_g']:.0f}"
                text(d, (125, 62), pk, f9, anchor="rs")

    def page_game(self, d, img, now):
        s = self.s
        f10 = font(10)
        blink = int(now * 3) % 2
        sides = (("CPU", 2, s["cpu_t"], s["cpu_ghz"], "cpu"),
                 ("GPU", 69, s["gpu_t"], s["gpu_ghz"], "gpu"))
        for label, x0, t, ghz, key in sides:
            warm = t is not None and t >= CFG["pre_warn"]
            right = pill(d, x0, 0, label, filled=not (warm and blink))
            g = "--" if not ghz else f"{ghz:.1f}G"
            text(d, (right + 4, 8), g, f10)
            temp_readout(d, x0 + 1, 31, t, 24)
            seg_bar(d, x0 + 1, 34, 56, 6, self.bar[key], self.peak[key][0])
        mini_fan(d, 62, 5, 4, self.angle)
        for y in range(13, 41, 3):
            d.point((64, y), fill=1)
        f13 = font(13)
        text(d, (3, 51), f"{self.bar['cpu']:.0f}%", f13)
        text(d, (125, 51), f"{self.bar['gpu']:.0f}%", f13, anchor="rs")
        self._bottom_strip(d, now)

    def page_toast(self, d, img, now):
        ses = self.session
        t = now - self.page_start
        pill(d, 2, 0, "NOW PLAYING")
        gamepad(d, 110, 0)
        self.marquee(img, d, 2, 38, 124, ses["name"] if ses else "GAME", font(16), t - 1.2)
        p = clamp(1 - t / GAME_TOAST_SECONDS, 0.0, 1.0)
        w = int(123 * p)
        if w > 0:
            d.rectangle((2, 56, 2 + w, 58), fill=1)

    def page_summary(self, d, img, now):
        ses = self.session
        if not ses:
            return
        t = now - self.page_start
        pill(d, 2, 0, "SESSION END")
        gamepad(d, 110, 0)
        self.marquee(img, d, 2, 25, 124, ses["name"], font(13), t - 1.0)
        dur = fmt_dur((ses["end"] or now) - ses["since"])
        f = fit(d, dur, 74, [24, 22, 20, 18, 16])
        text(d, (3, 49), dur, f)
        avg = ses["gsum"] / ses["n"] if ses["n"] else 0
        text(d, (3, 62), f"AVG GPU {avg:.0f}%", font(9))
        text(d, (82, 38), "PEAK", font(8))
        text(d, (82, 49), f"CPU {ses['pk_c']:.0f}C", font(10))
        text(d, (82, 60), f"GPU {ses['pk_g']:.0f}C", font(10))

    # ---- splash ----
    def _logo(self):
        img = Image.new("1", (W, H), 0)
        d = ImageDraw.Draw(img)
        f = fit(d, "BC-250", 104, [34, 32, 30, 28, 26, 24, 22, 20])
        text(d, (W // 2, 33), "BC-250", f, anchor="ms")
        return img

    def splash(self, d, img, t):
        if self.logo is None:
            self.logo = self._logo()
        p = ease((t - 0.2) / 1.0)
        wr = int(W * p)
        if wr > 0:
            box = ((W - wr) // 2, 0, (W + wr) // 2, H)
            img.paste(self.logo.crop(box), box[:2])
        pl = ease(t / 0.8)
        half = int(60 * pl)                              # top / bottom rules
        d.line((64 - half, 6, 64 + half, 6), fill=1)
        d.line((64 - half, 58, 64 + half, 58), fill=1)
        f = font(9)
        tag = "GAMING MODE"
        shown = tag[:int(clamp((t - 1.1) / 0.7, 0, 1) * len(tag) + 0.999)]
        if shown:
            full = sum(tw(d, c, f) + 2 for c in tag) - 2
            x = (W - full) / 2
            for k, c in enumerate(tag):
                if k < len(shown):
                    text(d, (x, 47), c, f)
                x += tw(d, c, f) + 2
        bp = ease((t - 1.3) / 1.6)
        if t > 1.3:
            d.rounded_rectangle((26, 51, 101, 55), radius=2, outline=1)
            fillw = int(73 * bp)
            if fillw > 0:
                d.rectangle((28, 52, 28 + fillw - 1, 54), fill=1)

    # ---- warning ----
    def danger(self, d, now):
        s = self.s
        inv = int(now * 2) % 2
        bg, fg = (1, 0) if inv else (0, 1)
        d.rectangle((0, 0, W - 1, H - 1), fill=bg)
        d.rectangle((1, 1, W - 2, H - 2), outline=fg)
        d.polygon([(5, 45), (28, 45), (16.5, 19)], outline=fg, width=2)
        text(d, (16, 41), "!", font(14), fill=fg, anchor="ms")
        l1, l2 = CFG["warn_line1"], CFG["warn_line2"]
        longest = max((l1, l2), key=len) or " "
        f = fit(d, longest, 92, [16, 15, 14, 13, 12, 11, 10, 9, 8])
        lh = getattr(f, "size", 14)
        text(d, (34, 30), l1, f, fill=fg)
        text(d, (34, 30 + lh + 2), l2, f, fill=fg)
        fmt = lambda x: "--" if x is None else f"{x:.0f}C"
        line = f"CPU {fmt(s['cpu_t'])}  GPU {fmt(s['gpu_t'])}"
        text(d, (W // 2, 60), line, fit(d, line, 118, [12, 11, 10, 9]), fill=fg, anchor="ms")

    # ---- per frame ----
    def frame(self, now):
        s = self.s
        self.tick += 1
        cpu_l, gpu_l = s["cpu_load"], s["gpu_load"]
        busiest = max(cpu_l, gpu_l)
        rpm = s["fan"]
        step = clamp(5 + rpm / 120, 5, 40) if rpm else 8 + 0.4 * busiest
        self.angle = (self.angle + step) % 360
        self.smooth += (busiest - self.smooth) * 0.06
        for k, v in (("cpu", cpu_l), ("gpu", gpu_l)):
            self.bar[k] += (v - self.bar[k]) * 0.35
            pv, pt = self.peak[k]
            if v >= pv:
                self.peak[k] = (v, now)
            elif now - pt > 2.0:
                self.peak[k] = (max(v, pv - 1.5), pt)
        if busiest < 8:
            if self.idle_since is None:
                self.idle_since = now
        else:
            self.idle_since = None
        self._track_session(now)

        hot = CFG["warn_enabled"] and any(
            t is not None and t > CFG["warn_temp"] for t in (s["cpu_t"], s["gpu_t"]))
        img = Image.new("1", (W, H), 0)
        d = ImageDraw.Draw(img)

        if hot:
            self.danger(d, now)
            final = img
            s["page"] = "warning"
        else:
            self._update_pages(now)
            p = self.page
            s["page"] = p
            if p == "splash":
                self.splash(d, img, now - self.t0)
            elif p == "hud":
                self.page_hud(d, now)
            elif p == "system":
                self.page_system(d, now)
            elif p == "trend":
                self.page_trend(d, now)
            elif p.startswith("custom:"):
                self.page_custom(d, img, p)
            elif p == "toast":
                self.page_toast(d, img, now)
            elif p == "game":
                self.page_game(d, img, now)
            else:
                self.page_summary(d, img, now)
            self.last_img = img
            final = img
            if self.trans_start is not None and self.old_img is not None:
                pr = (now - self.trans_start) / WIPE_SECONDS
                if pr >= 1:
                    self.trans_start = None
                    self.old_img = None
                else:
                    x = int(pr * (W + 4))
                    out = self.old_img.copy()
                    out.paste(img.crop((0, 0, min(x, W), H)), (0, 0))
                    if x < W:
                        ImageDraw.Draw(out).line((x, 0, x, H), fill=1)
                    final = out

        shift_s = CFG["pixel_shift_seconds"]
        if shift_s and shift_s > 0:
            step_i = int((now - self.t0) // shift_s) % 4
            dx, dy = ((0, 0), (1, 0), (1, 1), (0, 1))[step_i]
            if dx or dy:
                shifted = Image.new("1", (W, H), 0)
                shifted.paste(final, (dx, dy))
                final = shifted
        return final

    def dimmed(self, now):
        after = CFG["auto_dim_after"]
        return bool(after and after > 0 and self.idle_since is not None
                    and now - self.idle_since > after)


def screen_wanted(stats):
    if not CFG["screen_on"]:
        return False
    if in_sleep_window(CFG):
        return bool(CFG["wake_for_games"] and stats["game"])
    return True


def main():
    global CFG, LAYOUTS
    stats = new_stats()
    stats["cpu_t"] = hw_num("k10temp", "temp1_input", 1000)
    stats["gpu_t"] = hw_num("amdgpu", "temp1_input", 1000)
    print("font:", FONT_PATH or "Pillow built-in", flush=True)
    threading.Thread(target=sampler, args=(stats,), daemon=True).start()
    dev = make_device()
    ui = UI(stats, time.monotonic())
    contrast = None
    shown = True
    stamp, checked = config_stamp(), time.monotonic()
    frames, mark = 0, time.monotonic()
    while True:
        now = time.monotonic()
        if now - checked >= 1:                         # live settings reload
            checked = now
            st = config_stamp()
            if st != stamp:
                stamp = st
                CFG, LAYOUTS = load_config(), load_layouts()
                print("settings reloaded", flush=True)

        on = screen_wanted(stats)
        if on != shown:
            shown = on
            if on:
                dev.show()
            else:
                dev.hide()
        if not on:
            stats["page"] = "off"
            time.sleep(0.5)
            continue

        dev.display(ui.frame(now))
        want = int(clamp(CFG["dim_brightness"] if ui.dimmed(now) else CFG["brightness"], 0, 255))
        if want != contrast:
            contrast = want
            dev.contrast(want)
        frames += 1
        if time.monotonic() - mark >= 10:
            print(f"fps: {frames / (time.monotonic() - mark):.1f}", flush=True)
            frames, mark = 0, time.monotonic()
        fps = clamp(int(CFG["fps"]), 1, 30)
        time.sleep(max(0, 1 / fps - (time.monotonic() - now)))


if __name__ == "__main__":
    main()
