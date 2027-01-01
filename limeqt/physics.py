"""Bass physics: contents, search, articles, own drawings and two calculators. Everything is inside the program, no network needed."""
from __future__ import annotations

import html
import re

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets as W
from PySide6.QtCore import Qt

from . import base as B
from .base import t, label, button, row, num, frame, clear_layout
from .chart import LINES
from .physics_text import articles

C = 343.0


class Fig(W.QWidget):
    """A drawing made from formulas. The colours come from the theme."""
    H = dict(modes=250, sum=230, tools=230, place=210, box=240, xover=240)

    def __init__(self, name):
        super().__init__(); self.name = name; self.setFixedHeight(self.H[name]); self.setMinimumWidth(300)

    def paintEvent(self, _e):
        p = QtGui.QPainter(self); p.setRenderHint(p.RenderHint.Antialiasing); p.setPen(Qt.PenStyle.NoPen); p.setBrush(QtGui.QColor(B.FIELD)); p.drawRoundedRect(QtCore.QRectF(self.rect()), 6, 6); getattr(self, "f_" + self.name)(p); p.end()

    # ---- common to the charts
    def axes(self, p, x0, x1, y0, y1, xt, yt, xl="", yl="", logx=False):
        r = QtCore.QRectF(52, 14, self.width() - 70, self.height() - 52); lx = (lambda v: np.log10(v)) if logx else (lambda v: np.asarray(v, float)); a, b = lx(x0), lx(x1)
        self.X = lambda v: r.left() + (lx(v) - a) / (b - a) * r.width(); self.Y = lambda v: r.bottom() - (np.asarray(v, float) - y0) / (y1 - y0) * r.height(); self.r = r
        for v in [v for v in LINES if x0 <= v <= x1] if logx else [v for v, _s in xt]:
            x = float(self.X(v)); p.setPen(QtGui.QPen(QtGui.QColor(B.LINE), 1)); p.drawLine(QtCore.QPointF(x, r.top()), QtCore.QPointF(x, r.bottom()))
        for v, s in xt:
            x = float(self.X(v)); p.setPen(QtGui.QColor(B.MUTED)); p.drawText(QtCore.QRectF(x - 40, r.bottom() + 4, 80, 16), Qt.AlignmentFlag.AlignCenter, s)
        for v, s in yt:
            y = float(self.Y(v)); p.setPen(QtGui.QPen(QtGui.QColor(B.LINE), 1)); p.drawLine(QtCore.QPointF(r.left(), y), QtCore.QPointF(r.right(), y)); p.setPen(QtGui.QColor(B.MUTED)); p.drawText(QtCore.QRectF(0, y - 8, 46, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, s)
        p.drawText(QtCore.QRectF(r.left(), r.bottom() + 20, r.width(), 16), Qt.AlignmentFlag.AlignCenter, xl)

    def line(self, p, x, y, col, w=2.2, dash=False):
        p.save(); p.setClipRect(self.r.adjusted(0, -1, 0, 1)); p.setPen(QtGui.QPen(QtGui.QColor(col), w, Qt.PenStyle.DashLine if dash else Qt.PenStyle.SolidLine)); p.setBrush(Qt.BrushStyle.NoBrush); p.drawPolyline(QtGui.QPolygonF([QtCore.QPointF(float(a), float(b)) for a, b in zip(self.X(x), self.Y(y))])); p.restore()

    def legend(self, p, items, right=False, bottom=False):
        w = max(p.fontMetrics().horizontalAdvance(i[0]) for i in items) + 30; h = 18 * len(items) + 8; x = self.r.right() - w - 8 if right else self.r.left() + 8; y = self.r.bottom() - h - 6 if bottom else self.r.top() + 6; bg = QtGui.QColor(B.PANEL); bg.setAlpha(225); p.setPen(Qt.PenStyle.NoPen); p.setBrush(bg); p.drawRoundedRect(QtCore.QRectF(x, y, w, h), 5, 5)
        for i, (n, c, *dash) in enumerate(items):
            B.draw_mark(p, QtCore.QRectF(x + 8, y + 8 + 18 * i, 10, 10), c, bool(dash and dash[0])); p.setPen(QtGui.QColor(B.FG)); p.drawText(QtCore.QRectF(x + 24, y + 4 + 18 * i, w, 18), Qt.AlignmentFlag.AlignVCenter, n)

    # ---- drawings
    def f_modes(self, p):
        x = np.linspace(0, 1, 200); self.axes(p, 0, 1, 0, 1.08, [(0, t("стена", "wall")), (0.25, "1/4"), (1 / 3, "1/3"), (0.5, "1/2"), (0.75, "3/4"), (1, t("стена", "wall"))], [(0, t("тихо", "quiet")), (1, t("громко", "loud"))], t("Место вдоль комнаты", "Place along the room"))
        for n in (3, 2, 1):
            self.line(p, x, np.abs(np.cos(n * np.pi * x)), B.CURVES[n - 1], 2.6 if n == 1 else 2.0)
        self.legend(p, [(t(f"{n}-я мода", f"mode {n}"), B.CURVES[n - 1]) for n in (1, 2, 3)], bottom=True)

    def f_sum(self, p):
        x = np.linspace(0, 180, 361); self.axes(p, 0, 180, -15, 8, [(v, f"{v}°") for v in (0, 30, 60, 90, 120, 150, 180)], [(6, "+6"), (3, "+3"), (0, "0"), (-6, "−6"), (-12, "−12")], t("Разница фаз", "Phase difference")); r = self.r
        for a, b, c in ((0, 90, B.GOOD), (120, 180, B.BAD)):
            q = QtGui.QColor(c); q.setAlpha(26); p.fillRect(QtCore.QRectF(float(self.X(a)), r.top(), float(self.X(b) - self.X(a)), r.height()), q)
        for k, d in enumerate((0, 6, 12)):
            g = 10 ** (-d / 20); self.line(p, x, 20 * np.log10(np.abs(1 + g * np.exp(1j * np.radians(x))) + 1e-6), (B.MAIN, B.CURVES[0], B.CURVES[1])[k], 2.8 if not k else 1.8)
        self.legend(p, [(t("одинаковые сабы", "equal subs"), B.MAIN), (t("второй тише на 6 дБ", "second 6 dB quieter"), B.CURVES[0]), (t("второй тише на 12 дБ", "second 12 dB quieter"), B.CURVES[1])], bottom=True)

    def f_tools(self, p):
        f = np.geomspace(20, 150, 300); s = 1j * f / 60; ap = -np.degrees(np.unwrap(np.angle((s * s - s / 0.7 + 1) / (s * s + s / 0.7 + 1)))); ap = np.abs(ap - ap[0]) + abs(np.degrees(np.angle((s[0] ** 2 - s[0] / 0.7 + 1) / (s[0] ** 2 + s[0] / 0.7 + 1))))
        self.axes(p, 20, 150, 0, 370, [(v, str(v)) for v in (20, 30, 40, 60, 80, 100, 150)], [(v, f"{v}°") for v in (0, 90, 180, 270, 360)], t("Частота, Гц", "Frequency, Hz"), logx=True); self.line(p, f, 360 * f * 0.004, B.CURVES[0]); self.line(p, f, np.full(len(f), 180.0), B.CURVES[1]); self.line(p, f, ap, B.CURVES[2]); self.legend(p, [(t("задержка", "delay"), B.CURVES[0]), (t("полярность", "polarity"), B.CURVES[1]), ("all-pass", B.CURVES[2])])

    def f_box(self, p):
        f = np.geomspace(10, 100, 300); s = 1j * f / 35; a = 20 * np.log10(np.abs(s * s / (s * s + s / 0.71 + 1))); s = 1j * f / 25; b = 20 * np.log10(np.abs(s ** 4 / ((s * s + 0.7654 * s + 1) * (s * s + 1.8478 * s + 1))))
        self.axes(p, 10, 100, -36, 4, [(v, str(v)) for v in (10, 15, 20, 25, 35, 50, 70, 100)], [(v, str(v).replace("-", "−")) for v in (0, -12, -24, -36)], t("Частота, Гц", "Frequency, Hz"), logx=True); self.line(p, f, a, B.CURVES[0], 2.6); self.line(p, f, b, B.CURVES[1], 2.6); self.legend(p, [(t("закрытый, 12 дБ на октаву", "sealed, 12 dB per octave"), B.CURVES[0]), (t("фазоинвертор, 24 дБ на октаву", "ported, 24 dB per octave"), B.CURVES[1])], True, True)

    def f_xover(self, p):
        f = np.geomspace(25, 250, 400); s = 1j * f / 80; d = (s * s + np.sqrt(2) * s + 1) ** 2; lo, hi = 1 / d, s ** 4 / d; L = lambda h: 20 * np.log10(np.abs(h) + 1e-6)
        self.axes(p, 25, 250, -24, 6, [(v, str(v)) for v in (25, 40, 60, 80, 120, 200)], [(v, str(v).replace("-", "−")) for v in (0, -6, -12, -24)], t("Частота, Гц", "Frequency, Hz"), logx=True); self.line(p, f, L(lo), B.CURVES[0], 1.5, True); self.line(p, f, L(hi), B.CURVES[1], 1.5, True); self.line(p, f, L(lo + hi), B.GOOD, 2.8); self.line(p, f, L(lo * np.exp(1j * np.radians(150)) + hi), B.BAD, 2.4)
        self.legend(p, [(t("сабы", "subs"), B.CURVES[0], True), (t("колонки", "speakers"), B.CURVES[1], True), (t("сумма в такт", "sum in step"), B.GOOD), (t("сумма, 150°", "sum, 150° apart"), B.BAD)], bottom=True)

    def f_place(self, p):
        plans = [(t("один в углу", "one, corner"), [(0.06, 0.05)]), (t("два, середины", "two, midpoints"), [(0.5, 0.05), (0.5, 0.95)]), (t("два, четверти", "two, quarters"), [(0.25, 0.05), (0.75, 0.05)]), (t("четыре, середины", "four, midpoints"), [(0.5, 0.05), (0.5, 0.95), (0.05, 0.5), (0.95, 0.5)]), (t("четыре, углы", "four, corners"), [(0.06, 0.05), (0.94, 0.05), (0.06, 0.95), (0.94, 0.95)])]
        n = len(plans); g = self.width() / n; w = min(g - 18, 140); h = min(self.height() - 48, w * 1.25); w = h / 1.25
        for i, (name, subs) in enumerate(plans):
            x, y = g * i + (g - w) / 2, 14.0; p.setPen(QtGui.QPen(QtGui.QColor(B.MUTED), 2)); p.setBrush(QtGui.QColor(B.PANEL)); p.drawRect(QtCore.QRectF(x, y, w, h)); p.setPen(QtGui.QPen(QtGui.QColor(B.CURVES[0]), 3)); p.drawLine(QtCore.QPointF(x + w * 0.33, y + 5), QtCore.QPointF(x + w * 0.67, y + 5)); p.setPen(Qt.PenStyle.NoPen); p.setBrush(QtGui.QColor(B.CROSS))
            for a in (0.32, 0.5, 0.68):
                p.drawEllipse(QtCore.QPointF(x + w * a, y + h * 0.64), 4, 4)
            p.setBrush(QtGui.QColor(B.WARN)); k = max(8.0, w * 0.11); [p.drawRoundedRect(QtCore.QRectF(min(max(x + w * a - k / 2, x + 2), x + w - k - 2), min(max(y + h * b - k / 2, y + 9 if b < 0.1 and abs(a - 0.5) < 0.2 else y + 2), y + h - k - 2), k, k), 2, 2) for a, b in subs]
            p.setPen(QtGui.QColor(B.FG)); p.drawText(QtCore.QRectF(g * i, y + h + 6, g, 20), Qt.AlignmentFlag.AlignCenter, p.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, int(g - 4)))


class RoomCalc(W.QWidget):
    def __init__(self):
        super().__init__(); f, a = frame(t("Калькулятор комнаты", "Room calculator"), (12, 10, 12, 10)); o = W.QVBoxLayout(self); o.setContentsMargins(0, 0, 0, 0); o.addWidget(f); m = t(" м", " m"); self.q = [num(v, 1, 30, 2, m, 0.1) for v in (5, 4, 2.6)]; self.rt = num(0.5, 0.1, 3, 2, t(" с", " s"), 0.05, tip=t("Время затухания T60. В жилой комнате обычно 0,3–0,6 с.", "Decay time T60. Usually 0.3–0.6 s in a living room.")); names = (t("Длина", "Length"), t("Ширина", "Width"), t("Высота", "Height")); it = []
        for n, w in zip(names, self.q):
            it += [label(n, "muted"), w]
        a.addLayout(row(*it, label("T60", "muted"), self.rt, None)); self.out = label("", None, True); a.addWidget(self.out); [w.valueChanged.connect(lambda _v: self.calc()) for w in (*self.q, self.rt)]; self.names = names; self.calc()

    def calc(self):
        L = [w.value() for w in self.q]; hz = t("Гц", "Hz"); t_ = [f"<b>{n}</b>: " + ", ".join(f"{k * C / 2 / v:.0f}" for k in range(1, 9) if k * C / 2 / v <= 200) + f" {hz}" for n, v in zip(self.names, L)]; m = sorted((k * C / 2 / v, n, k) for n, v in zip(self.names, L) for k in range(1, 9) if k * C / 2 / v <= 150); near = [f"{(a[0] + b[0]) / 2:.0f}" for a, b in zip(m, m[1:]) if b[0] / a[0] < 1.05]
        t_.append(t(f"Частота Шрёдера около {2000 * (self.rt.value() / np.prod(L)) ** 0.5:.0f} Гц: ниже неё правят отдельные моды.", f"Schroeder frequency about {2000 * (self.rt.value() / np.prod(L)) ** 0.5:.0f} Hz: below it single modes rule.")); t_.append((t("Моды разных стен совпадают около ", "Modes of different walls coincide near ") + ", ".join(near) + f" {hz}: " + t("там вероятен сильный горб.", "a strong peak is likely there.")) if near else t("Совпадающих мод разных стен нет: это хорошо.", "No coinciding modes of different walls: that is good.")); self.out.setText("<br>".join(t_))


class DistCalc(W.QWidget):
    def __init__(self):
        super().__init__(); f, a = frame(t("Расстояние, задержка, фаза", "Distance, delay, phase"), (12, 10, 12, 10)); o = W.QVBoxLayout(self); o.setContentsMargins(0, 0, 0, 0); o.addWidget(f); self.lock = False; self.d, self.ms, self.f = num(1, -50, 50, 2, t(" м", " m"), 0.1), num(2.92, -150, 150, 2, t(" мс", " ms"), 0.1), num(50, 10, 300, 0, t(" Гц", " Hz"), 5); self.out = label("", None, True); a.addLayout(row(label(t("Разница пути", "Path difference"), "muted"), self.d, label("=", "muted"), self.ms, label(t("на частоте", "at"), "muted"), self.f, None)); a.addWidget(self.out)
        self.d.valueChanged.connect(lambda _v: self.sync(self.ms, self.d.value() / C * 1000)); self.ms.valueChanged.connect(lambda _v: self.sync(self.d, self.ms.value() / 1000 * C)); self.f.valueChanged.connect(lambda _v: self.calc()); self.calc()

    def sync(self, w, v):
        if not self.lock:
            self.lock = True; w.setValue(v); self.lock = False; self.calc()

    def calc(self):
        a = abs(360 * self.f.value() * self.ms.value() / 1000); w = a % 360; w = min(w, 360 - w); g = 20 * np.log10(max(1e-3, 2 * abs(np.cos(np.radians(w) / 2)))); s = f"{g:+.1f}".replace("-", "−")
        self.out.setText(t(f"Фаза расходится на {a:.0f}°" + (f", это то же, что {w:.0f}°" if a > 180.5 else "") + f". Два одинаковых саба вместе: <b>{s} дБ</b> к одному.", f"The phase differs by {a:.0f}°" + (f", the same as {w:.0f}°" if a > 180.5 else "") + f". Two equal subs together: <b>{s} dB</b> versus one."))


class Sheet(W.QWidget):
    """Article sheet: its height always follows the content, otherwise in a narrow window drawings and tables would overlap."""

    def fit(self):
        h = self.layout().totalHeightForWidth(self.width()) if self.layout() else 0
        if h > 0 and h != self.minimumHeight():
            self.setMinimumHeight(h)

    def resizeEvent(self, e):
        super().resizeEvent(e); self.fit()


def plain(blocks):
    """The whole text of an article as one string, for the search."""
    out = []
    for b in blocks:
        out.append(b if isinstance(b, str) else " ".join(b[1]) if b[0] == "b" else " ".join(b[1]) + " " + " ".join(" ".join(r) for r in b[2]) if b[0] == "tab" else b[2] if b[0] == "fig" else "")
    return " ".join(out)


class PhysicsView(W.QWidget):
    def __init__(self, go):
        super().__init__(); self.go = go; self.items = articles(); self.cur = "start"; h = W.QHBoxLayout(self); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(10); left = W.QWidget(); left.setFixedWidth(270); v = W.QVBoxLayout(left); v.setContentsMargins(0, 4, 0, 4); v.setSpacing(8); h.addWidget(left)
        self.find = W.QLineEdit(); self.find.setPlaceholderText(t("Поиск", "Search")); self.find.setClearButtonEnabled(True); self.find.textChanged.connect(lambda _x: self.filter()); v.addWidget(self.find); self.toc = W.QListWidget(); self.toc.setWordWrap(True); self.toc.setTextElideMode(Qt.TextElideMode.ElideNone); self.toc.setResizeMode(W.QListView.ResizeMode.Adjust); self.toc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff); self.toc.setStyleSheet(f"QListWidget {{ background: {B.PANEL}; border: 1px solid {B.LINE}; border-radius: 6px; outline: 0; }} QListWidget::item {{ padding: 8px 8px; }}"); self.toc.currentItemChanged.connect(lambda it, _p: it and self.show_(it.data(Qt.ItemDataRole.UserRole))); v.addWidget(self.toc, 1); self.none = label(t("Ничего не нашлось.", "Nothing found."), "muted"); v.addWidget(self.none)
        self.sc = W.QScrollArea(); self.sc.setWidgetResizable(True); self.sc.setFrameShape(W.QFrame.Shape.NoFrame); self.sc.setStyleSheet(f"QScrollArea {{ background: {B.BG}; }}"); w = self.sheet = Sheet(); w.setObjectName("page"); self.sc.setWidget(w); h.addWidget(self.sc, 1); self.v = W.QVBoxLayout(w); self.v.setContentsMargins(0, 4, 6, 4); self.v.setSpacing(10); self.filter()

    def words(self):
        return [x for x in self.find.text().lower().replace("ё", "е").split() if len(x) > 1]

    def filter(self):
        ws = self.words(); self.toc.blockSignals(True); self.toc.clear()
        hits = []
        for k, (i, n, a, b, _g) in enumerate(self.items):
            txt = (n + " " + plain(a) + " " + plain(b)).lower().replace("ё", "е")
            if all(re.search(r"\b" + re.escape(x), txt) for x in ws):       # a word is matched from its beginning: "port" does not find "transport"
                hits.append((-sum(len(re.findall(r"\b" + re.escape(x), txt)) + 5 * (x in n.lower()) for x in ws), k, i, n))
        for _s, _k, i, n in sorted(hits):
            it = W.QListWidgetItem(n); it.setData(Qt.ItemDataRole.UserRole, i); it.setSizeHint(QtCore.QSize(0, self.toc.fontMetrics().boundingRect(0, 0, 222, 200, Qt.TextFlag.TextWordWrap, n).height() + 18)); self.toc.addItem(it)
        ids = [self.toc.item(k).data(Qt.ItemDataRole.UserRole) for k in range(self.toc.count())]; self.none.setVisible(not ids)
        if ids:
            i = ids[0] if ws or self.cur not in ids else self.cur; self.toc.setCurrentRow(ids.index(i))
        self.toc.blockSignals(False)
        if ids:
            self.show_(i)

    def open(self, i):
        self.cur = i; self.find.clear(); self.filter()

    def rich(self, s):
        """Text with the found words highlighted."""
        ws = self.words(); s = html.escape(s)
        if ws:
            c = QtGui.QColor(B.ACC); pat = "|".join(re.escape(html.escape(x)).replace("е", "[её]") for x in ws); s = re.sub(f"(?i)(?<!&)\\b({pat})", lambda m: f"<span style='background-color:{c.name()}; color:{B.BG}'>{m.group(0)}</span>", s)
        return s

    def para(self, s, css=""):
        x = W.QLabel(); x.setWordWrap(True); x.setTextFormat(Qt.TextFormat.RichText); x.setText(f"<div style='line-height:140%; {css}'>{s}</div>"); x.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse); return x

    def blocks(self, lay, bl):
        for b in bl:
            if isinstance(b, str):
                lay.addWidget(self.para(self.rich(b)))
            elif b[0] == "b":
                lay.addWidget(self.para("<table cellspacing='0' cellpadding='3'>" + "".join(f"<tr><td valign='top' style='color:{B.ACC}'>•&nbsp;</td><td>{self.rich(x)}</td></tr>" for x in b[1]) + "</table>"))
            elif b[0] == "tab":
                th = "".join(f"<td style='color:{B.MUTED}; border-bottom:1px solid {B.LINE}'>{self.rich(x)}</td>" for x in b[1]); tr_ = "".join(f"<tr{f' bgcolor={B.FIELD}' if k % 2 == 0 else ''}>" + "".join(f"<td valign='top'>{'<b>' if j == 0 else ''}{self.rich(x)}{'</b>' if j == 0 else ''}</td>" for j, x in enumerate(r)) + "</tr>" for k, r in enumerate(b[2])); lay.addWidget(self.para(f"<table width='100%' cellspacing='0' cellpadding='7'><tr>{th}</tr>{tr_}</table>"))
            elif b[0] == "fig":
                lay.addWidget(Fig(b[1])); lay.addWidget(self.para(self.rich(b[2]), f"color:{B.MUTED}"))
            elif b[0] == "calc":
                lay.addWidget(RoomCalc() if b[1] == "room" else DistCalc())

    def show_(self, i):
        self.cur = i; clear_layout(self.v); k = next(n for n, x in enumerate(self.items) if x[0] == i); _i, name, short, more, go = self.items[k]; x = label(name, "big"); x.setWordWrap(True); self.v.addWidget(x); f, a = frame(t("Коротко", "In short"), (16, 12, 16, 14)); a.setSpacing(10); self.blocks(a, short); self.v.addWidget(f)
        if more:
            f, a = frame(t("Подробнее", "In detail"), (16, 12, 16, 14)); a.setSpacing(10); self.blocks(a, more); self.v.addWidget(f)
        nx = self.items[k + 1] if k + 1 < len(self.items) else None; bt = [button(n, lambda q=q: self.go(q)) for n, q in go]
        if nx:
            bt.append(button(t("Дальше: ", "Next: ") + nx[1], lambda q=nx[0]: self.open(q), "go"))
        self.v.addLayout(row(*bt, None)); self.v.addStretch(1); self.sheet.setMinimumHeight(0); QtCore.QTimer.singleShot(0, lambda: (self.sheet.fit(), self.sc.verticalScrollBar().setValue(0)))


def ask(app, article, tip=None):
    """The "?" sign on a page: opens the right article."""
    x = button("?", lambda: app.show_physics(article), tip=tip or t("Что это значит: открыть статью в «Помощи»", "What this means: open the article in Help")); x.setFixedWidth(30); return x
