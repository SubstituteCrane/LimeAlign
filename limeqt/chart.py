"""The one chart of the program.

A page says what to show: axes, curves with a permanent key, its own parameters. Everything else lives here and is the same everywhere:
smoothing, colours, hiding, the legend, the menu, the hint at the cursor, marks, frozen curves, differences, notes and what is remembered.

Two kinds of settings. How a curve looks belongs to the chart and is kept here (STORE). What changes the calculation belongs to the project:
the chart only asks the page (param "set"), the page checks and writes, and the chart is drawn again from the setting. Nothing is stored twice."""
from __future__ import annotations

import math
import time

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets as W
from PySide6.QtCore import Qt

from subopt import dsp
from subopt.target import cubic
from . import base as B
from .base import t

STORE = {}                      # chart key -> its look; the main window puts a part of the settings file here
RUN = {}                        # chart key -> frozen curves, marks and the difference: only until the program is closed
HOOK = dict(save=lambda: None, sub=lambda _id, _c: None, notes=lambda _k: [], touch=lambda: None)
SPAN = 50.0                     # dB, height of the fixed scale
SMOOTH = (48, 24, 12, 6, 3)
FINE = 192                      # points per octave on the picture: a step of 1-2 pixels, so the line has no corners
REACH = (0.0, math.log10(40000))          # log10 Hz: no frequency chart can be zoomed or moved beyond 1 Hz to 40 kHz


def param(key, name, kind, value=None, set=None, **k):          # noqa: A002 — the word is right here
    """One entry a page offers. kind: "do" (action), "check", "num" (lo, hi, step, unit), "pick" (options: [(value, name)]).
    group: "here" (at the cursor, on top), "view" (only the picture), "run" (changes the calculation). enabled: may it be changed now."""
    return dict(dict(group="view", enabled=True, tip=""), key=key, name=name, kind=kind, value=value, set=set, **k)


LINES = [n * 10 ** k for k in range(5) for n in range(1, 10) if n * 10 ** k <= 40000]          # Hz: where a logarithmic grid has its lines


class HzAxis(pg.AxisItem):
    """Logarithmic frequency axis: a line at 1, 2, 3 ... 9 of every decade, the numbers where there is room for them, finer lines when zoomed in."""
    FIRST = (1, 2, 5, 3, 4, 6, 8, 7, 9)                         # whose number goes first when there is no room for all
    BARE = (120, 15, 150)                                       # usual in bass, but not in the grid: a number without a line

    def __init__(self, *a, **k):
        super().__init__(*a, **k); self.named, self.bare = set(), 0; self.setStyle(textFillLimits=[(0, 9)])          # what gets a number is decided here, not by pyqtgraph

    def tickValues(self, a, b, size):
        a, b = max(a, REACH[0]), min(b, REACH[1]); lo, hi = 10 ** a, 10 ** b; room = 30 * (b - a) / max(size, 1); lg = lambda q: [math.log10(v) for v in q]
        lines = [v for v in LINES if a <= math.log10(v) <= b]; fine = []
        if len(lines) < 4:                          # a step from a list: the number of lines must not grow with the range, it used to hang the program
            step = next((s for s in (0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000) if (hi - lo) / s < 16), 10000)
            fine = [v for v in (float(round(v, 3)) for v in np.arange(math.ceil(lo / step) * step, hi, step)) if v > 0 and all(abs(v - q) > step / 2 for q in lines)]
        named = []; bare = [v for v in self.BARE if a + 1e-3 < math.log10(v) < b - 1e-3 and v not in fine]
        for v in sorted(lines, key=lambda v: self.FIRST.index(int(str(v)[0]))) + bare + fine:
            if all(abs(math.log10(v) - q) >= room for q in named):
                named.append(math.log10(v))
        self.named = set(named); bare = [v for v in lg(bare) if v in self.named]; self.bare = len(bare)
        return [(1, lg(lines)), (0.5, lg(fine)), (0.2, bare)]

    def tickStrings(self, values, _scale, _spacing):
        return [None if v not in self.named else f"{10 ** v:.4g}" if v < 2.9999 else f"{10 ** v / 1000:.4g}k" for v in values]

    def generateDrawSpecs(self, p):
        r = super().generateDrawSpecs(p)
        if r is not None and self.bare:
            del r[1][-self.bare:]                   # the lines of the last level
        return r


def flow(x, y):
    """More points where they are too far apart (x: log10 Hz), along a smooth curve that passes through all given points and adds no humps."""
    x, y = np.asarray(x, float), np.asarray(y, float); step = math.log10(2) / FINE * 1.01
    if len(x) < 3 or not np.any(np.diff(x) > step):
        return x, y
    ok = np.isfinite(x) & np.isfinite(y); cut = np.flatnonzero(~(ok[1:] & ok[:-1] & (np.diff(x) > 0))) + 1; X, Y = [], []          # breaks and vertical jumps of the phase stay as they are
    for a, b in zip(np.r_[0, cut], np.r_[cut, len(x)]):
        u, v = x[a:b], y[a:b]
        if len(u) > 2:
            n = np.maximum(1, np.ceil(np.diff(u) / step)).astype(int); i = np.repeat(np.arange(len(n)), n); k = np.arange(len(i)) - np.repeat(np.cumsum(n) - n, n); q = np.r_[u[i] + (u[i + 1] - u[i]) * k / n[i], u[-1]]; u, v = q, cubic(u, v, q)
        X.append(u); Y.append(v)
    return np.concatenate(X), np.concatenate(Y)


class Line(pg.PlotDataItem):
    """A curve over frequency: whoever sets its points, it is drawn without corners."""
    def setData(self, *a, **k):
        super().setData(*(flow(*a) if len(a) == 2 else a), **k)


class Legend(W.QWidget):
    """Names of the curves above the plot. A click hides or shows, a double click leaves only this one, hovering dims the rest."""
    H, ROWS = 19, 2

    def __init__(self, chart):
        super().__init__(chart); self.ch = chart; self.items = []; self.box = []; self.hot = None; self.more = 0; self.setMouseTracking(True); f = self.font(); f.setPointSizeF(B.pts(9)); self.setFont(f)

    def fill(self, items):
        """items: [(key, name, colour, dash, visible)]."""
        if items != self.items:
            self.items = items; self.arrange()

    def arrange(self):
        w = max(60, self.ch.width() - 52 - 40); fm = self.fontMetrics(); x = y = 0; self.box = []; self.more = 0
        for k, (key, name, col, dash, on) in enumerate(self.items):
            s = fm.elidedText(name, Qt.TextElideMode.ElideRight, 230); n = 17 + fm.horizontalAdvance(s) + 12
            if x and x + n > w:
                x, y = 0, y + 1
            if y >= self.ROWS:
                self.more = len(self.items) - k; break
            self.box.append((QtCore.QRect(x, y * self.H, n - 6, self.H), key, s, col, dash, on)); x += n
        h = (min(y, self.ROWS - 1) + 1) * self.H + 3 if self.box else 0
        self.setGeometry(54, 2, w, h); self.ch.room(h); self.setVisible(bool(h)); self.update()

    def paintEvent(self, _e):
        p = QtGui.QPainter(self); p.setRenderHint(p.RenderHint.Antialiasing)
        for r, key, s, col, dash, on in self.box:
            p.setOpacity(1.0 if on else 0.42); B.draw_mark(p, QtCore.QRectF(r.x() + 1, r.y() + 5, 10, 10), col, dash); p.setPen(QtGui.QColor(B.FG if key == self.hot else B.MUTED)); q = QtCore.QRect(r.x() + 16, r.y(), r.width() - 14, r.height())
            p.drawText(q, Qt.AlignmentFlag.AlignVCenter, s)
            if not on:
                p.drawLine(q.x(), r.center().y() + 1, q.x() + p.fontMetrics().horizontalAdvance(s), r.center().y() + 1)
        if self.more:
            p.setOpacity(1); p.setPen(QtGui.QColor(B.MUTED)); p.drawText(self.rect().adjusted(0, 0, -2, -3), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom, f"+{self.more}")

    def at(self, pos):
        return next((k for r, k, *_x in self.box if r.contains(pos)), None)

    def mouseMoveEvent(self, e):
        k = self.at(e.position().toPoint()); self.setCursor(Qt.CursorShape.PointingHandCursor if k else Qt.CursorShape.ArrowCursor)
        if k != self.hot:
            self.hot = k; self.ch.spot(k); self.update()
            self.setToolTip(t("Щелчок — скрыть или показать, двойной — оставить только эту", "Click to hide or show, double-click to leave only this one") if k else "")

    def leaveEvent(self, _e):
        self.hot = None; self.ch.spot(None); self.update()

    def mousePressEvent(self, e):
        k = self.at(e.position().toPoint())
        if e.button() == Qt.MouseButton.LeftButton and k:
            self.ch.toggle(k)
        elif e.button() == Qt.MouseButton.RightButton:
            self.ch.open_menu(e.globalPosition().toPoint())

    def mouseDoubleClickEvent(self, e):
        k = self.at(e.position().toPoint())
        if e.button() == Qt.MouseButton.LeftButton and k:
            self.ch.only(k)


class Chart(pg.PlotWidget):
    """The wheel zooms, dragging pans, a double click restores the view, a right click opens the menu, Shift + click puts marks."""

    def __init__(self, ylabel="", unit="дБ", decimals=1, logx=True, xunit=None, key="", part="", smooth=None, master=None, menu=True, legend=True, renew=False, marks=True):
        """key: under this name the look is remembered; smooth: the usual smoothing 1/N octave, if the chart smooths by itself; master: the chart whose look this one follows;
        part: tells charts with one key apart (before and after); renew: the page makes a new chart for every redraw; marks: vertical marks and notes make sense here."""
        super().__init__(**({"axisItems": {"bottom": HzAxis("bottom")}} if logx else {}), background=B.PLOT)
        self.logx, self.xunit = logx, xunit or t("Гц", "Hz"); self.unit, self.dec, self.key, self.smooth, self.master = unit, decimals, key, smooth, master
        self.st = master.st if master else STORE.setdefault(key, {}) if key else {}; self.run = RUN.setdefault(key + part, {}) if key else {}; self.named, self.renew, self.with_marks = legend, renew, marks and logx; self.out = lambda y: y      # out: from the units of the drawing to those of the text
        pi = self.getPlotItem(); pi.showGrid(x=True, y=True, alpha=0.24); pi.hideButtons(); pi.setMenuEnabled(False)
        for s in ("left", "bottom"):
            ax = pi.getAxis(s); ax.setPen(pg.mkPen(B.LINE)); ax.setTickPen(pg.mkPen(B.GRID)); ax.setTextPen(pg.mkPen(B.MUTED))
        pi.getAxis("left").setWidth(52)
        if ylabel:
            self.setLabel("left", ylabel, color=B.MUTED)
        self.lines = []; self.dashed = {}; self.drawn = []; self.reader = None; self.explain = None; self.home = None; self.links = []; self.grips = []; self.beside = []        # beside: other charts with the same frequencies, only the vertical line is shared with them
        self.params = None                       # page function (frequency, level or None) -> list of param()
        self.on_change = None                    # page function that draws everything again
        self.on_hide = None                      # page function (key, show) if hiding is kept by the page itself
        self.idle = QtCore.QTimer(self); self.idle.setSingleShot(True); self.idle.timeout.connect(self.nothing)
        self.keep = self.zoomed = False          # keep: this redraw must not touch the zoom
        self.cross = None                        # (x, y) of the lines at the cursor, in the units of the view; y is None on a neighbouring chart
        self.pic = None                          # the chart as a picture: the lines move over it and the curves are not drawn again. None: something has changed since
        self.scene().changed.connect(self._stale)
        self.tip = W.QLabel(self); self.tip.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents); css = B.css(f"background: {B.TIPC}; border: 1px solid {B.LINE}; border-radius: 5px; padding: 6px; font-family: {B.MONO}; font-size: 9pt;")
        self.tip.setStyleSheet(css); self.tip.hide(); self.destroyed.connect(self.tip.deleteLater); self.info = W.QLabel(self); self.info.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents); self.info.setStyleSheet(css); self.info.hide()
        self.legend = Legend(self); self.more = W.QToolButton(self); self.more.setText("⋯"); self.more.setCursor(Qt.CursorShape.PointingHandCursor); self.more.setFocusPolicy(Qt.FocusPolicy.NoFocus); self.more.setAccessibleName(t("Настройки графика", "Chart settings")); self.more.setToolTip(t("Настройки графика (или правый щелчок)", "Chart settings (or a right click)"))
        self.more.setStyleSheet(B.css(f"QToolButton {{ background: {B.BTN}; border: 1px solid {B.LINE}; border-radius: 5px; color: {B.FG}; font-size: 12pt; padding: 0 5px 3px 5px; }} QToolButton:hover {{ border-color: {B.HOVER}; }}")); self.more.setFixedSize(30, 22); self.more.clicked.connect(lambda: self.open_menu(self.more.mapToGlobal(QtCore.QPoint(0, 24)))); self.with_menu = menu; self.more.setVisible(menu and master is None)
        self.scene().sigMouseMoved.connect(self._moved); self.scene().sigMouseClicked.connect(self._clicked); pi.vb.sigRangeChangedManually.connect(self._manual)
        if logx:
            pi.vb.setLimits(xMin=REACH[0], xMax=REACH[1]); self.view(10, 200, 50, 100)

    # ---- curves
    def reset(self):
        for i in list(self.getPlotItem().items):
            self.removeItem(i)
        self.lines = []; self.dashed = {}; self.drawn = []; self.idle.start(0)
        for g in [g for g in self.grips if not getattr(g, "keep", False)]:
            self.grips.remove(g); g.drop()

    def nothing(self):
        """Everything was removed and the page has nothing to show."""
        self.legend.fill([]); self.show_marks()

    def level(self, f, H):
        """Level in dB with the smoothing chosen for this chart. It is only for the picture: the calculation has its own."""
        n = self.st.get("smooth", self.smooth); return 20 * np.log10(np.abs(H) + 1e-12) if not n else dsp.smooth_view(f, H, n)

    def off(self):
        return set(self.st.get("off", ()))

    def colour(self, key, usual):
        return self.st.get("colors", {}).get(key, usual)

    def response(self, f, H, name, color, *a, shift=0.0, **k):
        """A curve from a complex response: the chart smooths it itself. Returns the levels that were drawn."""
        y = self.level(f, H) + shift; self.curve(f, y, name, color, *a, **k); return y

    def curve(self, f, y, name, color, width=2.0, dash=False, alpha=1.0, z=0, connect=None, key=None, legend=True, fixed=False, silent=False):
        """key: permanent name for hiding and colour; "sub:<id>" follows the sub over the whole program. legend: show it above. fixed: a helper line that is not in the menu; silent: not in the hint."""
        key = key or name; color = color if fixed else self.colour(key, color); on = fixed or key not in self.off(); c = QtGui.QColor(color); c.setAlphaF(alpha)
        item = (Line if self.logx else pg.PlotDataItem)(np.log10(f) if self.logx else f, y, pen=pg.mkPen(c, width=width, style=Qt.PenStyle.DashDotLine if dash == "dot" else Qt.PenStyle.DashLine if dash else Qt.PenStyle.SolidLine), antialias=True, connect=connect or "finite"); item.setZValue(z); item.setVisible(on); self.addItem(item)
        if on and not silent:
            self.lines.append((name, np.asarray(f), np.asarray(y), color)); self.dashed[(name, color)] = dash
        self.drawn.append(dict(key=key, name=name, f=np.asarray(f), y=np.asarray(y), color=color, dash=dash, item=item, legend=legend and not fixed and not silent, fixed=fixed, on=on, alpha=alpha)); return item

    def band(self, f, lo, hi, color, alpha=0.13):
        """Translucent band under the curves."""
        c = QtGui.QColor(color); c.setAlphaF(alpha); x = np.log10(f) if self.logx else f; T = Line if self.logx else pg.PlotDataItem; a, b = T(x, lo), T(x, hi); q = pg.FillBetweenItem(a, b, brush=pg.mkBrush(c)); q.setZValue(-4); self.addItem(q, ignoreBounds=True); q.ends = (a, b); return q

    def names(self):
        """Curves for the legend and the menu: [(key, name, colour, dash, visible)], one entry per key."""
        out, seen = [], set()
        for d in self.drawn:
            if d["legend"] and d["key"] not in seen:
                seen.add(d["key"]); out.append((d["key"], d["name"], d["color"], d["dash"], d["on"]))
        return out

    # ---- view
    def view(self, f0, f1, y0, y1):
        """The page calls it last: the usual view, and then the things of the chart itself."""
        if self.st.get("honest") and self.smooth is not None:
            y0 = y1 - SPAN
        self.home = (math.log10(f0), math.log10(f1), y0, y1) if self.logx else (f0, f1, y0, y1)
        self.idle.stop(); was = self.run.pop("range", None)
        if was:
            self.setRange(xRange=was[0], yRange=was[1], padding=0); self.zoomed = True
        elif not (self.keep and self.zoomed):
            self.go_home()
        self.extras()

    def go_home(self):
        if self.home:
            a, b, c, d = self.home; self.setRange(xRange=(a, b), yRange=(c, d), padding=0); self.zoomed = False

    def again(self):
        """Something about the look has changed."""
        HOOK["save"]()
        if self.renew and self.on_change:           # this chart will be replaced: not while its own event is being handled
            if self.zoomed:
                self.run["range"] = [list(x) for x in self.getPlotItem().vb.viewRange()]
            self.on_change()
        elif self.on_change:
            self.keep = True
            try:
                self.on_change()
            finally:
                self.keep = False
        else:
            self.extras()

    def _manual(self, *_a):
        self.zoomed = True; vb = self.getPlotItem().vb
        if vb.state["mouseMode"] == vb.RectMode:
            vb.setMouseMode(vb.PanMode); self.setCursor(Qt.CursorShape.ArrowCursor)

    def room(self, h):
        """Free space for the legend above the plot."""
        self.getPlotItem().layout.setContentsMargins(1, h + 1, 1, 1)

    def resizeEvent(self, e):
        self.pic = None; super().resizeEvent(e)
        if hasattr(self, "legend"):
            self.legend.arrange(); self.more.move(self.width() - 34, 3); self.show_marks()

    def mouseDoubleClickEvent(self, e):
        self.go_home(); e.accept()

    def leaveEvent(self, e):
        self._hide(); super().leaveEvent(e)

    def hideEvent(self, e):
        self._hide(); super().hideEvent(e)

    # ---- hiding and highlighting
    def toggle(self, key):
        if self.on_hide:
            return self.on_hide(key, key not in {k for k, *_x, on in self.names() if on})
        off = self.off(); self.run["before"] = (time.monotonic(), set(off)); off.symmetric_difference_update({key}); self.set_off(off)

    def only(self, key):
        """Leave one curve; the second time brings the rest back."""
        if self.on_hide:
            return
        at, was = self.run.pop("before", (0, None)); off = was if was is not None and time.monotonic() - at < 0.9 else self.off()          # the first click of the double one has already changed it
        rest = {k for k, *_x in self.names() if k != key}; self.set_off(set() if rest <= off and key not in off else rest)

    def set_off(self, off):
        if off:
            self.st["off"] = sorted(off)
        else:
            self.st.pop("off", None)
        self.legend.hot = None; self.again()

    def spot(self, key):
        for c in [self] + [x for x in self.links if x.master is self]:
            for d in c.drawn:
                d["item"].setOpacity(1.0 if key is None or d["key"] == key else 0.16)

    def paint_curve(self, key, color):
        """A sub has one colour in the whole program, other curves have one per chart."""
        if key.startswith("sub:"):
            HOOK["sub"](key.split(":")[1], color); return
        c = self.st.setdefault("colors", {}); c.pop(key, None)
        if color:
            c[key] = color
        self.again()

    # ---- things of the chart itself, drawn over what the page has shown
    def extras(self):
        self.legend.fill(self.names() if self.st.get("legend", self.named) and self.master is None and len(self.names()) > 1 else [])
        if self.master is None and self.logx:
            self.ghosts(); self.difference(); self.with_marks and self.notes()
        for c in [self] + [x for x in self.links if x.master is self]:
            c.show_marks()

    def freeze(self, key=None):
        """A pale copy of a curve that stays while everything else changes. No key: all visible ones."""
        g = self.run.setdefault("ghosts", []); stamp = QtCore.QTime.currentTime().toString("HH:mm")
        g += [dict(name=f"{d['name']} · {stamp}", f=d["f"], y=d["y"].copy(), color=d["color"]) for d in self.drawn if d["on"] and d["legend"] and (d["key"] == key or key is None and d["key"] != "target")]; del g[:-12]; self.again()

    def ghosts(self):
        for i, g in enumerate(self.run.get("ghosts", ())):
            self.curve(g["f"], g["y"], g["name"], g["color"], 1.6, True, 0.42, z=-1, key=f"ghost:{i}:{g['name']}", legend=False)

    def find(self, key):
        return next((d for d in self.drawn if d["key"] == key and not d["key"].startswith("ghost:")), None)

    def difference(self):
        """One curve minus another, on its own zero line in the lower part of the chart. The hint shows the real difference."""
        a, b = (self.find(k) for k in self.run.get("diff", (None, None)))
        if a is None or b is None or not self.home:
            return
        f = a["f"]; k = (f >= b["f"][0]) & (f <= b["f"][-1]); f = f[k]
        if len(f) < 2:
            return
        y = a["y"][k] - np.interp(f, b["f"], b["y"]); z = self.home[2] + 0.2 * (self.home[3] - self.home[2]); n = f"{a['name']} − {b['name']}"; self.curve(f, np.full(len(f), z), "0", B.GOOD, 1.0, True, 0.5, fixed=True); self.lines.pop()
        self.curve(f, y + z, n, B.GOOD, 2.0, z=6, fixed=True); self.lines[-1] = (n, f, y, B.GOOD); s = pg.TextItem(f"0 · {n}", color=B.GOOD, anchor=(0, 1)); s.setPos(np.log10(f[0]), z); self.addItem(s, ignoreBounds=True)

    # ---- notes: they belong to the project
    def notes(self):
        for f, s in HOOK["notes"](self.key) if self.key else ():
            c = QtGui.QColor(B.WARN); c.setAlpha(150); ln = pg.InfiniteLine(math.log10(f), angle=90, pen=pg.mkPen(c, width=1, style=Qt.PenStyle.DotLine), label=s.replace("{", "(").replace("}", ")"), labelOpts=dict(position=0.94, color=B.WARN, fill=pg.mkBrush(QtGui.QColor(B.PLOT)), movable=False)); ln.setZValue(8); self.addItem(ln, ignoreBounds=True)

    def ask_note(self, f, old=None):
        s, ok = W.QInputDialog.getText(self, B.APP, t(f"Заметка на {f:.0f} Гц:", f"Note at {f:.0f} Hz:"), text=old[1] if old else "")
        if ok:
            self.set_note(f, s.strip()[:80], old)

    def set_note(self, f, s, old=None):
        L = HOOK["notes"](self.key)
        if old in L:
            L.remove(old)
        if s:
            L.append([round(float(f), 1), s])
        HOOK["touch"](); self.again()

    # ---- marks
    def put_mark(self, x, which=None):
        m = self.run.setdefault("marks", [None, None]); i = which if which is not None else 0 if m[0] is None or m[1] is not None else 1
        if which is None and i == 0:
            m[1] = None
        m[i] = float(x); self.again() if self.on_change else self.extras()

    def show_marks(self):
        for x in getattr(self, "mark_items", ()):
            self.removeItem(x)
        self.mark_items = []; m = (self.master or self).run.get("marks") or [None, None]; vb = self.getPlotItem().vb
        for n, x in zip("AB", m):
            if x is not None:
                ln = pg.InfiniteLine(math.log10(x), angle=90, pen=pg.mkPen(B.ACC, width=1.4, style=Qt.PenStyle.DashDotLine), label=n, labelOpts=dict(position=0.06, color=B.BG, fill=pg.mkBrush(B.ACC), movable=False)); ln.setZValue(40); self.addItem(ln, ignoreBounds=True); self.mark_items.append(ln)
        self.info.hide()
        if None in m or not self.lines:
            return
        a, b = sorted(m); u = f" {self.unit}"; rows = []
        if self.master is None:
            rows.append(f"<b>A {m[0]:.1f} → B {m[1]:.1f} {self.xunit}</b>" + (t(f", {math.log2(b / a):.2f} окт.", f", {math.log2(b / a):.2f} oct.")))
        for n, f, y, col in self.lines[:6]:
            if self.unit == "°":                 # phase: how much it turns between the marks and what delay that means
                ok = np.isfinite(y)
                if ok.sum() < 3 or not f[0] <= a <= b <= f[-1]:
                    continue
                q = np.degrees(np.unwrap(np.radians(y[ok]))); d = float(np.interp(b, f[ok], q) - np.interp(a, f[ok], q)); rows.append(f"{B.mark(col, self.dashed.get((n, col), False))} {n[:22]} &nbsp;<b>{d if m[1] > m[0] else -d:+.0f}°</b> &nbsp;{-d / 360 / max(b - a, 1e-6) * 1000:+.1f} " + t("мс", "ms")); continue
            va, vb_ = (float(self.out(np.interp(x, f, y))) if f[0] <= x <= f[-1] else np.nan for x in m)
            if np.isfinite(va + vb_):
                rows.append(f"{B.mark(col, self.dashed.get((n, col), False))} {n[:22]} &nbsp;<b>{vb_ - va:+.{self.dec}f}</b>{u}")
        if rows:
            r = vb.sceneBoundingRect(); self.info.setText("<br>".join(rows)); self.info.adjustSize(); self.info.move(int(r.left()) + 10, int(r.top()) + 8); self.info.show(); self.info.raise_()

    # ---- hint at the cursor
    def _stale(self, *_a):
        """Something on the chart has changed: the picture is of no use any more."""
        if self.pic is not None:
            self.pic = None; self.viewport().update()

    def aim(self, x, y=None):
        """Lines at the cursor: x and y of this chart, only the vertical on a neighbouring one, None for no lines."""
        want = None if x is None else (x, y)
        if want == self.cross:
            return
        self.cross = None
        if want is None:
            self.pic = None
        elif self.pic is None and self.isVisible():
            self.pic = self.viewport().grab()
        self.cross = want; self.viewport().update()

    def paintEvent(self, e):
        if self.cross is None or self.pic is None or self.pic.devicePixelRatio() != self.viewport().devicePixelRatioF():
            super().paintEvent(e)
        else:
            p = QtGui.QPainter(self.viewport()); p.drawPixmap(0, 0, self.pic); p.end()
        if self.cross is not None:
            vb = self.getPlotItem().vb; r = QtCore.QRectF(self.mapFromScene(vb.sceneBoundingRect()).boundingRect()); x, y = self.cross; q = vb.mapViewToScene(QtCore.QPointF(x, y if y is not None else vb.viewRange()[1][0])) - self.mapToScene(0, 0)
            p = QtGui.QPainter(self.viewport()); p.setClipRect(r); p.setRenderHint(p.RenderHint.Antialiasing); p.setPen(pg.mkPen(B.CROSS, width=1)); p.drawLine(QtCore.QPointF(q.x(), r.top()), QtCore.QPointF(q.x(), r.bottom()))
            if y is not None:
                p.drawLine(QtCore.QPointF(r.left(), q.y()), QtCore.QPointF(r.right(), q.y()))
            p.end()

    def _hide(self):
        for c in [self] + self.links + self.beside:
            c.aim(None); c.tip.hide()

    def _moved(self, pos):
        vb = self.getPlotItem().vb
        if not vb.sceneBoundingRect().contains(pos) or any(g.drag for g in self.grips) or getattr(self, "quiet", False):
            return self._hide()
        q = vb.mapSceneToView(pos); x, y = q.x(), q.y(); f = 10 ** x if self.logx else x
        self.aim(x, y)
        for c in self.links + self.beside:           # the same frequency on the neighbouring chart
            c.aim(x)
        if self.reader:
            rows = self.reader(f, y)
        else:
            rows = [f"<b>{f:.1f} {self.xunit}</b> &nbsp; {y:.{self.dec}f} {self.unit}"]
            out = {}; ds = {}                        # one line per curve: the level and, if there is one, the phase
            for src in sorted([self] + self.links, key=lambda c: c.dec == 0):
                for n, ff, yy, col in src.lines:
                    v = float(src.out(np.interp(f, ff, yy))) if ff[0] <= f <= ff[-1] else np.nan
                    if np.isfinite(v):
                        ds.setdefault((n, col), src.dashed.get((n, col), False)); out.setdefault((n, col), []).append(f"<b>{v:.{src.dec}f}</b> {src.unit}")
            rows += [f"{B.mark(c, ds[(n, c)])} {n[:30]} &nbsp;" + " &nbsp;".join(v) for (n, c), v in out.items()]
        top = self.master or self; words = top.explain(f) if top.explain and top.st.get("explain", True) else []
        if words:
            rows += [f"<span style='font-family: \"{W.QApplication.font().family()}\"'>{w}</span>" for w in words]
        self.tip.setText("<br>".join(rows)); self.tip.adjustSize()
        win = self.window()                          # the hint belongs to the window: on a low chart it may stick out
        if self.tip.parent() is not win:
            self.tip.setParent(win)
        p = self.viewport().mapTo(win, self.mapFromScene(pos)); tx = p.x() + 18 if p.x() + 18 + self.tip.width() < win.width() - 6 else p.x() - 18 - self.tip.width()
        ty = min(max(8, p.y() - self.tip.height() - 14), win.height() - self.tip.height() - 8)
        self.tip.move(int(tx), int(ty)); self.tip.show(); self.tip.raise_()

    # ---- menu
    def _clicked(self, e):
        vb = self.getPlotItem().vb
        if e.isAccepted() or not vb.sceneBoundingRect().contains(e.scenePos()):
            return
        if e.button() == Qt.MouseButton.RightButton and self.with_menu:
            e.accept(); q = vb.mapSceneToView(e.scenePos()); f = 10 ** q.x() if self.logx else q.x(); (self.master or self).open_menu(QtGui.QCursor.pos(), f, None if self.master else q.y())
        elif e.button() == Qt.MouseButton.LeftButton and e.modifiers() & Qt.KeyboardModifier.ShiftModifier and self.with_marks and self.with_menu:
            e.accept(); (self.master or self).put_mark(10 ** vb.mapSceneToView(e.scenePos()).x())

    def contextMenuEvent(self, e):
        if e.reason() == QtGui.QContextMenuEvent.Reason.Keyboard and self.with_menu:
            (self.master or self).open_menu(self.mapToGlobal(self.rect().center()))
        e.accept()

    def open_menu(self, pos, f=None, y=None):
        self._hide(); self.last_menu = m = self.menu(f, y); m.popup(pos)

    def add_param(self, m, p):
        """One entry of the page. The chart asks, the page decides."""
        def ask(v):
            p["set"](v)
        if p["kind"] == "do":
            a = m.addAction(p["name"]); a.triggered.connect(lambda _=0: p["set"]())
        elif p["kind"] == "check":
            a = m.addAction(p["name"]); a.setCheckable(True); a.setChecked(bool(p["value"])); a.toggled.connect(ask)
        elif p["kind"] == "pick":
            s = m.addMenu(p["name"]); a = s.menuAction(); g = QtGui.QActionGroup(s)
            for v, n in p["options"]:
                x = s.addAction(n); x.setCheckable(True); x.setChecked(v == p["value"]); g.addAction(x); x.triggered.connect(lambda _=0, v=v: ask(v))
        else:
            a = W.QWidgetAction(m); w = W.QWidget(); x = B.num(p["value"], p["lo"], p["hi"], p.get("dec", 1), p.get("unit", ""), p.get("step", 0.5), w=104); x.armed = True; h = B.row(B.label(p["name"]), None, x); h.setContentsMargins(26, 3, 10, 3); w.setLayout(h); a.setDefaultWidget(w); x.valueChanged.connect(ask); m.addAction(a); w.setEnabled(p["enabled"])
        a.setEnabled(p["enabled"]); a.setProperty("key", p["key"])
        if p["tip"]:
            a.setToolTip(p["tip"])
        return a

    @staticmethod
    def icon(color, dash=False):
        pm = QtGui.QPixmap(32, 32); pm.fill(Qt.GlobalColor.transparent); p = QtGui.QPainter(pm); p.setRenderHint(p.RenderHint.Antialiasing); B.draw_mark(p, QtCore.QRectF(4, 4, 24, 24), color, dash); p.end(); return QtGui.QIcon(pm)

    def colour_menu(self, m, names):
        """Colours of the given curves: [(key, name, colour, dash, ...)]."""
        s = m.addMenu(t("Цвет", "Colour"))
        for key, n, c, d, *_x in names:
            q = s.addMenu(self.icon(c, d), n)
            for col in B.CURVES + (B.MAIN, B.MUTED):
                q.addAction(self.icon(col), "").triggered.connect(lambda _=0, k=key, col=col: self.paint_curve(k, col))
            q.addSeparator(); q.addAction(t("Другой…", "Other…")).triggered.connect(lambda _=0, k=key, c=c: self.ask_colour(k, c)); q.addAction(t("Как было", "As it was")).triggered.connect(lambda _=0, k=key: self.paint_curve(k, None))

    def menu(self, f=None, y=None):
        """The common part is made of what is on the chart; the page adds only its own."""
        m = W.QMenu(self); m.setToolTipsVisible(True); P = self.params(f, y) if self.params else []; st = self.st; names = self.names(); near = None
        for g in ("here", "view"):
            for p in P:
                if p["group"] == g:
                    self.add_param(m, p)
            if any(p["group"] == g for p in P):
                m.addSeparator()
        if len(names) > 1:
            s = m.addMenu(t("Кривые", "Curves"))
            for key, n, c, d, on in names:
                a = s.addAction(self.icon(c, d), n); a.setCheckable(True); a.setChecked(on); a.toggled.connect(lambda _on, k=key: self.toggle(k))
            s.addSeparator(); a = s.addAction(t("Показать все", "Show all")); a.setEnabled(bool(self.off())); a.triggered.connect(lambda _=0: self.set_off(set()))
            a = s.addAction(t("Подписи над графиком", "Names above the chart")); a.setCheckable(True); a.setChecked(st.get("legend", self.named)); a.toggled.connect(lambda on: (st.__setitem__("legend", on), self.again()))
        if names:
            self.colour_menu(m, names)
        if self.explain:
            a = m.addAction(t("Пояснять у курсора", "Explain at the cursor")); a.setCheckable(True); a.setChecked(st.get("explain", True)); a.toggled.connect(lambda on: (st.__setitem__("explain", on), HOOK["save"]()))
        if self.smooth is not None:
            now = st.get("smooth", self.smooth); opts = sorted({*SMOOTH, self.smooth} - {0}, reverse=True); s = m.addMenu(t("Сглаживание", "Smoothing")); g = QtGui.QActionGroup(s)
            for v in [0] + opts:
                a = s.addAction((t("Без сглаживания", "None") if not v else f"1/{v} " + t("окт.", "oct.")) + (t("  (обычное)", "  (usual)") if v == self.smooth else "")); a.setCheckable(True); a.setChecked(v == now); g.addAction(a); a.triggered.connect(lambda _=0, v=v: self.set_smooth(v))
            s.addSeparator(); s.addAction(t("Только для показа: расчёт не меняется", "Only the picture: the calculation stays the same")).setEnabled(False)
        run = [p for p in P if p["group"] == "run"]
        if run:
            m.addSection(t("Меняет расчёт", "Changes the calculation")); [self.add_param(m, p) for p in run]
        m.addSeparator()
        if names and self.logx and self.with_marks:
            s = m.addMenu(t("Сравнить", "Compare")); s.addAction(t("Заморозить все видимые кривые", "Freeze all visible curves")).triggered.connect(lambda _=0: self.freeze())
            q = s.addMenu(t("Заморозить одну", "Freeze one")); [q.addAction(self.icon(c, d), n).triggered.connect(lambda _=0, k=k: self.freeze(k)) for k, n, c, d, on in names if on]; G = self.run.get("ghosts", [])
            a = s.addAction(t(f"Убрать замороженные ({len(G)})", f"Remove the frozen ones ({len(G)})")); a.setEnabled(bool(G)); a.triggered.connect(lambda _=0: (self.run.pop("ghosts", None), self.again()))
            if len(names) > 1:
                s.addSeparator(); q = s.addMenu(t("Разница двух кривых", "Difference of two curves"))
                for k, n, c, d, _on in names:
                    z = q.addMenu(self.icon(c, d), n + " −"); [z.addAction(self.icon(c2, d2), n2).triggered.connect(lambda _=0, x=(k, k2): (self.run.__setitem__("diff", x), self.again())) for k2, n2, c2, d2, _o in names if k2 != k]
                a = s.addAction(t("Убрать разницу", "Remove the difference")); a.setEnabled("diff" in self.run); a.triggered.connect(lambda _=0: (self.run.pop("diff", None), self.again()))
        if self.with_marks:
            s = m.addMenu(t("Метки и заметки", "Marks and notes")); mk = self.run.get("marks") or [None, None]
            if f is not None:
                for i, n in enumerate("AB"):
                    s.addAction(t(f"Метка {n} здесь: {f:.1f} Гц", f"Mark {n} here: {f:.1f} Hz")).triggered.connect(lambda _=0, i=i: self.put_mark(f, i))
            a = s.addAction(t("Убрать метки", "Remove the marks")); a.setEnabled(any(x is not None for x in mk)); a.triggered.connect(lambda _=0: (self.run.pop("marks", None), self.extras()))
            s.addAction(t("Быстрее: Shift и щелчок по графику", "Quicker: Shift and click on the chart")).setEnabled(False)
            if self.key and f is not None:
                s.addSeparator(); s.addAction(t(f"Заметка на {f:.0f} Гц…", f"Note at {f:.0f} Hz…")).triggered.connect(lambda _=0: self.ask_note(f)); (a, b), _y = self.getPlotItem().vb.viewRange(); near = next((q for q in HOOK["notes"](self.key) if abs(math.log10(q[0] / f)) < (b - a) * 0.02), None)
                if near:
                    s.addAction(t(f"Изменить «{near[1][:24]}»…", f"Edit “{near[1][:24]}”…")).triggered.connect(lambda _=0: self.ask_note(near[0], near)); s.addAction(t(f"Удалить «{near[1][:24]}»", f"Delete “{near[1][:24]}”")).triggered.connect(lambda _=0: self.set_note(0, "", near))
        s = m.addMenu(t("Масштаб", "Zoom")); s.addAction(t("Показать целиком (двойной щелчок)", "Show everything (double click)")).triggered.connect(lambda _=0: self.go_home())
        vb = self.getPlotItem().vb
        if vb.state["mouseEnabled"][0]:
            s.addAction(t("Увеличить рамкой", "Zoom with a frame")).triggered.connect(lambda _=0: (vb.setMouseMode(vb.RectMode), self.setCursor(Qt.CursorShape.CrossCursor)))
        if self.smooth is not None:
            a = s.addAction(t(f"Одинаковая шкала, {SPAN:.0f} дБ", f"The same scale, {SPAN:.0f} dB")); a.setToolTip(t("Высота графика всегда одна: кривые можно честно сравнивать на глаз", "The chart always has the same height, so curves can be compared by eye fairly")); a.setCheckable(True); a.setChecked(bool(st.get("honest"))); a.toggled.connect(lambda on: (st.__setitem__("honest", on), setattr(self, "zoomed", False), self.again()))
        s = m.addMenu(t("Копировать", "Copy")); s.addAction(t("Картинку", "Picture")).triggered.connect(lambda _=0: self.copy_picture())
        if self.lines:
            s.addAction(t("Числа, для таблицы", "Numbers for a spreadsheet")).triggered.connect(lambda _=0: self.copy_data())
        m.addSeparator(); a = m.addAction(t("Вернуть вид как был", "Restore the look")); a.setEnabled(bool(st) or bool(self.run)); a.triggered.connect(lambda _=0: self.plain()); return m

    def set_smooth(self, n):
        self.st.pop("smooth", None) if n == self.smooth else self.st.__setitem__("smooth", n); self.again()

    def ask_colour(self, key, now):
        c = W.QColorDialog.getColor(QtGui.QColor(now), self, t("Цвет кривой", "Curve colour"))
        if c.isValid():
            self.paint_curve(key, c.name())

    def plain(self):
        """Look of this chart as in a new program. Colours of subs and notes stay: they are not only here."""
        self.st.clear(); self.run.clear(); self.zoomed = False; self.again()

    def copy_picture(self):
        self._hide(); W.QApplication.clipboard().setPixmap(self.window().grab(QtCore.QRect(self.mapTo(self.window(), QtCore.QPoint(0, 0)), self.size())))

    def table_text(self):
        """Visible curves as columns. All on the frequencies of the longest one."""
        L = self.lines; f = max((x[1] for x in L), key=len); f = f[::4] if self.logx and len(f) > 8 and f[1] / f[0] < 2 ** (1.1 / FINE) else f; cols = [self.out(np.interp(f, a, y, left=np.nan, right=np.nan)) for _n, a, y, _c in L]
        return "\n".join(["\t".join([self.xunit] + [n for n, *_x in L])] + ["\t".join([f"{a:.2f}"] + ["" if not np.isfinite(c[i]) else f"{c[i]:.2f}" for c in cols]) for i, a in enumerate(f)])

    def copy_data(self):
        W.QApplication.clipboard().setText(self.table_text())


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
        p.setRenderHint(p.RenderHint.Antialiasing); c = self.cap(); hot = self.hot or self.drag; col = QtGui.QColor(B.ACC); p.setPen(QtGui.QPen(col, 1.6)); p.setBrush(col if hot else QtGui.QColor(B.PLOT)); p.drawRoundedRect(c, c.height() / 2, c.height() / 2); p.setPen(QtGui.QPen(QtGui.QColor(B.BG) if hot else col, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)); p.setBrush(Qt.BrushStyle.NoBrush); m = c.center()
        for s in (-1, 1):
            p.drawPolyline([QtCore.QPointF(m.x() + s * 3.5, m.y() - 3.5), QtCore.QPointF(m.x() + s * 7, m.y()), QtCore.QPointF(m.x() + s * 3.5, m.y() + 3.5)])
        if self.drag:
            x = self.line.value(); s = f"{10 ** x if self.chart.logx else x:.0f} {self.chart.xunit}"; w = p.fontMetrics().horizontalAdvance(s) + 14; z = QtCore.QRectF(-w / 2, c.top() - 26, w, 20); p.setPen(Qt.PenStyle.NoPen); p.setBrush(QtGui.QColor(B.TIPBG)); p.drawRoundedRect(z, 5, 5); p.setPen(QtGui.QColor(B.FG)); p.drawText(z, Qt.AlignmentFlag.AlignCenter, s)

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
