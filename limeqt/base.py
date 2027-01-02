"""Foundation of the Lime Align interface: themes, shared elements, a page with panels."""
from __future__ import annotations

import math
import os
import re
import sys
import time

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets as W
from PySide6.QtCore import Qt

from . import icons

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSION = "1.0 beta 21"
AUTHOR = "SubstituteCrane"
REPO = "https://github.com/SubstituteCrane/LimeAlign"
BEER = ""                       # donation page; while it is empty there is no button
APP = "Lime Align"
# Palettes: the same names, dark is the default. ACC is the accent for text and lines, LIME fills the main button, PLOT is the background of charts,
# GRID is the grid of charts (drawn at a quarter of its strength), RAISE marks what is chosen, FAINT is for secondary lines and signs, AIM is the target curve
THEMES = {
    "dark": dict(BG="#0f1311", BAR="#151a17", PANEL="#151a17", PLOT="#0f1311", FIELD="#0b0e0c", LINE="#2a322d", GRID="#78867d", BTN="#1b221e", RAISE="#1f2722", ALT="#111613", HOVER="#6f7b73", FAINT="#55605a",
                 OFF="#59645d", FG="#e9eee9", MUTED="#9aa69e", LIME="#a6dc4c", LIME2="#bbec66", ACC="#a6dc4c", SEL="#22301b", SEG="#1f2722", SEGL="#6f7b73",
                 TIPBG="#28302b", TIPC="rgba(15,19,17,232)", SCROLL="#39433d", GOOD="#8fd6a4", BAD="#ff8a8a", WARN="#f5b95a", AIM="#d9c06a", MAIN="#ffffff", CROSS="#aab4ae",
                 CURVES=("#5aa9ff", "#f5a04a", "#7ee2a0", "#d68cff", "#ff8a8a", "#f5e06a", "#4fd8d8", "#ff7ac0"),
                 HEAT=((15, 19, 17), (20, 58, 64), (28, 106, 102), (63, 184, 163), (217, 245, 106), (255, 255, 255))),
    "light": dict(BG="#f4f6f1", BAR="#ffffff", PANEL="#ffffff", PLOT="#f4f6f1", FIELD="#ffffff", LINE="#d3dacf", GRID="#8a9a84", BTN="#fbfcf9", RAISE="#e6ebe1", ALT="#f1f4ed", HOVER="#8a958d", FAINT="#a9b3ab",
                  OFF="#a3ada5", FG="#18201b", MUTED="#545f58", LIME="#a6dc4c", LIME2="#97cf3b", ACC="#47750e", SEL="#dcedc4", SEG="#e6ebe1", SEGL="#8a958d",
                  TIPBG="#ffffff", TIPC="rgba(255,255,255,240)", SCROLL="#bcc6bd", GOOD="#1b7f43", BAD="#b83232", WARN="#8a5200", AIM="#8a6d00", MAIN="#18201b", CROSS="#545f58",
                  CURVES=("#1769c2", "#b85800", "#1f8a4c", "#8a3fc4", "#cc3b3b", "#8f7400", "#0b8080", "#c22f82"),
                  HEAT=((255, 255, 255), (222, 239, 236), (150, 208, 198), (52, 150, 140), (20, 84, 96), (12, 26, 46))),
}
THEME = "dark"
globals().update(THEMES[THEME])
LANG = "ru"
IMG = os.path.join(HERE, "assets").replace(os.sep, "/")


# One size everywhere. Sizes in points were chosen at 96 dots per inch, as in Windows and Linux. macOS counts 72, and the same points come out a quarter smaller than the fields and gaps around them
PT = 96 / 72 if sys.platform == "darwin" else 1.0
MONO = {"win32": "Consolas", "darwin": "Menlo"}.get(sys.platform, "'DejaVu Sans Mono', monospace")      # even figures: logs and hints on charts


def t(ru, en):
    return en if LANG == "en" else ru


def pts(n):
    """Size of a font in points for this system."""
    return n * PT


def css(text):
    """The same for a style or rich text: every "10pt" in it."""
    return text if PT == 1 else re.sub(r"(?<![\w.#])(\d+(?:\.\d+)?)pt\b", lambda m: f"{float(m.group(1)) * PT:.2f}pt", text)


def app_font():
    """The font of the interface. A name the system does not have must not be asked for: macOS then searches all its fonts and the program starts slower."""
    D = QtGui.QFontDatabase; name = "Segoe UI" if sys.platform == "win32" else "Inter" if sys.platform != "darwin" and D.hasFamily("Inter") else ""
    f = QtGui.QFont(name) if name else D.systemFont(D.SystemFont.GeneralFont); f.setPointSizeF(pts(10)); return f


def qss():
    ic = f"{IMG}/{THEME}"
    return css(f"""
* {{ font-size: 10pt; }}
QMainWindow, QDialog, QWidget#page {{ background: {BG}; }}
QWidget {{ color: {FG}; }}
QToolTip {{ background: {TIPBG}; color: {FG}; border: 1px solid {LINE}; padding: 6px; }}
QWidget#rail {{ background: {BAR}; border-right: 1px solid {LINE}; }}
QWidget#bar {{ background: {BG}; border-bottom: 1px solid {LINE}; }}
QWidget#foot {{ background: {BAR}; border-top: 1px solid {LINE}; }}
QFrame#hr {{ background: {LINE}; border: none; max-height: 1px; min-height: 1px; }}
QFrame#vr {{ background: {LINE}; border: none; max-width: 1px; min-width: 1px; }}
QLabel#brand {{ font-size: 13pt; font-weight: 700; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#small {{ color: {MUTED}; font-size: 9pt; }}
QLabel#h1 {{ font-size: 16pt; font-weight: 700; }}
QLabel#sub {{ color: {MUTED}; font-size: 11pt; }}
QLabel#h {{ font-size: 11pt; font-weight: 600; }}
QLabel#big2 {{ font-size: 13pt; font-weight: 700; }}
QLabel#big {{ font-size: 20pt; font-weight: 600; }}
QLabel#word {{ color: {MUTED}; font-size: 12pt; }}
QPushButton#tok {{ background: transparent; border: none; border-bottom: 2px solid {FAINT}; border-radius: 0; padding: 1px 3px 2px 3px; font-size: 12pt; font-weight: 600; min-height: 22px; }}
QPushButton#tok:hover, QPushButton#tok:focus {{ border-bottom-color: {ACC}; background: {RAISE}; }}
QToolButton#link {{ background: transparent; border: none; border-radius: 8px; color: {MUTED}; padding: 7px 10px 7px 14px; text-align: left; }}
QToolButton#link:hover {{ color: {FG}; }}
QToolButton#link:checked {{ background: {RAISE}; color: {FG}; font-weight: 600; }}
QFrame#card {{ background: {PANEL}; border-radius: 8px; }}
QFrame#plain {{ background: transparent; border: none; }}
QFrame#opt {{ background: transparent; border: 1px solid {LINE}; border-radius: 8px; }}
QFrame#opt[on="true"] {{ background: {RAISE}; border-color: {HOVER}; }}
QRadioButton#strong {{ font-weight: 600; }}
QDockWidget {{ color: {FG}; font-weight: 600; }}
QDockWidget::title {{ background: {PANEL}; padding: 8px 10px; border-top-left-radius: 8px; border-top-right-radius: 8px; }}
QWidget#dock {{ background: {PANEL}; border-bottom-left-radius: 8px; border-bottom-right-radius: 8px; }}
QMainWindow::separator {{ background: {BG}; width: 8px; height: 8px; }}
QMainWindow::separator:hover {{ background: {LINE}; }}
QPushButton, QComboBox, QDoubleSpinBox, QSpinBox, QLineEdit {{ background: {FIELD}; border: 1px solid {LINE}; border-radius: 6px; padding: 5px 9px; min-height: 18px; }}
QPushButton {{ background: {BTN}; }}
QPushButton:hover, QComboBox:hover, QDoubleSpinBox:hover, QSpinBox:hover {{ border-color: {HOVER}; }}
QPushButton:focus, QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus, QLineEdit:focus {{ border-color: {ACC}; }}
QPushButton:disabled, QComboBox:disabled, QDoubleSpinBox:disabled {{ color: {OFF}; }}
QPushButton::menu-indicator {{ image: url("{ic}-down.svg"); width: 12px; height: 12px; subcontrol-position: right center; right: 7px; }}
QPushButton#menu {{ padding-right: 24px; }}
QPushButton#go {{ background: {LIME}; color: #14200a; border: 1px solid {LIME}; font-weight: 700; padding: 9px 16px; }}
QPushButton#go:hover {{ background: {LIME2}; border-color: {LIME2}; }}
QPushButton#go:focus {{ border-color: {FG}; }}
QPushButton#go:disabled {{ background: {RAISE}; color: {OFF}; border-color: {LINE}; }}
QPushButton#act {{ font-weight: 600; padding: 9px 14px; }}
QPushButton#flat {{ background: transparent; border-color: transparent; color: {FG}; padding: 5px 9px; }}
QPushButton#flat:hover {{ background: {RAISE}; }}
QPushButton#flat:focus {{ border-color: {ACC}; }}
QPushButton#flat::menu-indicator {{ image: none; width: 0; }}
QToolButton#mini {{ background: transparent; border: none; border-radius: 4px; padding: 4px; }}
QToolButton#mini:hover {{ background: {RAISE}; }}
QPushButton#quiet {{ background: transparent; border: none; color: {MUTED}; }}
QPushButton#quiet:hover {{ color: {FG}; }}
QPushButton#pj {{ background: transparent; border: none; font-weight: 600; padding-left: 2px; padding-right: 24px; }}
QPushButton#tog {{ background: transparent; color: {MUTED}; }}
QPushButton#tog:checked {{ background: {SEG}; color: {FG}; border-color: {SEGL}; }}
QPushButton#chip {{ background: transparent; padding: 5px 10px; font-weight: 600; }}
QPushButton#chip:checked {{ background: {RAISE}; border-color: {HOVER}; }}
QWidget#segs {{ background: {FIELD}; border: 1px solid {LINE}; border-radius: 7px; }}
QPushButton#seg {{ border: 1px solid transparent; border-radius: 5px; background: transparent; color: {MUTED}; padding: 4px 11px; }}
QPushButton#seg:hover {{ color: {FG}; }}
QPushButton#seg:focus {{ border-color: {ACC}; }}
QPushButton#seg:checked {{ background: {SEG}; color: {FG}; font-weight: 600; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ image: url("{ic}-down.svg"); width: 14px; height: 14px; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ background: transparent; border: none; width: 20px; }}
QAbstractSpinBox::up-arrow {{ image: url("{ic}-up.svg"); width: 11px; height: 11px; }}
QAbstractSpinBox::down-arrow {{ image: url("{ic}-down.svg"); width: 11px; height: 11px; }}
QCheckBox, QRadioButton {{ spacing: 7px; }}
QCheckBox::indicator, QTableWidget::indicator, QRadioButton::indicator {{ width: 15px; height: 15px; }}
QCheckBox::indicator:unchecked, QTableWidget::indicator:unchecked {{ image: url("{ic}-off.svg"); }}
QCheckBox::indicator:checked, QTableWidget::indicator:checked {{ image: url("{ic}-on.svg"); }}
QRadioButton::indicator:unchecked {{ image: url("{ic}-roff.svg"); }}
QRadioButton::indicator:checked {{ image: url("{ic}-ron.svg"); }}
QCheckBox:focus, QRadioButton:focus {{ color: {ACC}; }}
QComboBox QAbstractItemView {{ background: {PANEL}; border: 1px solid {LINE}; selection-background-color: {SEG}; }}
QTableWidget {{ background: {FIELD}; border: 1px solid {LINE}; border-radius: 6px; gridline-color: transparent; alternate-background-color: {ALT}; }}
QTableWidget::item {{ padding: 3px 8px; }}
QTableWidget::item:selected {{ background: {SEL}; color: {FG}; }}
QHeaderView::section {{ background: {PANEL}; color: {MUTED}; border: none; border-bottom: 1px solid {LINE}; padding: 7px 8px; }}
QProgressBar {{ background: {FIELD}; border: none; border-radius: 3px; height: 6px; }}
QProgressBar::chunk {{ background: {LIME}; border-radius: 3px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: {SCROLL}; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {SCROLL}; border-radius: 5px; min-width: 30px; }}
QPushButton#fold {{ background: transparent; border: none; text-align: left; padding: 2px 0; font-size: 11pt; font-weight: 600; }}
QPushButton#fold:hover {{ color: {ACC}; }}
QMenu {{ background: {PANEL}; border: 1px solid {LINE}; padding: 4px 0; }} QMenu::item {{ padding: 5px 26px 5px 26px; }} QMenu::item:selected {{ background: {SEG}; }} QMenu::item:disabled {{ color: {OFF}; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: 4px 8px; }} QMenu::section {{ color: {MUTED}; padding: 4px 12px; }} QMenu::icon {{ padding-left: 8px; }} QMenu::indicator {{ width: 14px; height: 14px; left: 7px; }}
QMenu::indicator:checked {{ image: url("{ic}-on.svg"); }} QMenu::indicator:unchecked {{ image: url("{ic}-off.svg"); }} QMenu::indicator:exclusive:checked {{ image: url("{ic}-ron.svg"); }} QMenu::indicator:exclusive:unchecked {{ image: url("{ic}-roff.svg"); }}
""")


def set_theme(name):
    global THEME
    THEME = name; globals().update(THEMES[name])


def paint(app):
    """Colours of the current theme for the whole application."""
    pal = QtGui.QPalette(); R = QtGui.QPalette.ColorRole
    for r, c in ((R.Window, BG), (R.Base, FIELD), (R.Button, BTN), (R.Text, FG), (R.WindowText, FG), (R.ButtonText, FG), (R.PlaceholderText, MUTED),
                 (R.Highlight, LIME), (R.HighlightedText, "#14200a")):
        pal.setColor(r, QtGui.QColor(c))
    app.setPalette(pal); app.setStyleSheet(qss())


# ------------------------------------------------------------------ small things
def many(n, one, few, lots=None):
    """A number with its noun: the word follows the number. In English there are two forms."""
    if lots is None:
        return f"{n} {one if n == 1 else few}"
    return f"{n} " + (one if n % 10 == 1 and n % 100 != 11 else few if 1 < n % 10 < 5 and not 11 < n % 100 < 15 else lots)


def label(text, name=None, wrap=False):
    x = W.QLabel(text)
    if name:
        x.setObjectName(name)
    x.setWordWrap(wrap)
    return x


class Elided(W.QLabel):
    """One line that gives way to its neighbours: what does not fit ends with dots, the whole text is in the hint."""

    def __init__(self, text="", name=None):
        super().__init__(text); self.setObjectName(name or ""); self.setMinimumWidth(24); self.setSizePolicy(W.QSizePolicy.Policy.Ignored, W.QSizePolicy.Policy.Preferred)

    def paintEvent(self, _e):
        p = QtGui.QPainter(self); p.setFont(self.font()); p.setPen(self.palette().color(self.foregroundRole())); x = p.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, self.width()); p.drawText(self.rect(), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, x); p.end()
        if (self.toolTip() == "") == (x != self.text()):
            self.setToolTip(self.text() if x != self.text() else "")


def button(text, fn=None, name=None, tip=None):
    b = W.QPushButton(text)
    if name:
        b.setObjectName(name)
    if fn:
        b.clicked.connect(lambda *_: fn())
    if tip:
        b.setToolTip(f"<p>{tip}</p>")
    return b


def row(*items, spacing=8):
    h = W.QHBoxLayout(); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(spacing)
    for i in items:
        if i is None:
            h.addStretch(1)
        elif isinstance(i, W.QLayout):
            h.addLayout(i)
        else:
            h.addWidget(i)
    return h


class Lime(W.QWidget):
    """The lime in the header: it spins while something is being computed, and briefly at the start. The timer runs only while it spins."""

    def __init__(self, size=30):
        super().__init__()
        self.setFixedSize(size, size); self.a = 0.0; self._busy = False; self.until = time.time() + 2.5
        self.tm = QtCore.QTimer(self, interval=16); self.tm.timeout.connect(self.step); self.tm.start()

    @property
    def busy(self):
        return self._busy

    @busy.setter
    def busy(self, on):
        self._busy = bool(on)
        if self._busy and not self.tm.isActive():
            self.tm.start()

    def step(self):
        left = self.until - time.time()
        v = 3.4 if self.busy else 6.0 * min(1.0, max(0.0, left)) ** 1.3
        if v > 0.01:
            self.a += v; self.update()
        else:
            self.tm.stop()

    def paintEvent(self, _e):
        p = QtGui.QPainter(self); p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        r = self.width() / 2; p.translate(r, r); p.setPen(Qt.PenStyle.NoPen)
        for k, c in ((0.98, "#3f8f1f"), (0.85, "#e9f7c4"), (0.76, "#f4fbe3")):
            p.setBrush(QtGui.QColor(c)); p.drawEllipse(QtCore.QPointF(0, 0), r * k, r * k)
        p.rotate(self.a); p.setBrush(QtGui.QColor(LIME)); R = r * 0.74
        for i in range(8):
            p.drawPie(QtCore.QRectF(-R, -R, 2 * R, 2 * R), int((i * 45 + 4) * 16), int(37 * 16))


class Segments(W.QWidget):
    """A "one of several" switch."""
    changed = QtCore.Signal(str)

    def __init__(self, items, value):
        super().__init__(); self.setObjectName("segs"); self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground); self.setSizePolicy(W.QSizePolicy.Policy.Maximum, W.QSizePolicy.Policy.Fixed)
        h = W.QHBoxLayout(self); h.setContentsMargins(2, 2, 2, 2); h.setSpacing(2)
        g = W.QButtonGroup(self); self.value = value; self.btn = {}; bold = app_font(); bold.setWeight(QtGui.QFont.Weight.DemiBold); wide = QtGui.QFontMetrics(bold).horizontalAdvance
        for k, text in items:
            b = W.QPushButton(text); b.setObjectName("seg"); b.setMinimumWidth(wide(text) + 26); b.setCheckable(True); b.setChecked(k == value)
            b.clicked.connect(lambda _=0, k=k: self._pick(k)); g.addButton(b); h.addWidget(b); self.btn[k] = b

    def _pick(self, k):
        self.value = k; self.changed.emit(k)

    def set(self, k):
        self.btn[k].setChecked(True); self._pick(k)


# ------------------------------------------------------------------ charts
_marks = {}


def draw_mark(p, r, color, dash=False):
    """Sign of a curve in the rectangle r: a full square for a solid line, a square cut along the diagonal with one pale half for a dashed one."""
    c = QtGui.QColor(color); p.save(); p.setPen(Qt.PenStyle.NoPen)
    if not dash:
        p.setBrush(c); p.drawRect(r)
    else:
        pale = QtGui.QColor(c); pale.setAlphaF(0.30 if THEME == "dark" else 0.36); a, b, d, e = r.topLeft(), r.topRight(), r.bottomLeft(), r.bottomRight()
        p.setBrush(pale); p.drawPolygon([e, d, b]); p.setBrush(c); p.drawPolygon([a, b, d])
    p.restore()


def mark(color, dash=False):
    """The same sign as an image for rich text: sharp at any screen scale."""
    k = (color, bool(dash), THEME)
    if k not in _marks:
        im = QtGui.QImage(80, 80, QtGui.QImage.Format.Format_ARGB32_Premultiplied); im.fill(0); p = QtGui.QPainter(im); p.setRenderHint(p.RenderHint.Antialiasing); draw_mark(p, QtCore.QRectF(4, 4, 72, 72), color, dash); p.end()
        ba = QtCore.QByteArray(); bf = QtCore.QBuffer(ba); bf.open(QtCore.QIODevice.OpenModeFlag.WriteOnly); im.save(bf, "PNG"); _marks[k] = f"<img width=11 height=11 style='vertical-align: middle' src='data:image/png;base64,{bytes(ba.toBase64()).decode()}'>"
    return _marks[k]


def sub_color(p, j):
    """Colour of a sub: one in the whole program. The user may choose it in the menu of any chart."""
    return p.subs[j].get("own_color") or CURVES[j % len(CURVES)] if 0 <= j < len(p.subs) else CURVES[j % len(CURVES)]


def seat_color(i):
    """Colours of the seats go from the other end of the palette, so that a seat is not taken for a sub. The main seat is always the brightest."""
    return MAIN if i == 0 else CURVES[-1 - (i - 1) % len(CURVES)]


def wrap_phase(f, H):
    """Phase in degrees with strictly vertical jumps through ±180°."""
    y = np.degrees(np.angle(H)); f = np.asarray(f, float)
    j = np.nonzero(np.abs(np.diff(y)) > 180)[0]
    if len(j):
        s = np.sign(y[j]); a, b = np.abs(180 * s - y[j]), np.abs(y[j + 1] + 180 * s)
        x = f[j] + (f[j + 1] - f[j]) * a / np.maximum(a + b, 1e-9)
        f = np.insert(f, np.repeat(j + 1, 2), np.repeat(x, 2))
        y = np.insert(y, np.repeat(j + 1, 2), np.column_stack([180 * s, -180 * s]).ravel())
    return f, y


# ------------------------------------------------------------------ pages
class Dock(W.QDockWidget):
    """A panel that remembers whether it was closed."""

    def closeEvent(self, e):
        super().closeEvent(e); self.parent().keep_open(self, False)


class DockPage(W.QMainWindow):
    """A page with a chart in the middle and panels that can be dragged, detached or closed."""

    def __init__(self, app):
        super().__init__()
        self.app = app; self.setObjectName("page"); self.docks = []; self.setAnimated(False)        # otherwise the panels stand crooked for a moment when they come back
        self.log_boxes = []; self.foot_hint = None; self.acts = None; self.main_b = []        # foot_hint: words on the left of the bottom line; acts: its buttons
        self.setWindowFlags(Qt.WindowType.Widget); self.setDockNestingEnabled(True)
        self.setTabPosition(Qt.DockWidgetArea.AllDockWidgetAreas, W.QTabWidget.TabPosition.North)

    @property
    def p(self):
        return self.app.project

    def dock(self, title, widget, area, scroll=False, shown=True):
        """shown: whether the panel is open until the person decides otherwise."""
        d = Dock(title, self); d.usual = shown; d.setObjectName(f"dock{len(self.docks)}")        # does not depend on the language: Qt recognises the panel by this name
        widget.setObjectName("dock"); widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        if scroll:
            s = W.QScrollArea(); s.setWidgetResizable(True); s.setFrameShape(W.QFrame.Shape.NoFrame)
            s.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff); s.setWidget(widget)
            s.setStyleSheet(f"QScrollArea {{ background: {PANEL}; }}"); s.setMinimumWidth(widget.sizeHint().width() + 14); widget = s
        d.setWidget(widget); self.addDockWidget(area, d); self.docks.append(d); return d

    def put_back(self, state):
        """Put the panels where a saved view had them. Hide them all first, otherwise Qt leaves a spare strip of tabs."""
        for d in self.docks:
            d.hide()
        W.QApplication.processEvents(QtCore.QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
        self.restoreState(state)

    # ---- which panels are open: the person's choice is kept in the settings file
    def name_of(self, d):
        return f"{type(self).__name__}.{d.objectName()}"

    def keep_open(self, d, on):
        k = self.app.cfg.flags.setdefault("docks", {}); k.pop(self.name_of(d), None)
        if bool(on) != d.usual:
            k[self.name_of(d)] = bool(on)
        self.app.cfg.save()

    def as_left(self):
        """Open and close the panels as the person left them."""
        k = self.app.cfg.flags.get("docks", {}); [d.setVisible(bool(k.get(self.name_of(d), d.usual))) for d in self.docks]

    def show_dock(self, d, on=None):
        on = d.isHidden() if on is None else bool(on); d.setVisible(on)
        if on:
            d.raise_()                          # if the panel is a tab behind another one, bring it to the front
        self.keep_open(d, on)

    # ---- top and bottom of the page
    def head(self, title, *right, sub=""):
        """The name of the page, a line under it and what stands on the right."""
        self.sub_ = label(sub, "sub", True); self.sub_.setVisible(bool(sub)); v = W.QVBoxLayout(); v.setSpacing(2); v.addWidget(label(title, "h1")); v.addWidget(self.sub_)
        h = W.QHBoxLayout(); h.setSpacing(8); h.addLayout(v, 1); [h.addWidget(x, 0, Qt.AlignmentFlag.AlignTop) for x in right]; return h

    def say_sub(self, text, color=None):
        self.sub_.setText(text); self.sub_.setVisible(bool(text)); self.sub_.setStyleSheet(f"color: {color};" if color else "")

    def foot(self, *buttons, hint=None):
        """The bottom line of the window while this page is open: words (a text or a widget) and buttons. prime() makes one of the buttons the main one."""
        self.foot_hint = hint if isinstance(hint, W.QWidget) else label(hint or "", "muted", True); self.acts = W.QWidget(); self.acts.setLayout(row(*buttons)); self.main_b = list(buttons)
        for b in buttons:
            b.setObjectName("act")

    def prime(self, main=None):
        """There is one lime button on the screen: the next thing to do."""
        for b in self.main_b:
            n = "go" if b is main else "act"
            if b.objectName() != n or n == "go" and b.icon().isNull():
                b.setObjectName(n); b.setIcon(icons.after("arrow", "#14200a", OFF) if n == "go" else QtGui.QIcon()); b.setIconSize(QtCore.QSize(23, 16)); b.setLayoutDirection(Qt.LayoutDirection.RightToLeft if n == "go" else Qt.LayoutDirection.LeftToRight); b.style().unpolish(b); b.style().polish(b)

    def refresh(self):
        pass


def table(cols):
    x = W.QTableWidget(0, len(cols)); x.setHorizontalHeaderLabels(cols); x.verticalHeader().hide(); x.setShowGrid(False)
    x.setAlternatingRowColors(True); x.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers)
    x.setSelectionBehavior(W.QAbstractItemView.SelectionBehavior.SelectRows)
    x.horizontalHeader().setHighlightSections(False); x.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    return x




# ------------------------------------------------------------------ mouse wheel
# Over the fields the wheel scrolls the page. It changes a value only after a click on the field and until the cursor leaves it.
class _Armed:
    armed = False

    def wheelEvent(self, e):
        super().wheelEvent(e) if self.armed else e.ignore()

    def mousePressEvent(self, e):
        self.armed = True; super().mousePressEvent(e)

    def leaveEvent(self, e):
        self.armed = False; super().leaveEvent(e)


class Spin(_Armed, W.QDoubleSpinBox):
    def __init__(self):
        super().__init__(); self.setFocusPolicy(Qt.FocusPolicy.StrongFocus); self.lineEdit().installEventFilter(self)

    def eventFilter(self, o, e):
        if e.type() == QtCore.QEvent.Type.MouseButtonPress:
            self.armed = True
        return super().eventFilter(o, e)


class Slider(_Armed, W.QSlider):
    def __init__(self, o):
        super().__init__(o); self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)


class Combo(W.QComboBox):
    """The wheel does not change a closed list; an open one scrolls as usual."""

    def __init__(self):
        super().__init__(); self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, e):
        e.ignore()


def num(v, a, b, dec=0, suf="", step=None, tip=None, w=None):
    """Number field."""
    x = Spin(); x.setRange(a, b); x.setDecimals(dec); x.setSuffix(suf); x.setSingleStep(step or 10 ** -dec); x.setValue(float(v))
    x.setKeyboardTracking(False)
    if tip:
        x.setToolTip(f"<p>{tip}</p>")
    if w:
        x.setMaximumWidth(w)
    return x


def check(text, on=False, fn=None, tip=None):
    x = W.QCheckBox(text); x.setChecked(bool(on))
    if fn:
        x.toggled.connect(fn)
    if tip:
        x.setToolTip(f"<p>{tip}</p>")
    return x


def combo(items, cur=0, fn=None, tip=None):
    x = Combo(); x.addItems([str(i) for i in items])
    if items:
        x.setCurrentIndex(max(0, cur))
    if fn:
        x.activated.connect(lambda *_: fn())
    if tip:
        x.setToolTip(f"<p>{tip}</p>")
    return x


def toggle(text, on=False, fn=None, tip=None):
    """A button that stays pressed: what else to show on a chart."""
    x = W.QPushButton(text); x.setObjectName("tog"); x.setCheckable(True); x.setChecked(bool(on))
    if fn:
        x.toggled.connect(fn)
    if tip:
        x.setToolTip(f"<p>{tip}</p>")
    return x


def line(vertical=False):
    f = W.QFrame(); f.setObjectName("vr" if vertical else "hr"); return f


def frame(title=None, margins=(12, 10, 12, 12), plain=False):
    """Card: (widget, vertical layout). plain: without a background, for charts that lie right on the page."""
    f = W.QFrame(); f.setObjectName("plain" if plain else "card"); v = W.QVBoxLayout(f); v.setContentsMargins(*margins); v.setSpacing(8)
    if title:
        v.addWidget(label(title, "h"))
    return f, v


def close_popups():
    """A question or a file window must not open under a small window that holds the mouse."""
    for _ in range(4):
        w = W.QApplication.activePopupWidget()
        if w is None:
            return
        w.close()


def over(win):
    """The window a question must open over: the open dialog or the window the person works in, otherwise the main one."""
    w = W.QApplication.activeModalWidget() or W.QApplication.activeWindow(); return w if w is not None and w.isVisible() and isinstance(w, (W.QDialog, W.QMainWindow)) else win


def front(d):
    """A question must not open under a window that stays above all others, such as the generator."""
    top = Qt.WindowType.WindowStaysOnTopHint
    if any(w.isVisible() and w.windowFlags() & top for w in W.QApplication.topLevelWidgets() if w is not d):
        d.setWindowFlag(top, True)
    return d


class SideWindow(W.QDialog):
    """A window beside the program: the generator, the SPL meter. Until the person decides otherwise, it stays above all other windows."""

    def __init__(self, app, flag):
        super().__init__(app, Qt.WindowType.Window); self.app = app; self.flag = flag; self.setObjectName("page"); on = bool(app.cfg.flags.get(flag, True)); self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, on)
        self.top = check(t("Поверх других окон", "Keep on top"), on, self.set_top, t("Окно остаётся на виду, когда вы работаете в другой программе", "The window stays in sight while you work in another program"))

    def set_top(self, on):
        shown, g = self.isVisible(), self.geometry(); self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, bool(on)); self.app.cfg.flags[self.flag] = bool(on); self.app.cfg.save()
        if shown:                                # Qt hides a window when its flags change
            self.setGeometry(g); self.show()

    def event(self, e):
        """While a question or a file dialog waits for an answer, the window goes down: otherwise it could cover the question."""
        if e.type() in (e.Type.WindowBlocked, e.Type.WindowUnblocked) and self.windowHandle() is not None and self.top.isChecked():
            self.windowHandle().setFlag(Qt.WindowType.WindowStaysOnTopHint, e.type() == e.Type.WindowUnblocked)
        return super().event(e)

    def reject(self):
        self.close()                             # Esc does the same as the cross

    def closeEvent(self, e):
        e.accept()                               # the one of QDialog calls reject(), and the window would stay open

    def keyPressEvent(self, e):
        """Enter finishes a number in a field. It must not press a button, as it does in an ordinary dialog."""
        e.accept() if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) else super().keyPressEvent(e)


def clear_layout(lay):
    while lay.count():
        i = lay.takeAt(0)
        if i.widget():
            i.widget().hide(); i.widget().deleteLater()
        elif i.layout():
            clear_layout(i.layout())


def fill(tab, rows, colors=None):
    """Fill a table with rows of text."""
    tab.setRowCount(len(rows))
    for r, x in enumerate(rows):
        for c, y in enumerate(x):
            it = W.QTableWidgetItem(str(y))
            if colors and colors[r]:
                it.setForeground(QtGui.QColor(colors[r]))
            tab.setItem(r, c, it)


class LogBox(W.QPlainTextEdit):
    def __init__(self):
        super().__init__(); self.setReadOnly(True); self.setMaximumBlockCount(2000); self.setFrameShape(W.QFrame.Shape.NoFrame)
        self.setStyleSheet(css(f"background: {FIELD}; border-radius: 6px; padding: 6px; font-family: {MONO}; font-size: 9pt;"))

    def add(self, text):
        self.appendPlainText(time.strftime("%H:%M:%S  ") + text)
