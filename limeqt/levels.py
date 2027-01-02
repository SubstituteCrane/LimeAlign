"""Levels: how loud the subs are now and what matching will change. The measuring itself and the choice are in meas.LevelPanel."""
from __future__ import annotations

import math

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets as W
from PySide6.QtCore import Qt

from subopt import dsp, gainmatch as G
from . import base as B, hw as H
from .chart import FINE, Chart, Grip
from .base import t, label, button, DockPage


class LevelsPage(DockPage):
    def __init__(self, app):
        super().__init__(app); self.level = L = app.pages["meas"].level; c = W.QWidget(); c.setObjectName("page"); v = W.QVBoxLayout(c); v.setContentsMargins(24, 16, 24, 8); v.setSpacing(12)
        v.addLayout(self.head(t("Уровни", "Levels"), L.mode)); h = W.QHBoxLayout(); h.setSpacing(28); v.addLayout(h, 1); self.setCentralWidget(c)
        self.ch = Chart(t("дБ", "dB"), t("дБ", "dB"), key="levels", smooth=12); self.ch.on_change = self.draw; h.addWidget(self.ch, 1); sc = W.QScrollArea(); sc.setWidgetResizable(True); sc.setFrameShape(W.QFrame.Shape.NoFrame); sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff); sc.setFixedWidth(330); sc.setStyleSheet(f"QScrollArea {{ background: {B.BG}; }}"); L.setObjectName("page"); sc.setWidget(L); h.addWidget(sc)
        self.b_do = button(t("Выровнять", "Match"), L.act); self.b_next = button(t("Дальше: замеры", "Next: measurements"), self.on); self.foot(L.run, self.b_do, self.b_next, hint=L.note); L.shown = self.show_
        self.region = None; self.held = False; self.marks = []; self.rows = []; self.low = 50.0; self.place = None; self.late = QtCore.QTimer(self); self.late.setSingleShot(True); self.late.timeout.connect(self.settle); vb = self.ch.getPlotItem().vb; [s.connect(lambda *_a: self.late.start(0)) for s in (vb.sigRangeChanged, vb.sigResized)]

    def on(self):
        self.app.pages["mic"].kind.set("meas"); self.app.show_page("mic")

    def refresh(self):
        self.level.refresh()

    def gap(self):
        """How far apart the subs play now, dB; None: not known."""
        L = self.level; return L.spread(L.lv) if L.var else None

    def show_(self):
        """The panel has new figures."""
        L = self.level; p = self.p; free = not self.app.job.busy(); auto = H.auto_dsp(self.app); g = self.gap(); k = L.choice(); a, b = G.band_of(p, L.mode.value); own = G.own_band(p, L.mode.value)["on"]; d = k == "own" or bool(L.var) and L.differs(L.var[k]); one = len(p.subs) < 2
        L.run.setText(t("Замерить ещё раз", "Measure again") if L.var else t("Замерить все сабы", "Measure all subs")); self.b_do.setVisible(not one and (bool(L.var) or k == "own")); self.b_do.setEnabled(free and d); self.b_next.setEnabled(free)
        ready = one or bool(p.matched) or g is not None and g < 0.5; self.prime(self.b_do if self.b_do.isVisibleTo(self.acts) and d and not (ready and k != "own" and g is not None and g < 0.5) else L.run if auto and not L.var and not ready else self.b_next)
        if one:
            x = t("Саб один, выравнивать нечего.", "There is one sub, nothing to match.")
        elif g is None and own and len(L.curves()) == len(p.subs):
            x = t(f"На {a:.0f}–{b:.0f} Гц сабы сравнить нельзя: там слишком мало замеров. Сдвиньте границы.", f"The subs cannot be compared at {a:.0f}–{b:.0f} Hz: too little is measured there. Move the edges.")
        elif g is None:
            x = t("Сначала нужно узнать, насколько громко играет каждый саб.", "First, find out how loud each sub plays.")
        elif g < 0.5:
            x = t(f"В диапазоне {a:.0f}–{b:.0f} Гц сабы играют одинаково громко.", f"The subs are equally loud at {a:.0f}–{b:.0f} Hz.") if own else t("Сабы играют одинаково громко.", "The subs are equally loud.")
        else:
            v = {s["name"]: L.lv[s["id"]] + p.trim.get(s["id"], 0.0) for s in p.subs}; n = max(v, key=v.get); at = t(f" в диапазоне {a:.0f}–{b:.0f} Гц", f" at {a:.0f}–{b:.0f} Hz") if own else ""; x = t(f"{n} громче на {g:.1f} дБ{at}. Если не выровнять, фильтры уйдут на разницу громкости.", f"{n} is {g:.1f} dB louder{at}. Unmatched, the filters are spent on the difference in level.")
        self.say_sub(x); self.mark() if self.held else self.draw()

    def draw(self):
        ch = self.ch; ch.reset(); self.marks = []; self.region = None; L = self.level; p = self.p; free = not self.app.job.busy(); own = G.own_band(p, L.mode.value)["on"]; a, b = G.band_of(p, L.mode.value); ys = []; got = L.curves()
        q = self.region = pg.LinearRegionItem((math.log10(a), math.log10(b)), brush=pg.mkBrush(self.shade(12)), hoverBrush=pg.mkBrush(self.shade(20)), pen=pg.mkPen(B.HOVER, width=1.3) if own else pg.mkPen(None), hoverPen=pg.mkPen(B.ACC, width=3), movable=own and free, bounds=[math.log10(x) for x in G.LIMITS]); q.setZValue(-8); ch.addItem(q, ignoreBounds=True)
        if own:
            q.sigRegionChanged.connect(self.moved); q.sigRegionChangeFinished.connect(self.dropped); [Grip(ch, ln, lambda x, i=i: self.move_edge(i, x), self.dropped).allow(free) for i, ln in enumerate(q.lines)]
        for i, s in enumerate(p.subs):
            x = got.get(s["id"]); col = ch.colour(f"sub:{s['id']}", B.sub_color(p, i))
            if x is None:
                continue
            f = dsp.log_grid(max(10, x[0][0]), min(300, x[0][-1]), FINE); ys.append(ch.response(f, dsp.interp_fine(x[0], x[1], f), s["name"], col, 1.6, alpha=0.6, shift=x[2], key=f"sub:{s['id']}"))
        lo, hi = 50, 100; self.low = None; ends = (min(15, a * 0.92), max(150, b * 1.08))
        if ys:
            z = np.concatenate(ys); lo = self.low = max(np.percentile(z, 3) - 4, z.max() - 55); hi = z.max() + 4
        ch.view(*ends, lo, hi); self.mark()

    # ---- the own range on the chart
    def move_edge(self, i, x):
        """The edge is dragged by its handle: within the limits and not too close to the other edge."""
        q = G.own_band(self.p, self.level.mode.value); f = 10 ** x; f = min(max(f, G.LIMITS[0]), math.floor(q["hi"] / G.CLOSEST)) if i == 0 else max(min(f, G.LIMITS[1]), math.ceil(q["lo"] * G.CLOSEST)); self.region.lines[i].setPos(math.log10(f))

    def moved(self):
        """While the range is being dragged the figures follow it; the chart itself is drawn again when it is released."""
        a, b = (10 ** v for v in self.region.getRegion()); x = G.own_band(self.p, self.level.mode.value); a = float(min(math.floor(a + 0.5), math.floor(G.LIMITS[1] / G.CLOSEST))); b = float(max(math.floor(b + 0.5), math.ceil(a * G.CLOSEST)))
        if (a, b) != (x["lo"], x["hi"]):
            self.held = True; self.level.set_band(lo=a, hi=b); self.level.refresh(); self.app.way()

    def dropped(self):
        QtCore.QTimer.singleShot(0, self.released)

    def released(self):
        if self.held:
            self.held = False; self.ch.keep = True
            try:
                self.app.changed()
            finally:
                self.ch.keep = False
        elif self.region:
            self.region.setRegion([math.log10(x) for x in G.band_of(self.p, self.level.mode.value)])      # to whole Hz

    # ---- the levels on the chart
    def sizes(self, a, b, font, names):
        """How the words fit: (the long words under the band do not fit, the names of the subs do not fit, they stand on the left of the band)."""
        vb = self.ch.getPlotItem().vb; (x0, x1), _y = vb.viewRange(); k = vb.width() / max(x1 - x0, 1e-9); w = QtGui.QFontMetricsF(font).horizontalAdvance; m = max([w(n) for n in names] or [0]) + 14; px = (math.log10(b) - math.log10(a)) * k; left = (math.log10(a) - x0) * k; right = (x1 - math.log10(b)) * k
        return px < self.ch.fontMetrics().horizontalAdvance(self.words(a, b)) + 16, px < m, right < m < left

    @staticmethod
    def words(a, b):
        return t(f"сравниваем здесь, {a:.0f}–{b:.0f} Гц", f"compared here, {a:.0f}–{b:.0f} Hz")

    def settle(self):
        """The view has changed: the words may need another place."""
        if self.place and self.place[0] != self.sizes(*self.place[1]):
            self.mark()

    def mark(self):
        """The level of every sub in the band, the difference between them and the words under it."""
        ch = self.ch; [ch.removeItem(x) for x in self.marks]; self.marks = []; self.place = None; L = self.level; p = self.p; a, b = G.band_of(p, L.mode.value); own = G.own_band(p, L.mode.value)["on"]; d = t("дБ", "dB"); got = L.curves(); u, v = math.log10(a), math.log10(b); lines = []
        add = lambda it, z: (it.setZValue(z), ch.addItem(it, ignoreBounds=True), self.marks.append(it))
        for i, s in enumerate(p.subs):
            if s["id"] in got and s["id"] in L.lv and f"sub:{s['id']}" not in ch.off():
                lines.append((L.lv[s["id"]] + p.trim.get(s["id"], 0.0), s["name"], ch.colour(f"sub:{s['id']}", B.sub_color(p, i))))
        lines.sort(); font = self.font(); font.setPointSizeF(B.pts(10)); font.setBold(True); names = [f"{name} · {y:.1f} {d}" for y, name, _c in lines]; fit = self.sizes(a, b, font, names); self.place = (fit, (a, b, font, names)); short, out, left = fit
        for n, (y, _name, col) in enumerate(lines):      # the name above the upper line and below the lower one; beside the band when it is too narrow
            add(pg.PlotDataItem([u, v], [y, y], pen=pg.mkPen(col, width=4)), 6); tx = pg.TextItem(names[n], color=col, anchor=((1.05 if left else -0.05) if out else 0, 0 if n == 0 and len(lines) > 1 else 1), fill=pg.mkBrush(B.PLOT) if out else None); tx.setFont(font); tx.setPos(v if out and not left else u, y); add(tx, 8)
        if len(lines) > 1 and lines[-1][0] - lines[0][0] >= 0.5:
            x = u + (0.5 if out else 0.42) * (v - u); y0, y1 = lines[0][0], lines[-1][0]; add(pg.PlotDataItem([x, x], [y0, y1], pen=pg.mkPen(B.FG, width=1.5)), 7); tx = pg.TextItem(f"{y1 - y0:.1f} {d}", color=B.FG, anchor=((1.12 if left else -0.12) if out else -0.12, 0.5), fill=pg.mkBrush(B.PLOT)); tx.setFont(font); tx.setPos((u if left else v) if out else x, (y0 + y1) / 2); add(tx, 9)
        if self.low is not None:
            tx = pg.TextItem(f"{a:.0f}–{b:.0f} " + t("Гц", "Hz") if short else self.words(a, b), color=B.MUTED); tx.setAnchor((0.5, 1 + 26 / max(tx.boundingRect().height(), 1) if own else 1)); tx.setPos((u + v) / 2, self.low); add(tx, 5)         # above the handles

    @staticmethod
    def shade(alpha):
        c = QtGui.QColor(B.FG); c.setAlpha(alpha); return c
