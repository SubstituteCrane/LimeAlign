"""The frame of the window: the way from preparation to verification on the left, the microphone level at the top."""
from __future__ import annotations

import time

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets as W
from PySide6.QtCore import Qt

from subopt.levels import METER
from . import base as B, hw as H
from .base import t, line
from .icons import icon, pix


class Step(W.QAbstractButton):
    """One step of the way: its number or a tick, the name and one line about its state."""

    def __init__(self, n, name, last=False):
        super().__init__(); self.n = n; self.name = name; self.last = last; self.sub = ""; self.ok = None; self.small = False; self.setCheckable(True); self.setAccessibleName(name); self.setCursor(Qt.CursorShape.PointingHandCursor); self.setFocusPolicy(Qt.FocusPolicy.TabFocus); self.setMinimumHeight(48); self.setMaximumHeight(66); self.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Preferred)

    def sizeHint(self):
        return QtCore.QSize(200, 66)

    def put(self, sub, ok):
        """ok: True is done, False is not, None: nothing is known or needed."""
        if (sub, ok) != (self.sub, self.ok):
            self.sub, self.ok = sub, ok; self.setAccessibleDescription(sub); self.setToolTip(f"{self.name} · {self.key}\n{sub}"); self.update()

    def paintEvent(self, _e):
        p = QtGui.QPainter(self); p.setRenderHint(p.RenderHint.Antialiasing); C = QtGui.QColor; w, h = self.width(), self.height(); on = self.isChecked(); x, y = 25.0, min(27.0, h * 0.41); r = 12.5
        if on or self.underMouse() or self.hasFocus():
            p.setPen(QtGui.QPen(C(B.ACC)) if self.hasFocus() else Qt.PenStyle.NoPen); c = C(B.RAISE); c.setAlpha(255 if on else 110); p.setBrush(c); p.drawRoundedRect(QtCore.QRectF(0.5, 0.5, w - 1, h - 1), 8, 8)
        p.setBrush(Qt.BrushStyle.NoBrush); a, b = C(B.ACC), C(B.FAINT); a.setAlpha(150)
        if self.n > 1:
            p.setPen(QtGui.QPen(a if self.before else b, 1.6)); p.drawLine(QtCore.QPointF(x, 0), QtCore.QPointF(x, y - r - 1))
        if not self.last:
            p.setPen(QtGui.QPen(a if self.ok else b, 1.6)); p.drawLine(QtCore.QPointF(x, y + r + 1), QtCore.QPointF(x, h))
        f = self.font(); f.setBold(True); p.setFont(f); z = QtCore.QRectF(x - r, y - r, 2 * r, 2 * r)
        if on:
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(C(B.LIME)); p.drawEllipse(z); p.setPen(C("#14200a")); p.drawText(z, Qt.AlignmentFlag.AlignCenter, str(self.n))
        elif self.ok:
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(C(B.RAISE)); p.drawEllipse(z); p.drawPixmap(QtCore.QPointF(x - 7, y - 7), pix("check", B.GOOD, 14, 1.8))
        else:
            p.setPen(QtGui.QPen(C(B.FAINT), 1.4)); p.setBrush(C(B.BAR)); p.drawEllipse(z); p.setPen(C(B.MUTED)); p.drawText(z, Qt.AlignmentFlag.AlignCenter, str(self.n))
        if self.small:
            return p.end()
        L = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter; f.setPointSizeF(B.pts(11)); f.setWeight(QtGui.QFont.Weight.DemiBold if on or self.ok else QtGui.QFont.Weight.Medium); p.setFont(f); p.setPen(C(B.FG if on or self.ok else B.MUTED)); p.drawText(QtCore.QRectF(50, y - 11, w - 54, 20), L, self.name)
        f.setPointSizeF(B.pts(9)); f.setWeight(QtGui.QFont.Weight.Normal); p.setFont(f); p.setPen(C(B.MUTED)); p.drawText(QtCore.QRectF(50, y + 9, w - 54, 18), L, p.fontMetrics().elidedText(self.sub, Qt.TextElideMode.ElideRight, w - 56)); p.end()

    key = ""
    before = False                              # is the previous step done: the line above has its colour


class Rail(W.QWidget):
    """nav: page key -> its button. Two pages can belong to one step."""

    def __init__(self, app, lime, brand, steps, more, low):
        super().__init__(); self.setObjectName("rail"); self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground); self.setFixedWidth(224); self.nav = {}; self.steps = []; self.links = []; self.small = False; self.brand = brand; self.grp = W.QButtonGroup(self); v = W.QVBoxLayout(self); v.setContentsMargins(12, 0, 12, 12); v.setSpacing(0)
        top = W.QHBoxLayout(); top.setContentsMargins(9, 14, 0, 14); top.setSpacing(9); top.addWidget(lime); top.addWidget(brand); top.addStretch(1); v.addLayout(top)
        for n, (keys, name, tip) in enumerate(steps, 1):
            b = Step(n, name, n == len(steps)); b.key = tip; self.grp.addButton(b); self.steps.append(b); v.addWidget(b, 1); b.clicked.connect(lambda _=0, k=keys[0]: app.show_step(k))
            for k in keys:
                self.nav[k] = b
        v.addSpacing(10); v.addWidget(line()); v.addSpacing(10); [v.addWidget(self.link(app, *x)) for x in more]; v.addStretch(2); [v.addWidget(self.link(app, *x)) for x in low]

    def shrink(self, on):
        """In a narrow window only the signs stay, the words are in the hints."""
        if on == self.small:
            return
        self.small = on; self.brand.setVisible(not on); self.setFixedWidth(74 if on else 224)
        for b in self.steps:
            b.small = on; b.update()
        for b in self.links:
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly if on else Qt.ToolButtonStyle.ToolButtonTextBesideIcon)

    def link(self, app, k, name, pic, tip):
        b = W.QToolButton(); b.setObjectName("link"); b.setText("  " + name); b.setIcon(icon(pic, B.MUTED, B.FG)); b.setIconSize(QtCore.QSize(16, 16)); b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon); b.setCheckable(True); b.setAccessibleName(name); b.setToolTip(name + (f" · {tip}" if tip else "")); b.setFocusPolicy(Qt.FocusPolicy.TabFocus); b.setCursor(Qt.CursorShape.PointingHandCursor); b.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Fixed); b.clicked.connect(lambda _=0: app.show_page(k)); self.grp.addButton(b); self.nav[k] = b; self.links.append(b); return b

    def put(self, states):
        prev = True
        for b, (sub, ok) in zip(self.steps, states):
            b.put(sub, ok)
            if b.before != bool(prev):
                b.before = bool(prev); b.update()
            prev = ok


class Meter(W.QAbstractButton):
    """The microphone in the top line: a row of lamps and the level. A click opens the SPL meter."""
    N = 11

    def __init__(self, app):
        super().__init__(); self.app = app; self.text_ = None; self.key = None; self.off = 0.0; self.how = None; self.at = 0.0; self.setFixedHeight(32); self.setFixedWidth(152); self.setCursor(Qt.CursorShape.PointingHandCursor); self.setFocusPolicy(Qt.FocusPolicy.TabFocus); self.tm = QtCore.QTimer(self, interval=120); self.tm.timeout.connect(self.tick); self.tm.start()

    def showEvent(self, e):
        super().showEvent(e); self.at = 0.0; self.tm.start()

    def hideEvent(self, e):
        super().hideEvent(e); self.tm.stop()

    def say(self, x):
        """Words from the SPL meter window while it is open."""
        self.text_ = x or None; self.tick()

    def tick(self):
        live = METER.fresh(0.8); k = (live, self.text_, METER.count if live else 0)
        if k != self.key:
            self.key = k; self.update()

    def level(self):
        """(share of the scale, text, overload)"""
        if not METER.fresh(0.8):
            return 0.0, "", False
        if time.time() - self.at > 2:
            self.at = time.time()
            try:
                self.off, self.how = H.mic_offset(self.app.cfg, H.load_cal(self.app.cfg.hw))
            except Exception:                   # noqa: BLE001 — a broken calibration file is reported in Settings
                self.off, self.how = 0.0, None
        q = METER.snapshot(); end = max(a for a, _b, _k in q); v = 10 * np.log10(np.mean([10 ** (b / 10) for a, b, _k in q if end - a < 0.3])); return (v + 95) / 95, f"{v + self.off:.0f}".replace("-", "−") + (" " + t("дБ", "dB") if self.how else " dBFS"), any(k >= -1 for a, _b, k in q if end - a < 1.5)

    def paintEvent(self, _e):
        p = QtGui.QPainter(self); p.setRenderHint(p.RenderHint.Antialiasing); C = QtGui.QColor; h = self.height(); share, text, over = self.level()
        if self.underMouse() or self.hasFocus():
            p.setPen(QtGui.QPen(C(B.ACC)) if self.hasFocus() else Qt.PenStyle.NoPen); p.setBrush(C(B.RAISE)); p.drawRoundedRect(QtCore.QRectF(0.5, 0.5, self.width() - 1, h - 1), 6, 6)
        p.drawPixmap(QtCore.QPointF(6, h / 2 - 8), pix("mic", B.FG if text else B.MUTED, 16)); p.setPen(Qt.PenStyle.NoPen); n = round(max(0.0, min(1.0, share)) * self.N)
        for i in range(self.N):
            p.setBrush(C(B.LINE if i >= n else B.BAD if over else B.WARN if i >= self.N - 2 else B.GOOD)); p.drawRoundedRect(QtCore.QRectF(28 + 5 * i, h / 2 - 5.5, 3, 11), 1, 1)
        f = self.font(); f.setPointSizeF(B.pts(9.5)); p.setFont(f); p.setPen(C(B.BAD if over else B.FG if text else B.MUTED)); p.drawText(QtCore.QRectF(28 + 5 * self.N + 5, 0, self.width() - 92, h), Qt.AlignmentFlag.AlignVCenter, text or "SPL"); p.end()
