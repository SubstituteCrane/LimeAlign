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
VERSION = "1.0 beta 12"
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
QMenu {{ background: {PANEL}; border: 1px solid {LINE}; }} QMenu::item:selected {{ background: {SEG}; }}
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
class HzAxis(pg.AxisItem):
    """Logarithmic frequency axis with the usual marks; adds intermediate ones when zoomed in."""
    MAJOR = (10, 15, 20, 30, 40, 50, 60, 80, 100, 120, 150, 200, 300)

    def tickValues(self, a, b, _size):
        x = [math.log10(v) for v in self.MAJOR]
        major = [v for v in x if a <= v <= b]
        lo, hi = 10 ** a, 10 ** b
        step = next((s for s in (0.5, 1, 2, 5, 10) if (hi - lo) / s < 16), 20)
        minor = [math.log10(v) for v in np.arange(math.ceil(lo / step) * step, hi, step) if v > 0] if len(major) < 4 else []
        return [(1, major), (0.5, [m for m in minor if all(abs(m - k) > 1e-6 for k in major)])]

    def tickStrings(self, values, _scale, _spacing):
        return [f"{10 ** v:.4g}" for v in values]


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


class Chart(pg.PlotWidget):
    """Chart with a crosshair: the wheel zooms, dragging pans, a double click restores the view."""

    def __init__(self, ylabel="", unit="дБ", decimals=1, logx=True, xunit=None):
        super().__init__(**({"axisItems": {"bottom": HzAxis("bottom")}} if logx else {}), background=PANEL)
        self.logx, self.xunit = logx, xunit or t("Гц", "Hz")
        self.unit, self.dec = unit, decimals
        pi = self.getPlotItem(); pi.showGrid(x=True, y=True, alpha=0.24); pi.hideButtons(); pi.setMenuEnabled(False)
        for s in ("left", "bottom"):
            ax = pi.getAxis(s); ax.setPen(pg.mkPen(LINE)); ax.setTextPen(pg.mkPen(MUTED))
        pi.getAxis("left").setWidth(52)
        if ylabel:
            self.setLabel("left", ylabel, color=MUTED)
        self.lines = []; self.dashed = {}; self.reader = None; self.home = None; self.links = []; self.grips = []
        pen = pg.mkPen(CROSS, width=1)
        self.v, self.h = pg.InfiniteLine(angle=90, pen=pen), pg.InfiniteLine(angle=0, pen=pen)
        for x in (self.v, self.h):
            x.setZValue(50); x.hide(); self.addItem(x, ignoreBounds=True)
        self.tip = W.QLabel(self); self.tip.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.tip.setStyleSheet(f"background: {TIPC}; border: 1px solid {LINE}; border-radius: 5px; padding: 6px;"
                               "font-family: Consolas, 'DejaVu Sans Mono', monospace; font-size: 9pt;")
        self.tip.hide()
        self.scene().sigMouseMoved.connect(self._moved)
        if logx:
            self.view(10, 200, 50, 100)

    def reset(self):
        for i in list(self.getPlotItem().items):
            if i not in (self.v, self.h):
                self.removeItem(i)
        self.lines = []; self.dashed = {}
        for g in [g for g in self.grips if not getattr(g, "keep", False)]:
            self.grips.remove(g); g.drop()

    def curve(self, f, y, name, color, width=2.0, dash=False, alpha=1.0, z=0, connect=None):
        c = QtGui.QColor(color); c.setAlphaF(alpha)
        pen = pg.mkPen(c, width=width, style=Qt.PenStyle.DashLine if dash else Qt.PenStyle.SolidLine)
        item = pg.PlotDataItem(np.log10(f) if self.logx else f, y, pen=pen, antialias=True, connect=connect or "finite"); item.setZValue(z)
        self.addItem(item); self.lines.append((name, np.asarray(f), np.asarray(y), color)); self.dashed[(name, color)] = dash; return item

    def band(self, f, lo, hi, color, alpha=0.13):
        """Translucent band under the curves."""
        c = QtGui.QColor(color); c.setAlphaF(alpha); x = np.log10(f) if self.logx else f; a, b = pg.PlotDataItem(x, lo), pg.PlotDataItem(x, hi); q = pg.FillBetweenItem(a, b, brush=pg.mkBrush(c)); q.setZValue(-4); self.addItem(q, ignoreBounds=True); q.ends = (a, b); return q

    def view(self, f0, f1, y0, y1):
        self.home = (math.log10(f0), math.log10(f1), y0, y1) if self.logx else (f0, f1, y0, y1)
        self.go_home()

    def go_home(self):
        if self.home:
            a, b, c, d = self.home; self.setRange(xRange=(a, b), yRange=(c, d), padding=0)

    def mouseDoubleClickEvent(self, e):
        self.go_home(); e.accept()

    def leaveEvent(self, e):
        self._hide(); super().leaveEvent(e)

    def _hide(self):
        for c in [self] + self.links:
            c.v.hide(); c.h.hide(); c.tip.hide()

    def _moved(self, pos):
        vb = self.getPlotItem().vb
        if not vb.sceneBoundingRect().contains(pos) or any(g.drag for g in self.grips):
            return self._hide()
        q = vb.mapSceneToView(pos); x, y = q.x(), q.y(); f = 10 ** x if self.logx else x
        self.v.setPos(x); self.h.setPos(y); self.v.show(); self.h.show()
        for c in self.links:                         # the same frequency on the neighbouring chart
            c.v.setPos(x); c.v.show()
        if self.reader:
            rows = self.reader(f, y)
        else:
            rows = [f"<b>{f:.1f} {self.xunit}</b> &nbsp; {y:.{self.dec}f} {self.unit}"]
            out = {}; ds = {}                        # one line per curve: the level and, if there is one, the phase
            for src in sorted([self] + self.links, key=lambda c: c.dec == 0):
                for n, ff, yy, col in src.lines:
                    v = np.interp(f, ff, yy) if ff[0] <= f <= ff[-1] else np.nan
                    if np.isfinite(v):
                        ds.setdefault((n, col), src.dashed.get((n, col), False)); out.setdefault((n, col), []).append(f"<b>{v:.{src.dec}f}</b> {src.unit}")
            rows += [f"{mark(c, ds[(n, c)])} {n[:26]} &nbsp;" + " &nbsp;".join(v) for (n, c), v in out.items()]
        self.tip.setText("<br>".join(rows)); self.tip.adjustSize()
        r = self.rect(); p = self.mapFromScene(pos)
        tx = p.x() + 18 if p.x() + 18 + self.tip.width() < r.width() - 6 else p.x() - 18 - self.tip.width()
        ty = min(max(8, p.y() - self.tip.height() - 14), r.height() - self.tip.height() - 8)
        self.tip.move(int(tx), int(ty)); self.tip.show(); self.tip.raise_()


class Grip(pg.GraphicsObject):
    """Handle at the bottom of a draggable line: it shows that the line can be taken and is easy to hit. Sized in pixels, independent of the zoom."""
    R = 7                                           # the line can still be grabbed this many pixels to each side

    def __init__(self, chart, line, move=None, done=None, blocked=None):
        super().__init__(); self.chart, self.line = chart, line; self.move = move or line.setPos; self.done, self.blocked = done, blocked; self.on = True; self.hot = self.drag = False; self.vb = chart.getPlotItem().vb; self.height = 100.0; self.up = 0
        self.setParentItem(self.vb); self.setZValue(60); self.setCursor(Qt.CursorShape.PointingHandCursor); self.vb.sigRangeChanged.connect(self.place); self.vb.sigResized.connect(self.place); line.sigPositionChanged.connect(self.place); chart.grips.append(self); self.place()

    def drop(self):
        for sig in (self.vb.sigRangeChanged, self.vb.sigResized, self.line.sigPositionChanged):
            try:
                sig.disconnect(self.place)
            except (TypeError, RuntimeError):
                pass
        self.setParentItem(None)
        if self.scene():
            self.scene().removeItem(self)

    def allow(self, on):
        """The line cannot be moved during a run: the handle goes dim."""
        self.on = on; self.setOpacity(1.0 if on else 0.3); self.setCursor(Qt.CursorShape.PointingHandCursor if on else Qt.CursorShape.ArrowCursor); self.light(False)

    def place(self, *_a):
        x = self.line.value(); (a, b), _y = self.vb.viewRange(); r = self.vb.rect(); see = b > a and a <= x <= b and r.height() > 30; self.setVisible(see)
        if not see:
            return
        px = (x - a) / (b - a) * r.width(); k = self.chart.grips.index(self) if self in self.chart.grips else 0; self.up = 26 if any(g.isVisible() and abs(g.pos().x() - px) < 30 and g.up == 0 for g in self.chart.grips[:k]) else 0
        if self.height != r.height():
            self.prepareGeometryChange(); self.height = r.height()
        self.setPos(px, r.height()); self.update()

    def boundingRect(self):
        return QtCore.QRectF(-60, -self.height, 120, self.height)

    def cap(self):
        k = 1.15 if self.hot or self.drag else 1.0; return QtCore.QRectF(-13 * k, -13 - self.up - 9 * k, 26 * k, 18 * k)

    def shape(self):
        p = QtGui.QPainterPath(); p.addRect(QtCore.QRectF(-self.R, -self.height, 2 * self.R, self.height)); q = QtGui.QPainterPath(); q.addRect(self.cap().adjusted(-3, -3, 3, 3)); return p.united(q)

    def paint(self, p, *_a):
        p.setRenderHint(p.RenderHint.Antialiasing); c = self.cap(); hot = self.hot or self.drag; col = QtGui.QColor(ACC); p.setPen(QtGui.QPen(col, 1.6)); p.setBrush(col if hot else QtGui.QColor(PANEL)); p.drawRoundedRect(c, c.height() / 2, c.height() / 2); p.setPen(QtGui.QPen(QtGui.QColor(BG) if hot else col, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)); p.setBrush(Qt.BrushStyle.NoBrush); m = c.center()
        for s in (-1, 1):
            p.drawPolyline([QtCore.QPointF(m.x() + s * 3.5, m.y() - 3.5), QtCore.QPointF(m.x() + s * 7, m.y()), QtCore.QPointF(m.x() + s * 3.5, m.y() + 3.5)])
        if self.drag:
            x = self.line.value(); s = f"{10 ** x if self.chart.logx else x:.0f} {self.chart.xunit}"; w = p.fontMetrics().horizontalAdvance(s) + 14; z = QtCore.QRectF(-w / 2, c.top() - 26, w, 20); p.setPen(Qt.PenStyle.NoPen); p.setBrush(QtGui.QColor(TIPBG)); p.drawRoundedRect(z, 5, 5); p.setPen(QtGui.QColor(FG)); p.drawText(z, Qt.AlignmentFlag.AlignCenter, s)

    def light(self, on):
        if on != self.hot:
            self.prepareGeometryChange(); self.hot = on; self.line.setMouseHover(on); self.update()

    def hoverEvent(self, ev):
        ok = self.on and not ev.isExit() and not (self.blocked and self.blocked(ev.scenePos())) and ev.acceptDrags(Qt.MouseButton.LeftButton); self.light(bool(ok) or self.drag)

    def mouseDragEvent(self, ev):
        if ev.button() != Qt.MouseButton.LeftButton or not self.on or ev.isStart() and self.blocked and self.blocked(ev.buttonDownScenePos()):
            return ev.ignore()
        ev.accept()
        if ev.isStart():
            self.drag = True; self.shift = self.line.value() - self.vb.mapSceneToView(ev.buttonDownScenePos()).x(); self.setCursor(Qt.CursorShape.ClosedHandCursor)
        self.move(self.vb.mapSceneToView(ev.scenePos()).x() + self.shift); self.update()
        if ev.isFinish():
            self.drag = False; self.setCursor(Qt.CursorShape.PointingHandCursor); self.light(False)
            if self.done:
                self.done()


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
