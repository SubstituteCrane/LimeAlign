"""Foundation of the Lime Align interface: themes, shared elements, charts, a page with panels."""
from __future__ import annotations

import math
import os
import time

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets as W
from PySide6.QtCore import Qt

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSION = "1.0 beta 18"
AUTHOR = "SubstituteCrane"
REPO = "https://github.com/SubstituteCrane/LimeAlign"
BEER = ""                       # donation page; while it is empty there is no button
APP = "Lime Align"
# Palettes: the same names, dark is the default. ACC is the accent for text and lines, LIME fills the buttons
THEMES = {
    "dark": dict(BG="#101419", BAR="#161b21", PANEL="#1a2027", FIELD="#0d1115", LINE="#2b333d", BTN="#242c35", ALT="#11161b", HOVER="#4a5665",
                 OFF="#59636f", FG="#e8ecf0", MUTED="#8d97a3", LIME="#a6dc4c", LIME2="#bbec66", ACC="#a6dc4c", SEL="#26331d", SEG="#2c3a22", SEGL="#55762c",
                 TIPBG="#28303a", TIPC="rgba(16,20,25,225)", SCROLL="#39434f", GOOD="#7ee2a0", BAD="#ff8a8a", WARN="#f5b95a", MAIN="#ffffff", CROSS="#aab4bf",
                 CURVES=("#5aa9ff", "#f5a04a", "#7ee2a0", "#d68cff", "#ff8a8a", "#f5e06a", "#4fd8d8", "#ff7ac0"),
                 HEAT=((18, 22, 27), (20, 58, 64), (28, 106, 102), (63, 184, 163), (217, 245, 106), (255, 255, 255))),
    "light": dict(BG="#e9edf0", BAR="#ffffff", PANEL="#ffffff", FIELD="#f7f9fa", LINE="#cfd6dd", BTN="#eef1f4", ALT="#eff2f5", HOVER="#8d99a6",
                  OFF="#a3adb8", FG="#1b232b", MUTED="#5a6672", LIME="#a6dc4c", LIME2="#97cf3b", ACC="#47750e", SEL="#e1f1c6", SEG="#e1f1c6", SEGL="#8dbb4a",
                  TIPBG="#ffffff", TIPC="rgba(255,255,255,235)", SCROLL="#b9c2cb", GOOD="#1b7f43", BAD="#c03434", WARN="#9a5b00", MAIN="#111820", CROSS="#5a6672",
                  CURVES=("#1769c2", "#c25e00", "#1f8a4c", "#8a3fc4", "#cc3b3b", "#8f7400", "#0b8080", "#c22f82"),
                  HEAT=((255, 255, 255), (222, 239, 236), (150, 208, 198), (52, 150, 140), (20, 84, 96), (12, 26, 46))),
}
THEME = "dark"
globals().update(THEMES[THEME])
LANG = "ru"
IMG = os.path.join(HERE, "assets").replace(os.sep, "/")


def t(ru, en):
    return en if LANG == "en" else ru


def qss():
    ic = f"{IMG}/{THEME}"
    return f"""
* {{ font-size: 10pt; }}
QMainWindow, QDialog, QWidget#page {{ background: {BG}; }}
QWidget {{ color: {FG}; }}
QToolTip {{ background: {TIPBG}; color: {FG}; border: 1px solid {LINE}; padding: 6px; }}
QWidget#bar {{ background: {BAR}; border-bottom: 1px solid {LINE}; }}
QWidget#foot {{ background: {BAR}; border-top: 1px solid {LINE}; }}
QLabel#brand {{ color: {ACC}; font-size: 14pt; font-weight: 700; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#h {{ font-size: 11pt; font-weight: 600; }}
QLabel#big {{ font-size: 20pt; font-weight: 600; }}
QToolButton#nav {{ background: transparent; border: none; border-bottom: 3px solid transparent; color: {MUTED}; padding: 12px 9px 9px 9px; }}
QToolButton#icon {{ background: transparent; border: none; border-bottom: 3px solid transparent; color: {MUTED}; padding: 7px 9px 4px 9px; font-size: 15pt; }}
QToolButton#icon:hover {{ color: {FG}; }}
QToolButton#icon:checked {{ color: {FG}; border-bottom-color: {ACC}; }}
QToolButton#nav:hover {{ color: {FG}; }}
QToolButton#nav:checked {{ color: {FG}; border-bottom-color: {ACC}; font-weight: 600; }}
QFrame#card {{ background: {PANEL}; border-radius: 8px; }}
QDockWidget {{ color: {FG}; font-weight: 600; }}
QDockWidget::title {{ background: {PANEL}; padding: 8px 10px; border-top-left-radius: 8px; border-top-right-radius: 8px; }}
QWidget#dock {{ background: {PANEL}; border-bottom-left-radius: 8px; border-bottom-right-radius: 8px; }}
QMainWindow::separator {{ background: {BG}; width: 8px; height: 8px; }}
QMainWindow::separator:hover {{ background: {LINE}; }}
QPushButton, QComboBox, QDoubleSpinBox, QSpinBox, QLineEdit {{ background: {FIELD}; border: 1px solid {LINE}; border-radius: 5px; padding: 5px 9px; min-height: 18px; }}
QPushButton {{ background: {BTN}; }}
QPushButton:hover, QComboBox:hover, QDoubleSpinBox:hover, QSpinBox:hover {{ border-color: {HOVER}; }}
QPushButton:focus, QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus, QLineEdit:focus {{ border-color: {ACC}; }}
QPushButton:disabled, QComboBox:disabled, QDoubleSpinBox:disabled {{ color: {OFF}; }}
QPushButton#go {{ background: {LIME}; color: #14200a; border: none; font-weight: 700; padding: 9px 16px; }}
QPushButton#go:hover {{ background: {LIME2}; }}
QPushButton#seg {{ border-radius: 0; background: {FIELD}; color: {MUTED}; padding: 5px 12px; }}
QPushButton#seg:checked {{ background: {SEG}; color: {ACC}; border-color: {SEGL}; }}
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
"""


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
def label(text, name=None, wrap=False):
    x = W.QLabel(text)
    if name:
        x.setObjectName(name)
    x.setWordWrap(wrap)
    return x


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
    """The lime in the header: it spins while something is being computed, and briefly at the start."""

    def __init__(self, size=30):
        super().__init__()
        self.setFixedSize(size, size); self.a = 0.0; self.busy = False; self.until = time.time() + 2.5
        self.tm = QtCore.QTimer(self, interval=16); self.tm.timeout.connect(self.step); self.tm.start()

    def step(self):
        left = self.until - time.time()
        v = 3.4 if self.busy else 6.0 * min(1.0, max(0.0, left)) ** 1.3
        if v > 0.01:
            self.a += v; self.update()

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
        super().__init__()
        h = W.QHBoxLayout(self); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(0)
        g = W.QButtonGroup(self); self.value = value; self.btn = {}
        for k, text in items:
            b = W.QPushButton(text); b.setObjectName("seg"); b.setCheckable(True); b.setChecked(k == value)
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
class DockPage(W.QMainWindow):
    """A page with a chart in the middle and panels that can be dragged, detached or closed."""

    def __init__(self, app):
        super().__init__()
        self.app = app; self.setObjectName("page"); self.docks = []; self.setAnimated(False)        # otherwise the panels stand crooked for a moment when they come back
        self.log_boxes = []
        self.setWindowFlags(Qt.WindowType.Widget); self.setDockNestingEnabled(True)
        self.setTabPosition(Qt.DockWidgetArea.AllDockWidgetAreas, W.QTabWidget.TabPosition.North)

    @property
    def p(self):
        return self.app.project

    def dock(self, title, widget, area, scroll=False):
        d = W.QDockWidget(title, self); d.setObjectName(f"dock{len(self.docks)}")        # does not depend on the language: Qt recognises the panel by this name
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


def frame(title=None, margins=(12, 10, 12, 12)):
    """Card: (widget, vertical layout)."""
    f = W.QFrame(); f.setObjectName("card"); v = W.QVBoxLayout(f); v.setContentsMargins(*margins); v.setSpacing(8)
    if title:
        v.addWidget(label(title, "h"))
    return f, v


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
        self.setStyleSheet(f"background: {FIELD}; border-radius: 6px; padding: 6px; font-family: Consolas, 'DejaVu Sans Mono', monospace; font-size: 9pt;")

    def add(self, text):
        self.appendPlainText(time.strftime("%H:%M:%S  ") + text)
