"""Running graph of the microphone: what it hears now, the last 15 seconds.

During a measurement the levels come from the measurement itself. At other times the microphone is opened only while the switch is on,
the page is visible and nobody else holds it. Nothing is recorded: only the level is kept, and only for these 15 seconds."""
from __future__ import annotations

import time

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets as W
from PySide6.QtCore import Qt

from subopt import audio_io
from subopt.levels import METER, SPAN
from . import base as B, hw as H, trouble
from .base import t, check

LOUD = -1.0          # dBFS of the peak: from here on the input is overloaded


class Ear(QtCore.QObject):
    """One microphone for all strips. It gives way to measurements and to the SPL meter."""
    changed = QtCore.Signal()

    def __init__(self, app):
        super().__init__(app); self.app = app; self.on = False; self.stream = None; self.err = None; self.strips = []; self.wait = 0.0; self.tail = np.zeros(0, np.float32)
        app.job.busy_changed.connect(lambda _b: self.sync()); self.tm = QtCore.QTimer(self, interval=60); self.tm.timeout.connect(self.step); self.tm.start()

    def switch(self, on):
        self.on = bool(on); self.err = None; self.wait = 0.0; self.sync(); self.changed.emit()

    def seen(self):
        return any(s.isVisible() for s in self.strips)

    def measuring(self):
        return self.app.job.busy() and self.app.job.mic

    def meter(self):
        w = self.app.splw; return w is not None and w.isVisible() and w.stream is not None

    def sync(self):
        """Open or close the microphone so that it matches what is needed now."""
        need = self.on and self.seen() and self.app.cfg.hw["enabled"] and not self.measuring() and not self.meter()
        if not need and self.stream is not None:
            self.close(); self.wait = time.time() + 0.3
        elif need and self.stream is None and time.time() > self.wait and not self.err:
            self.open()

    def open(self):
        hw = self.app.cfg.hw; self.tail = np.zeros(0, np.float32)
        if hw["backend"] == "sim":
            self.stream = "sim"; self.rng = np.random.default_rng(); return
        try:
            name = hw["in_dev"]; i = audio_io.find(audio_io.SoundCard.devices(), name, "max_in") if name else None
            if name and i is None:
                raise audio_io.AudioError(t(f"микрофон «{name}» не найден", f"microphone “{name}” not found"))
            self.stream = audio_io.MicStream(i, int(hw["in_ch"]) - 1, int(hw["sweep"]["fs"]), exclusive=bool(hw["exclusive"]) and not H.APO)
        except Exception as e:                      # noqa: BLE001 — the reason is written on the strip
            self.err = e; self.changed.emit()

    def close(self):
        if self.stream is not None and self.stream != "sim":
            self.stream.close()
        self.stream = None

    def feed(self, x, fs):
        """Samples → levels of 50 ms pieces."""
        x = np.concatenate([self.tail, x]); n = int(0.05 * fs); k = len(x) // n; now = time.time()
        for i in range(k):
            METER.block(x[i * n:(i + 1) * n], now - (k - 1 - i) * 0.05)
        self.tail = x[k * n:]

    def step(self):
        self.sync()
        if self.stream == "sim":
            if not METER.fresh(0.05):
                METER.block(self.rng.standard_normal(480) * 10 ** (-62 / 20))
        elif self.stream is not None:
            x = self.stream.read()
            if len(x):
                self.feed(x, self.stream.fs)
        for s in self.strips:
            if s.isVisible():
                s.tick()


class MicStrip(W.QFrame):
    def __init__(self, app):
        super().__init__(); self.setObjectName("card"); self.app = app; self.ear = app.ear; self.ear.strips.append(self); self.off = 0.0; self.how = None; self.at = 0.0; self.last = 0
        self.setMinimumHeight(92); self.setMinimumWidth(260); self.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Expanding)
        self.sw = check(t("Микрофон", "Microphone"), self.ear.on, self.ear.switch, t("Слушать микрофон и без замера. Ничего не записывается: видно только уровень за последние 15 секунд. Во время замера график идёт сам.", "Listen to the microphone outside measurements too. Nothing is recorded: only the level of the last 15 seconds is shown. During a measurement the graph runs by itself."))
        self.sw.setParent(self); self.sw.move(12, 8); self.help = B.button(t("Что делать?", "What to do?"), lambda: trouble.show(app, self.ear.err)); self.help.setParent(self); self.help.hide(); self.ear.changed.connect(self.follow); self.follow()

    def follow(self):
        self.sw.blockSignals(True); self.sw.setChecked(self.ear.on); self.sw.blockSignals(False); self.sw.adjustSize(); self.help.setVisible(self.ear.err is not None); self.help.adjustSize(); self.place(); self.update()

    def place(self):
        self.help.move(self.width() - self.help.width() - 8, 4)

    def resizeEvent(self, e):
        super().resizeEvent(e); self.place()

    def showEvent(self, e):
        super().showEvent(e); self.at = 0.0

    def tick(self):
        if time.time() - self.at > 2:               # the calibration may have changed meanwhile
            self.at = time.time(); hw = self.app.cfg.hw
            try:
                self.off, self.how = H.mic_offset(self.app.cfg, H.load_cal(hw))
            except Exception:                       # noqa: BLE001 — a broken calibration file is reported in Hardware
                self.off, self.how = 0.0, None
            self.sw.setEnabled(bool(hw["enabled"]))
        n = METER.count
        if n != self.last or METER.fresh(SPAN + 1):
            self.last = n; self.update()

    def words(self):
        """What the strip says instead of a graph or beside it."""
        if self.ear.measuring():
            return t("идёт замер", "measuring")
        if self.ear.err:
            return trouble.brief(self.ear.err)
        if not self.app.cfg.hw["enabled"]:
            return t("доступ к микрофону выключен", "microphone access is off")
        return "" if self.ear.on else t("включите, чтобы слышать комнату", "turn on to hear the room")

    def paintEvent(self, e):
        super().paintEvent(e); p = QtGui.QPainter(self); p.setRenderHint(p.RenderHint.Antialiasing); now = time.time(); q = sorted(x for x in METER.snapshot() if now - x[0] <= SPAN); w, h = self.width(), self.height(); unit = t("дБ", "dB") if self.how else "dBFS"
        r = QtCore.QRectF(40, 36, w - 40 - 92, h - 36 - 12); lo, hi = -95 + self.off, 0 + self.off; Y = lambda v: r.bottom() - (min(max(v, lo), hi) - lo) / (hi - lo) * r.height(); X = lambda a: r.right() - (now - a) / SPAN * r.width()
        f = self.font(); f.setPointSizeF(B.pts(8)); p.setFont(f); step = 20 if r.height() > 70 else 40
        for v in range(int(np.ceil(lo / step)) * step, int(hi) + 1, step):
            p.setPen(QtGui.QPen(QtGui.QColor(B.LINE), 1)); p.drawLine(QtCore.QPointF(r.left(), Y(v)), QtCore.QPointF(r.right(), Y(v))); p.setPen(QtGui.QColor(B.MUTED)); p.drawText(QtCore.QRectF(0, Y(v) - 8, r.left() - 6, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{v}".replace("-", "−"))
        s = self.words()
        if s:
            p.setPen(QtGui.QColor(B.WARN if self.ear.err else B.MUTED)); a = self.sw.geometry().right() + 12; z = w - a - 12 - (self.help.width() + 8 if self.ear.err else 0); p.drawText(QtCore.QRectF(a, 8, z, self.sw.height()), Qt.AlignmentFlag.AlignVCenter, p.fontMetrics().elidedText(s, Qt.TextElideMode.ElideRight, int(z)))
        if len(q) < 2:
            return
        runs, cur = [], [q[0]]                      # a pause is a gap in the graph
        for a in q[1:]:
            if a[0] - cur[-1][0] > 0.4:
                runs.append(cur); cur = []
            cur.append(a)
        runs.append(cur)
        for c in runs:
            if len(c) < 2:
                continue
            path = QtGui.QPainterPath(QtCore.QPointF(X(c[0][0]), Y(c[0][1] + self.off))); [path.lineTo(X(a), Y(b + self.off)) for a, b, _k in c[1:]]; area = QtGui.QPainterPath(path); area.lineTo(X(c[-1][0]), r.bottom()); area.lineTo(X(c[0][0]), r.bottom()); area.closeSubpath(); col = QtGui.QColor(B.ACC); col.setAlpha(46); p.fillPath(area, col); p.setPen(QtGui.QPen(QtGui.QColor(B.ACC), 1.6)); p.drawPath(path)
        p.setPen(QtGui.QPen(QtGui.QColor(B.BAD), 3)); over = [a for a, _b, k in q if k >= LOUD]; [p.drawLine(QtCore.QPointF(X(a), r.top()), QtCore.QPointF(X(a), r.top() + 6)) for a in over]
        live = now - q[-1][0] < 0.6; x = r.right() + 10
        if live:
            v = 10 * np.log10(np.mean([10 ** (b / 10) for a, b, _k in q if q[-1][0] - a < 0.3])) + self.off; g = QtGui.QFont(f); g.setPointSizeF(B.pts(15)); g.setBold(True); p.setFont(g); p.setPen(QtGui.QColor(B.BAD if over and now - over[-1] < 2 else B.FG)); p.drawText(QtCore.QRectF(x, r.top() - 6, 82, 24), Qt.AlignmentFlag.AlignLeft, f"{v:.0f}".replace("-", "−")); m = p.fontMetrics().horizontalAdvance(f"{v:.0f}".replace("-", "−")); p.setFont(f); p.setPen(QtGui.QColor(B.MUTED)); p.drawText(QtCore.QRectF(x + m + 4, r.top() - 1, 50, 18), Qt.AlignmentFlag.AlignLeft, unit)
        p.setFont(f)
        if over:
            p.setPen(QtGui.QColor(B.BAD)); p.drawText(QtCore.QRectF(x, r.top() + 20, 84, 16), Qt.AlignmentFlag.AlignLeft, t("перегруз", "overload"))
        if len(q) >= 40:                             # two seconds are enough to know the background
            nz = float(np.percentile([b for _a, b, _k in q], 10)) + self.off; pen = QtGui.QPen(QtGui.QColor(B.MUTED), 1, Qt.PenStyle.DashLine); p.setPen(pen); p.drawLine(QtCore.QPointF(r.left(), Y(nz)), QtCore.QPointF(r.right(), Y(nz))); p.setPen(QtGui.QColor(B.MUTED)); p.drawText(QtCore.QRectF(x, r.bottom() - 13, 84, 16), Qt.AlignmentFlag.AlignLeft, t(f"фон {nz:.0f}", f"floor {nz:.0f}").replace("-", "−"))
