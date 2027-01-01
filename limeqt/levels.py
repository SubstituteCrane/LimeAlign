"""Levels: how loud the subs are now and what matching will change. The measuring itself and the choice are in meas.LevelPanel."""
from __future__ import annotations

import math

import numpy as np
import pyqtgraph as pg
from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt

from subopt import dsp, gainmatch as G
from . import base as B, hw as H
from .chart import Chart
from .base import t, label, button, DockPage


class LevelsPage(DockPage):
    def __init__(self, app):
        super().__init__(app); self.level = L = app.pages["meas"].level; c = W.QWidget(); c.setObjectName("page"); v = W.QVBoxLayout(c); v.setContentsMargins(24, 16, 24, 8); v.setSpacing(12)
        v.addLayout(self.head(t("Уровни", "Levels"), L.mode)); h = W.QHBoxLayout(); h.setSpacing(28); v.addLayout(h, 1); self.setCentralWidget(c)
        self.ch = Chart(t("дБ", "dB"), t("дБ", "dB"), key="levels", smooth=12); self.ch.on_change = self.draw; h.addWidget(self.ch, 1); sc = W.QScrollArea(); sc.setWidgetResizable(True); sc.setFrameShape(W.QFrame.Shape.NoFrame); sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff); sc.setFixedWidth(330); sc.setStyleSheet(f"QScrollArea {{ background: {B.BG}; }}"); L.setObjectName("page"); sc.setWidget(L); h.addWidget(sc)
        self.b_do = button(t("Выровнять", "Match"), L.act); self.b_next = button(t("Дальше: замеры", "Next: measurements"), self.on); self.foot(L.run, self.b_do, self.b_next, hint=L.note); L.shown = self.show_

    def on(self):
        self.app.pages["mic"].kind.set("meas"); self.app.show_page("mic")

    def refresh(self):
        self.level.refresh()

    def gap(self):
        """How far apart the subs play now, dB; None: not known."""
        L = self.level; p = self.p; v = [L.lv[s["id"]] + p.trim.get(s["id"], 0.0) for s in p.subs if s["id"] in L.lv]; return max(v) - min(v) if L.var else None

    def show_(self):
        """The panel has new figures."""
        L = self.level; p = self.p; free = not self.app.job.busy(); auto = H.auto_dsp(self.app); g = self.gap(); k = L.choice(); d = k == "own" or bool(L.var) and L.differs(L.var[k]); one = len(p.subs) < 2
        L.run.setText(t("Замерить ещё раз", "Measure again") if L.var else t("Замерить все сабы", "Measure all subs")); self.b_do.setVisible(not one and (bool(L.var) or k == "own")); self.b_do.setEnabled(free and d); self.b_next.setEnabled(free)
        ready = one or bool(p.matched) or g is not None and g < 0.5; self.prime(self.b_do if self.b_do.isVisibleTo(self.acts) and d and not (ready and k != "own" and g is not None and g < 0.5) else L.run if auto and not L.var and not ready else self.b_next)
        if one:
            x = t("Саб один, выравнивать нечего.", "There is one sub, nothing to match.")
        elif g is None:
            x = t("Сначала нужно узнать, насколько громко играет каждый саб.", "First, find out how loud each sub plays.")
        elif g < 0.5:
            x = t("Сабы играют одинаково громко.", "The subs are equally loud.")
        else:
            v = {s["name"]: L.lv[s["id"]] + p.trim.get(s["id"], 0.0) for s in p.subs}; n = max(v, key=v.get); x = t(f"{n} громче на {g:.1f} дБ. Если не выровнять, фильтры уйдут на разницу громкости.", f"{n} is {g:.1f} dB louder. Unmatched, the filters are spent on the difference in level.")
        self.say_sub(x); self.draw()

    def draw(self):
        ch = self.ch; ch.reset(); L = self.level; p = self.p; near = L.mode.value == "near"; a, b = G.BAND if near else (float(G.SEAT[0]), float(G.SEAT[-1])); ys = []; got = L.curves(); d = t("дБ", "dB")
        q = pg.LinearRegionItem((math.log10(a), math.log10(b)), brush=pg.mkBrush(self.shade()), pen=pg.mkPen(None), movable=False); q.setZValue(-8); ch.addItem(q, ignoreBounds=True); lines = []
        for i, s in enumerate(p.subs):
            x = got.get(s["id"]); col = ch.colour(f"sub:{s['id']}", B.sub_color(p, i))
            if x is None:
                continue
            f = dsp.log_grid(max(10, x[0][0]), min(300, x[0][-1]), 48); ys.append(ch.response(f, dsp.interp_complex(x[0], x[1], f), s["name"], col, 1.6, alpha=0.6, shift=x[2], key=f"sub:{s['id']}"))
            if s["id"] in L.lv and f"sub:{s['id']}" not in ch.off():
                y = L.lv[s["id"]] + p.trim.get(s["id"], 0.0); it = pg.PlotDataItem([math.log10(a), math.log10(b)], [y, y], pen=pg.mkPen(col, width=4)); it.setZValue(6); ch.addItem(it, ignoreBounds=True); lines.append((y, s["name"], col))
        lines.sort(); font = self.font(); font.setPointSizeF(10); font.setBold(True)
        for n, (y, name, col) in enumerate(lines):      # the name above the upper line and below the lower one
            tx = pg.TextItem(f"{name} · {y:.1f} {d}", color=col, anchor=(0, 0 if n == 0 and len(lines) > 1 else 1)); tx.setFont(font); tx.setPos(math.log10(a), y); tx.setZValue(8); ch.addItem(tx, ignoreBounds=True)
        if len(lines) > 1 and lines[-1][0] - lines[0][0] >= 0.5:
            x = math.log10(a) + 0.42 * math.log10(b / a); y0, y1 = lines[0][0], lines[-1][0]; ln = pg.PlotDataItem([x, x], [y0, y1], pen=pg.mkPen(B.FG, width=1.5)); ln.setZValue(7); ch.addItem(ln, ignoreBounds=True); tx = pg.TextItem(f"{y1 - y0:.1f} {d}", color=B.FG, anchor=(-0.12, 0.5), fill=pg.mkBrush(B.PLOT)); tx.setFont(font); tx.setPos(x, (y0 + y1) / 2); tx.setZValue(9); ch.addItem(tx, ignoreBounds=True)
        if ys:
            z = np.concatenate(ys); lo = max(np.percentile(z, 3) - 4, z.max() - 55); tx = pg.TextItem(t(f"сравниваем здесь, {a:.0f}–{b:.0f} Гц", f"compared here, {a:.0f}–{b:.0f} Hz"), color=B.MUTED, anchor=(0.5, 1)); tx.setPos((math.log10(a) + math.log10(b)) / 2, lo); ch.addItem(tx, ignoreBounds=True); ch.view(15, 150, lo, z.max() + 4)
        else:
            ch.view(15, 150, 50, 100)

    @staticmethod
    def shade():
        from PySide6 import QtGui
        c = QtGui.QColor(B.FG); c.setAlpha(12); return c
