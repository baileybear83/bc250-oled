#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""
OLED Control: settings and screen designer for the BC-250 OLED.

Writes /var/lib/oled-temps/config/config.json and config/layouts/*.json;
the oled-temps service picks changes up within a second. Live readings for
the preview come from /run/oled-temps/stats.json (demo numbers if the
service isn't running).
"""
import copy
import json
import os
import sys
import time

sys.path.insert(0, os.environ.get("OLED_HOME", "/var/lib/oled-temps"))
import oled_layout as L                                    # noqa: E402

from PIL import Image, ImageDraw                           # noqa: E402
from PySide6.QtCore import Qt, QTimer, QTime, QRect        # noqa: E402
from PySide6.QtGui import QAction, QColor, QImage, QPainter, QPen, QIcon  # noqa: E402
from PySide6.QtWidgets import (                            # noqa: E402
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QFormLayout, QGroupBox,
    QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QMenu, QMessageBox, QPushButton, QSlider, QSpinBox, QTabWidget,
    QTimeEdit, QToolButton, QVBoxLayout, QWidget,
)

W, H = L.W, L.H
SCALE = 5
OLED_COLOURS = {"White": (235, 240, 255), "Yellow": (255, 214, 60),
                "Blue": (90, 170, 255), "Green": (90, 255, 140)}

DEMO = {"cpu_t": 62.0, "gpu_t": 71.0, "cpu_load": 34.0, "gpu_load": 78.0,
        "cpu_ghz": 3.5, "gpu_ghz": 1.8, "ram_used": 7.4, "ram_total": 16.0,
        "fan": 1450, "ssd_t": 41.0, "gpu_w": 96.0, "uptime": "3h12m",
        "game": None, "page": "",
        "hist": [(55 + i % 10, 64 + (i * 3) % 14) for i in range(56)]}

PAGE_STATUS = {"splash": "Boot splash", "toast": "Game starting banner",
               "game": "Game screen", "summary": "Game session summary",
               "warning": "Temperature warning", "off": "Screen off"}

TYPE_NAMES = {"text": "Text", "value": "Live value", "bar": "Bar", "pill": "Tag",
              "face": "Face", "fan": "Fan", "graph": "Temp graph", "line": "Line",
              "rect": "Box"}
PROP_ORDER = ["text", "field", "prefix", "suffix", "decimals", "size", "align", "x", "y",
              "x2", "y2", "w", "h", "r", "max", "style", "filled", "dotted"]
PROP_LABELS = {"text": "Text", "field": "Shows", "prefix": "Before", "suffix": "After",
               "decimals": "Decimals", "size": "Font size", "align": "Align",
               "x": "X", "y": "Y", "x2": "End X", "y2": "End Y", "w": "Width",
               "h": "Height", "r": "Radius", "max": "Full at", "style": "Style",
               "filled": "Filled", "dotted": "Dotted"}
INT_RANGES = {"x": (-30, 157), "y": (-30, 94), "x2": (-30, 157), "y2": (-30, 94),
              "size": (6, 64), "w": (1, 128), "h": (1, 64), "r": (2, 30),
              "max": (1, 10000), "decimals": (0, 3)}


def read_live():
    try:
        if time.time() - os.stat(L.STATS_FILE).st_mtime < 5:
            with open(L.STATS_FILE) as f:
                return json.load(f), True
    except (OSError, ValueError):
        pass
    return copy.deepcopy(DEMO), False


def describe(e):
    k = e.get("type")
    name = TYPE_NAMES.get(k, k)
    if k in ("text", "pill"):
        return f'{name}: "{e.get("text", "")}"'
    if k in ("value", "bar", "graph"):
        return f'{name}: {L.FIELDS.get(e.get("field"), (e.get("field"),))[0]}'
    return name


class Canvas(QWidget):
    """Pixel-accurate 128x64 preview you can click and drag elements on."""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.drag = None
        self.setFixedSize(W * SCALE + 2, H * SCALE + 2)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.CrossCursor)

    def paintEvent(self, ev):
        img, box = self.win.render_preview()
        r, g, b = OLED_COLOURS[self.win.colour.currentText()]
        rgb = Image.new("RGB", (W, H), (0, 0, 0))
        rgb.paste((r, g, b), mask=img.convert("L"))
        data = rgb.tobytes()
        qi = QImage(data, W, H, W * 3, QImage.Format_RGB888)
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(60, 60, 60))
        p.drawImage(QRect(1, 1, W * SCALE, H * SCALE), qi)
        if box:
            pen = QPen(QColor(255, 80, 200))
            pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            x0, y0, x1, y1 = box
            p.drawRect(int(1 + x0 * SCALE - 1), int(1 + y0 * SCALE - 1),
                       int((x1 - x0 + 1) * SCALE + 1), int((y1 - y0 + 1) * SCALE + 1))
        p.end()

    def _px(self, ev):
        pt = ev.position().toPoint()
        return (pt.x() - 1) // SCALE, (pt.y() - 1) // SCALE

    def mousePressEvent(self, ev):
        self.setFocus()
        px, py = self._px(ev)
        idx = self.win.hit(px, py)
        self.win.select_element(idx)
        self.drag = (px, py) if idx is not None else None

    def mouseMoveEvent(self, ev):
        if self.drag is None:
            return
        px, py = self._px(ev)
        dx, dy = px - self.drag[0], py - self.drag[1]
        if dx or dy:
            self.win.move_selected(dx, dy)
            self.drag = (px, py)

    def mouseReleaseEvent(self, ev):
        self.drag = None

    def keyPressEvent(self, ev):
        step = 5 if ev.modifiers() & Qt.ShiftModifier else 1
        moves = {Qt.Key_Left: (-step, 0), Qt.Key_Right: (step, 0),
                 Qt.Key_Up: (0, -step), Qt.Key_Down: (0, step)}
        if ev.key() in moves:
            self.win.move_selected(*moves[ev.key()])
        elif ev.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.win.remove_element()
        else:
            super().keyPressEvent(ev)


class Main(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("OLED Control")
        self.setWindowIcon(QIcon.fromTheme("video-display"))
        self.cfg = L.load_config()
        self.layouts = L.load_layouts()
        self.stats, self.online = read_live()
        self.tick, self.angle = 0, 0.0
        self.cur = None          # slug of layout being edited
        self.sel = None          # index of selected element
        self.props = {}

        self.save_timer = QTimer(self, singleShot=True, interval=300)
        self.save_timer.timeout.connect(self.save_config)
        self.lay_timer = QTimer(self, singleShot=True, interval=300)
        self.lay_timer.timeout.connect(self.save_layout)

        tabs = QTabWidget()
        tabs.addTab(self.build_screens(), "Screens")
        tabs.addTab(self.build_display(), "Display")
        tabs.addTab(self.build_warnings(), "Warnings")
        tabs.addTab(self.build_editor(), "Layouts")
        self.setCentralWidget(tabs)

        self.refresh_layout_combo()
        self.anim = QTimer(self, interval=100)
        self.anim.timeout.connect(self.animate)
        self.anim.start()
        self.update_status()

    # ------------------------------ settings ------------------------------
    def set_cfg(self, key, value):
        self.cfg[key] = value
        self.save_timer.start()

    def save_config(self):
        try:
            L.save_json(L.CONF_FILE, self.cfg)
        except OSError as e:
            self.statusBar().showMessage(f"Couldn't save settings: {e}. Re-run install.sh.")

    def chk(self, label, key):
        w = QCheckBox(label)
        w.setChecked(bool(self.cfg[key]))
        w.toggled.connect(lambda v: self.set_cfg(key, v))
        return w

    def spin(self, key, lo, hi, suffix="", special=None):
        w = QSpinBox()
        w.setRange(lo, hi)
        w.setSuffix(suffix)
        if special:
            w.setSpecialValueText(special)
        w.setValue(int(self.cfg[key]))
        w.valueChanged.connect(lambda v: self.set_cfg(key, v))
        return w

    def slider(self, key):
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        s = QSlider(Qt.Horizontal)
        s.setRange(0, 255)
        s.setValue(int(self.cfg[key]))
        lab = QLabel()
        lab.setMinimumWidth(40)
        show = lambda v: lab.setText(f"{round(v / 2.55)}%")
        show(s.value())
        s.valueChanged.connect(lambda v: (show(v), self.set_cfg(key, v)))
        h.addWidget(s)
        h.addWidget(lab)
        return row

    def timeedit(self, key):
        w = QTimeEdit()
        w.setDisplayFormat("HH:mm")
        w.setTime(QTime.fromString(self.cfg[key], "HH:mm"))
        w.timeChanged.connect(lambda t: self.set_cfg(key, t.toString("HH:mm")))
        return w

    def lineedit(self, key, maxlen=14):
        w = QLineEdit(self.cfg[key])
        w.setMaxLength(maxlen)
        w.textEdited.connect(lambda t: self.set_cfg(key, t))
        return w

    # ------------------------------ Screens tab ------------------------------
    def build_screens(self):
        page = QWidget()
        v = QVBoxLayout(page)
        self.status = QLabel()
        self.status.setStyleSheet("font-weight: bold;")
        v.addWidget(self.status)

        box = QGroupBox("Screens to show (tick, and drag to reorder)")
        bv = QVBoxLayout(box)
        self.pages_list = QListWidget()
        self.pages_list.setDragDropMode(QAbstractItemView.InternalMove)
        self.pages_list.itemChanged.connect(lambda *_: QTimer.singleShot(0, self.sync_pages))
        m = self.pages_list.model()
        for sig in (m.rowsMoved, m.rowsInserted, m.rowsRemoved):
            sig.connect(lambda *_: QTimer.singleShot(0, self.sync_pages))
        self.pages_list.currentRowChanged.connect(self.page_selected)
        bv.addWidget(self.pages_list)
        row = QHBoxLayout()
        row.addWidget(QLabel("Show selected screen for"))
        self.secs = QSpinBox()
        self.secs.setRange(1, 600)
        self.secs.setSuffix(" s")
        self.secs.valueChanged.connect(self.secs_changed)
        row.addWidget(self.secs)
        row.addStretch()
        bv.addLayout(row)
        v.addWidget(box)

        f = QFormLayout()
        self.pin = QComboBox()
        self.pin.currentIndexChanged.connect(self.pin_changed)
        f.addRow("Mode", self.pin)
        f.addRow(self.chk("Rotate through the ticked screens", "auto_cycle"))
        f.addRow(self.chk("Switch to the game screen while a game is running", "game_page"))
        f.addRow(self.chk("Show the boot splash", "show_splash"))
        v.addLayout(f)
        self.refresh_pages()
        return page

    def all_page_ids(self):
        ids = list(L.BUILTIN_PAGES) + [f"custom:{k}" for k in self.layouts]
        return [i for i in ids if L.page_name(i, self.layouts)]

    def refresh_pages(self):
        """Rebuild the screens list and the mode menu from settings + layouts."""
        known = {p["id"]: p for p in self.cfg["pages"] if isinstance(p, dict) and "id" in p}
        pages = [known[i] for i in known if L.page_name(i, self.layouts)]
        for pid in self.all_page_ids():
            if pid not in known:
                pages.append({"id": pid, "enabled": pid.startswith("custom:"), "seconds": 8})
        self.cfg["pages"] = pages
        self.pages_list.blockSignals(True)
        self.pages_list.model().blockSignals(True)
        self.pages_list.clear()
        for p in pages:
            it = QListWidgetItem(self.page_label(p))
            it.setData(Qt.UserRole, p["id"])
            it.setData(Qt.UserRole + 1, int(p.get("seconds", 8)))
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsDragEnabled)
            it.setCheckState(Qt.Checked if p.get("enabled", True) else Qt.Unchecked)
            self.pages_list.addItem(it)
        self.pages_list.model().blockSignals(False)
        self.pages_list.blockSignals(False)
        self.pages_list.reset()

        self.pin.blockSignals(True)
        self.pin.clear()
        self.pin.addItem("Rotate through screens", "")
        for pid in self.all_page_ids():
            self.pin.addItem(f"Only show: {L.page_name(pid, self.layouts)}", pid)
        i = self.pin.findData(self.cfg.get("pin", ""))
        self.pin.setCurrentIndex(max(0, i))
        if i < 0:
            self.cfg["pin"] = ""
        self.pin.blockSignals(False)
        if hasattr(self, "show_btn"):
            self.update_show_btn()

    def page_label(self, p):
        return f'{L.page_name(p["id"], self.layouts)}   ·   {int(p.get("seconds", 8))} s'

    def sync_pages(self):
        pages = []
        for i in range(self.pages_list.count()):
            it = self.pages_list.item(i)
            pid = it.data(Qt.UserRole)
            if pid is None:
                continue
            pages.append({"id": pid, "enabled": it.checkState() == Qt.Checked,
                          "seconds": int(it.data(Qt.UserRole + 1) or 8)})
        if pages:
            self.cfg["pages"] = pages
            self.save_timer.start()

    def page_selected(self, row):
        it = self.pages_list.item(row)
        self.secs.blockSignals(True)
        self.secs.setEnabled(it is not None)
        if it:
            self.secs.setValue(int(it.data(Qt.UserRole + 1) or 8))
        self.secs.blockSignals(False)

    def secs_changed(self, v):
        it = self.pages_list.currentItem()
        if not it:
            return
        it.setData(Qt.UserRole + 1, v)
        self.pages_list.blockSignals(True)
        it.setText(self.page_label({"id": it.data(Qt.UserRole), "seconds": v}))
        self.pages_list.blockSignals(False)
        self.sync_pages()

    def pin_changed(self, i):
        self.set_cfg("pin", self.pin.itemData(i) or "")
        self.update_show_btn()

    # ------------------------------ Display tab ------------------------------
    def build_display(self):
        page = QWidget()
        f = QFormLayout(page)
        f.addRow(self.chk("Screen on", "screen_on"))
        f.addRow("Brightness", self.slider("brightness"))
        f.addRow("Dim when idle after",
                 self.spin("auto_dim_after", 0, 7200, " s", special="Never"))
        f.addRow("Dimmed brightness", self.slider("dim_brightness"))
        f.addRow(QLabel(""))
        f.addRow(self.chk("Turn the screen off at night", "sleep_enabled"))
        f.addRow("Off from", self.timeedit("sleep_start"))
        f.addRow("Back on at", self.timeedit("sleep_end"))
        f.addRow(self.chk("Wake up anyway while a game is running", "wake_for_games"))
        f.addRow(QLabel(""))
        f.addRow("Burn-in pixel shift every",
                 self.spin("pixel_shift_seconds", 0, 3600, " s", special="Off"))
        f.addRow("Frame rate", self.spin("fps", 1, 30, " fps"))
        return page

    # ------------------------------ Warnings tab ------------------------------
    def build_warnings(self):
        page = QWidget()
        f = QFormLayout(page)
        f.addRow(self.chk("Flash a full-screen warning when it gets too hot", "warn_enabled"))
        f.addRow("Warn above", self.spin("warn_temp", 50, 110, " °C"))
        f.addRow("Blink the CPU/GPU tag above", self.spin("pre_warn", 40, 110, " °C"))
        f.addRow("Warning line 1", self.lineedit("warn_line1"))
        f.addRow("Warning line 2", self.lineedit("warn_line2"))
        f.addRow(QLabel(""))
        f.addRow(QLabel("Face mood changes at these load levels:"))
        lv = self.cfg["face_levels"]
        self.face_spins = []
        for label, val in zip(("Neutral → happy", "Happy → straining",
                               "Straining → panic"), lv):
            s = QSpinBox()
            s.setRange(1, 100)
            s.setSuffix(" %")
            s.setValue(int(val))
            s.valueChanged.connect(self.face_changed)
            self.face_spins.append(s)
            f.addRow(label, s)
        f.addRow(QLabel(""))
        f.addRow("Count non-Steam games when GPU is above",
                 self.spin("game_detect_gpu", 10, 100, " %"))
        return page

    def face_changed(self):
        self.set_cfg("face_levels", sorted(s.value() for s in self.face_spins))

    # ------------------------------ Layouts tab ------------------------------
    def build_editor(self):
        page = QWidget()
        v = QVBoxLayout(page)

        top = QHBoxLayout()
        self.lay_combo = QComboBox()
        self.lay_combo.setMinimumWidth(180)
        self.lay_combo.currentIndexChanged.connect(self.layout_chosen)
        top.addWidget(QLabel("Screen"))
        top.addWidget(self.lay_combo)
        for label, fn in (("New", self.new_layout), ("Duplicate", self.dup_layout),
                          ("Rename", self.rename_layout), ("Delete", self.del_layout)):
            b = QPushButton(label)
            b.clicked.connect(fn)
            top.addWidget(b)
        top.addStretch()
        self.show_btn = QPushButton("Show on OLED now")
        self.show_btn.setCheckable(True)
        self.show_btn.toggled.connect(self.show_toggled)
        top.addWidget(self.show_btn)
        v.addLayout(top)

        mid = QHBoxLayout()
        left = QVBoxLayout()
        self.canvas = Canvas(self)
        left.addWidget(self.canvas)
        hint = QHBoxLayout()
        hint.addWidget(QLabel("Drag to move · arrow keys nudge (Shift = 5 px) · "
                              "preview uses live readings"))
        hint.addStretch()
        hint.addWidget(QLabel("Screen colour"))
        self.colour = QComboBox()
        self.colour.addItems(list(OLED_COLOURS))
        self.colour.currentIndexChanged.connect(lambda *_: self.canvas.update())
        hint.addWidget(self.colour)
        left.addLayout(hint)
        left.addStretch()
        mid.addLayout(left)

        right = QVBoxLayout()
        self.el_list = QListWidget()
        self.el_list.setMinimumWidth(240)
        self.el_list.currentRowChanged.connect(self.element_row)
        right.addWidget(self.el_list, 1)
        btns = QHBoxLayout()
        add = QToolButton()
        add.setText("Add ▾")
        add.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(add)
        for k, name in TYPE_NAMES.items():
            act = QAction(name, menu)
            act.triggered.connect(lambda _=False, k=k: self.add_element(k))
            menu.addAction(act)
        add.setMenu(menu)
        btns.addWidget(add)
        for label, fn in (("Remove", self.remove_element), ("Up", lambda: self.reorder(-1)),
                          ("Down", lambda: self.reorder(1))):
            b = QPushButton(label)
            b.clicked.connect(fn)
            btns.addWidget(b)
        right.addLayout(btns)
        self.prop_box = QGroupBox("Element")
        self.form = QFormLayout(self.prop_box)
        right.addWidget(self.prop_box, 1)
        mid.addLayout(right, 1)
        v.addLayout(mid, 1)
        self.editor_widgets = [self.canvas, self.el_list, add, self.prop_box, self.show_btn]
        return page

    def current_layout(self):
        return self.layouts.get(self.cur) if self.cur else None

    def refresh_layout_combo(self, select=None):
        self.lay_combo.blockSignals(True)
        self.lay_combo.clear()
        for slug, lay in self.layouts.items():
            self.lay_combo.addItem(lay.get("name", slug), slug)
        self.lay_combo.blockSignals(False)
        i = self.lay_combo.findData(select or self.cur)
        if i < 0 and self.lay_combo.count():
            i = 0
        if i >= 0:
            self.lay_combo.setCurrentIndex(i)
        self.layout_chosen(self.lay_combo.currentIndex())

    def layout_chosen(self, i):
        self.cur = self.lay_combo.itemData(i) if i >= 0 else None
        for w in self.editor_widgets:
            w.setEnabled(self.cur is not None)
        self.sel = None
        self.refresh_elements()
        self.update_show_btn()

    def refresh_elements(self, keep=None):
        self.el_list.blockSignals(True)
        self.el_list.clear()
        lay = self.current_layout()
        if lay:
            for e in lay["elements"]:
                self.el_list.addItem(describe(e))
        self.el_list.blockSignals(False)
        if keep is not None and lay and 0 <= keep < len(lay["elements"]):
            self.el_list.setCurrentRow(keep)
        else:
            self.select_element(None)

    def unique_slug(self, name):
        base = L.slugify(name)
        slug, n = base, 2
        while slug in self.layouts:
            slug, n = f"{base}-{n}", n + 1
        return slug

    def add_layout(self, lay):
        slug = self.unique_slug(lay["name"])
        self.layouts[slug] = lay
        self.cur = slug
        self.save_layout()
        self.refresh_pages()
        self.sync_pages()
        self.refresh_layout_combo(select=slug)

    def new_layout(self):
        name, ok = QInputDialog.getText(self, "New screen", "Name:")
        if not ok or not name.strip():
            return
        start, ok = QInputDialog.getItem(
            self, "New screen", "Start from:",
            ["CPU/GPU starter (like the HUD)", "Blank"], 0, False)
        if not ok:
            return
        lay = copy.deepcopy(L.STARTER_LAYOUT) if start.startswith("CPU") else {"elements": []}
        lay["name"] = name.strip()
        self.add_layout(lay)

    def dup_layout(self):
        lay = self.current_layout()
        if lay:
            new = copy.deepcopy(lay)
            new["name"] = lay.get("name", "Screen") + " copy"
            self.add_layout(new)

    def rename_layout(self):
        lay = self.current_layout()
        if not lay:
            return
        name, ok = QInputDialog.getText(self, "Rename screen", "Name:",
                                        text=lay.get("name", ""))
        if ok and name.strip():
            lay["name"] = name.strip()
            self.save_layout()
            self.refresh_pages()
            self.refresh_layout_combo()

    def del_layout(self):
        lay = self.current_layout()
        if not lay:
            return
        if QMessageBox.question(self, "Delete screen",
                                f'Delete "{lay.get("name", self.cur)}"?') != QMessageBox.Yes:
            return
        try:
            os.remove(os.path.join(L.LAYOUT_DIR, self.cur + ".json"))
        except OSError as e:
            self.statusBar().showMessage(f"Couldn't delete: {e}")
            return
        if self.cfg.get("pin") == f"custom:{self.cur}":
            self.cfg["pin"] = ""
        del self.layouts[self.cur]
        self.cur = None
        self.refresh_pages()
        self.sync_pages()
        self.save_config()
        self.refresh_layout_combo()

    def save_layout(self):
        lay = self.current_layout()
        if not lay:
            return
        try:
            L.save_json(os.path.join(L.LAYOUT_DIR, self.cur + ".json"), lay)
        except OSError as e:
            self.statusBar().showMessage(f"Couldn't save screen: {e}. Re-run install.sh.")

    def layout_changed(self):
        self.lay_timer.start()
        self.canvas.update()

    def update_show_btn(self):
        self.show_btn.blockSignals(True)
        self.show_btn.setChecked(bool(self.cur) and self.cfg.get("pin") == f"custom:{self.cur}")
        self.show_btn.blockSignals(False)

    def show_toggled(self, on):
        pid = f"custom:{self.cur}" if on and self.cur else ""
        self.set_cfg("pin", pid)
        self.pin.blockSignals(True)
        self.pin.setCurrentIndex(max(0, self.pin.findData(pid)))
        self.pin.blockSignals(False)

    # ---- elements ----
    def element_row(self, row):
        self.select_element(row if row >= 0 else None, from_list=True)

    def select_element(self, idx, from_list=False):
        lay = self.current_layout()
        if not lay or idx is None or idx >= len(lay["elements"]):
            idx = None
        self.sel = idx
        if not from_list:
            self.el_list.blockSignals(True)
            self.el_list.setCurrentRow(-1 if idx is None else idx)
            self.el_list.blockSignals(False)
        self.build_props()
        self.canvas.update()

    def hit(self, px, py):
        lay = self.current_layout()
        if not lay:
            return None
        d = ImageDraw.Draw(Image.new("1", (W, H)))
        for i in range(len(lay["elements"]) - 1, -1, -1):
            try:
                x0, y0, x1, y1 = L.element_bbox(lay["elements"][i], self.stats, d)
            except Exception:
                continue
            if x0 - 1 <= px <= x1 + 1 and y0 - 1 <= py <= y1 + 1:
                return i
        return None

    def selected(self):
        lay = self.current_layout()
        if lay and self.sel is not None and self.sel < len(lay["elements"]):
            return lay["elements"][self.sel]
        return None

    def move_selected(self, dx, dy):
        e = self.selected()
        if not e:
            return
        e["x"] = L._i(e, "x") + dx
        e["y"] = L._i(e, "y") + dy
        if e["type"] == "line":
            e["x2"] = L._i(e, "x2") + dx
            e["y2"] = L._i(e, "y2") + dy
        for k in ("x", "y", "x2", "y2"):
            w = self.props.get(k)
            if w is not None:
                w.blockSignals(True)
                w.setValue(e[k])
                w.blockSignals(False)
        self.layout_changed()

    def add_element(self, kind):
        lay = self.current_layout()
        if not lay:
            return
        lay["elements"].append(L.new_element(kind))
        self.refresh_elements(keep=len(lay["elements"]) - 1)
        self.layout_changed()

    def remove_element(self):
        lay = self.current_layout()
        if lay and self.sel is not None:
            del lay["elements"][self.sel]
            self.refresh_elements(keep=min(self.sel, len(lay["elements"]) - 1))
            self.layout_changed()

    def reorder(self, step):
        lay = self.current_layout()
        if not lay or self.sel is None:
            return
        j = self.sel + step
        els = lay["elements"]
        if 0 <= j < len(els):
            els[self.sel], els[j] = els[j], els[self.sel]
            self.refresh_elements(keep=j)
            self.layout_changed()

    def build_props(self):
        while self.form.rowCount():
            self.form.removeRow(0)
        self.props = {}
        e = self.selected()
        if not e:
            self.prop_box.setTitle("Element")
            self.form.addRow(QLabel("Click something on the preview,\n"
                                    "or use Add to place a new element."))
            return
        self.prop_box.setTitle(TYPE_NAMES.get(e["type"], e["type"]))
        for key in PROP_ORDER:
            if key not in e:
                continue
            val = e[key]
            if key == "field":
                w = QComboBox()
                opts = (L.GRAPH_FIELDS if e["type"] == "graph" else
                        L.NUM_FIELDS if e["type"] == "bar" else list(L.FIELDS))
                for k in opts:
                    w.addItem(L.FIELDS[k][0], k)
                w.setCurrentIndex(max(0, w.findData(val)))
                w.currentIndexChanged.connect(
                    lambda i, w=w: self.field_changed(w.itemData(i)))
            elif key in ("align", "style"):
                w = QComboBox()
                items = ["left", "center", "right"] if key == "align" else ["segments", "solid"]
                w.addItems(items)
                w.setCurrentIndex(max(0, w.findText(str(val))))
                w.currentTextChanged.connect(lambda t, k=key: self.prop_changed(k, t))
            elif isinstance(val, bool):
                w = QCheckBox()
                w.setChecked(val)
                w.toggled.connect(lambda v, k=key: self.prop_changed(k, v))
            elif key in INT_RANGES:
                w = QSpinBox()
                w.setRange(*INT_RANGES[key])
                w.setValue(L._i(e, key))
                w.valueChanged.connect(lambda v, k=key: self.prop_changed(k, v))
            else:
                w = QLineEdit(str(val))
                w.textEdited.connect(lambda t, k=key: self.prop_changed(k, t))
            self.props[key] = w
            self.form.addRow(PROP_LABELS.get(key, key), w)

    def prop_changed(self, key, value):
        e = self.selected()
        if not e:
            return
        e[key] = value
        if key in ("text",):
            it = self.el_list.item(self.sel)
            if it:
                it.setText(describe(e))
        self.layout_changed()

    def field_changed(self, new):
        e = self.selected()
        if not e or not new:
            return
        old = e.get("field")
        e["field"] = new
        if e["type"] == "value" and old in L.FIELDS:
            _, odec, osuf = L.FIELDS[old]
            _, ndec, nsuf = L.FIELDS[new]
            if e.get("suffix") == osuf:
                e["suffix"] = nsuf
            if e.get("decimals") == odec:
                e["decimals"] = ndec
        it = self.el_list.item(self.sel)
        if it:
            it.setText(describe(e))
        self.layout_changed()
        QTimer.singleShot(0, self.build_props)    # refresh suffix/decimals boxes

    # ------------------------------ preview + status ------------------------------
    def render_preview(self):
        img = Image.new("1", (W, H), 0)
        d = ImageDraw.Draw(img)
        lay = self.current_layout()
        box = None
        if lay:
            busiest = max(self.stats.get("cpu_load") or 0, self.stats.get("gpu_load") or 0)
            ctx = {"tick": self.tick, "angle": self.angle, "smooth": busiest,
                   "warn_temp": self.cfg["warn_temp"], "face_levels": self.cfg["face_levels"]}
            L.render_layout(lay, self.stats, ctx, img, d)
            e = self.selected()
            if e:
                try:
                    box = L.element_bbox(e, self.stats, d)
                except Exception:
                    box = None
        return img, box

    def animate(self):
        self.tick += 1
        busiest = max(self.stats.get("cpu_load") or 0, self.stats.get("gpu_load") or 0)
        self.angle = (self.angle + 8 + 0.4 * busiest) % 360
        if self.tick % 10 == 0:
            self.stats, self.online = read_live()
            self.update_status()
        self.canvas.update()

    def update_status(self):
        if not self.online:
            self.status.setText("The oled-temps service isn't running "
                                "(preview is using demo numbers).")
            return
        p = self.stats.get("page") or ""
        name = PAGE_STATUS.get(p) or L.page_name(p, self.layouts) or p
        t = self.stats.get("cpu_t"), self.stats.get("gpu_t")
        temps = "  ·  ".join(f"{lab} {v:.0f}°C" for lab, v in zip(("CPU", "GPU"), t)
                             if isinstance(v, (int, float)))
        self.status.setText(f"OLED is showing: {name}      {temps}")


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("OLED Control")
    app.setDesktopFileName("oled-control")
    app.setStyle("Fusion")
    win = Main()
    win.resize(980, 600)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
