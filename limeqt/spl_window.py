"""SPL meter: a separate window on top of the program. Shows what reaches the microphone right now."""
from __future__ import annotations

import collections
import math
import time

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtWidgets as W
from PySide6.QtCore import Qt

from subopt import audio_io
from subopt.i18n import tr
from subopt.spl import SplEngine
from . import base as B, hw as H
from .chart import Chart
from .base import t, label, button, row, check, num, combo, frame, Segments


class Bar(W.QWidget):
    """Level bar with a mark of the maximum."""

    def __init__(self):
        super().__init__(); self.setFixedHeight(14); self.v = self.m = None; self.lo, self.hi = 30.0, 120.0

    def set(self, v, m):
        self.v, self.m = v, m; self.update()

    def paintEvent(self, _e):
        from PySide6 import QtGui
        p = QtGui.QPainter(self); p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing); w, h = self.width(), self.height()
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(QtGui.QColor(B.FIELD)); p.drawRoundedRect(0, 0, w, h, 5, 5)
        if self.v is None:
            return
        x = lambda v: max(0.0, min(1.0, (v - self.lo) / (self.hi - self.lo))) * w
        p.setBrush(QtGui.QColor(B.LIME)); p.drawRoundedRect(QtCore.QRectF(0, 0, x(self.v), h), 5, 5)
        p.setBrush(QtGui.QColor(B.FG)); p.drawRect(QtCore.QRectF(min(w - 2, x(self.m)), 0, 2, h))


class SplWindow(W.QDialog):
    def __init__(self, app):
        super().__init__(app, Qt.WindowType.Window)
        self.app = app; self.cfg = app.cfg; self.setWindowTitle(t("SPL-метр · ", "SPL meter · ") + B.APP); self.setObjectName("page"); self.resize(860, 560)
        self.stream = None; self.eng = None; self.q = collections.deque(maxlen=600); self.w8, self.tau = "C", "S"; self.k = 0
        v = W.QVBoxLayout(self); v.setContentsMargins(12, 12, 12, 12); v.setSpacing(8)
        # --- access
        self.gate, g = frame(); g.addWidget(label(t("Доступ к микрофону пока выключен. Метр только показывает уровень и ничего не записывает на диск.",
                                                    "Microphone access is off. The meter only shows the level and writes nothing to disk."), wrap=True))
        g.addLayout(row(button(t("Включить микрофон", "Turn the microphone on"), self.allow, "go"), None)); v.addWidget(self.gate)
        self.body = W.QWidget(); v.addWidget(self.body, 1); h = W.QHBoxLayout(self.body); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(8)
        left, L = frame(); left.setFixedWidth(312); h.addWidget(left)
        self.big = label("—"); self.big.setStyleSheet("font-size: 46pt; font-weight: 700;"); self.unit = label("дБ", "h")
        L.addLayout(row(self.big, self.unit, None)); self.bar = Bar(); L.addWidget(self.bar)
        self.trust = label("", "muted", True); L.addWidget(self.trust)
        s1 = Segments([("A", "A"), ("C", "C"), ("Z", "Z")], self.w8); s2 = Segments([("F", "Fast"), ("S", "Slow")], self.tau)
        s1.changed.connect(lambda k: self.pick("w8", k)); s2.changed.connect(lambda k: self.pick("tau", k)); L.addLayout(row(s1, None, s2)); self.s1, self.s2 = s1, s2
        gr = W.QGridLayout(); self.st = {}
        for i, (k, n, tip) in enumerate((("leq", "Leq", t("средний уровень с момента сброса", "average since reset")), ("max", t("Максимум", "Max"), ""),
                                         ("min", t("Минимум", "Min"), ""), ("peak", t("Пик", "Peak"), t("наибольший мгновенный пик", "highest instantaneous peak")))):
            a = label(n, "muted"); a.setToolTip(tip); self.st[k] = label("—", "h"); gr.addWidget(a, i // 2, i % 2 * 2); gr.addWidget(self.st[k], i // 2, i % 2 * 2 + 1)
        L.addLayout(gr); self.since = label("", "muted")
        L.addLayout(row(self.since, None, button(t("Сбросить", "Reset"), lambda: self.eng and self.eng.reset())))
        L.addStretch(1)
        L.addWidget(label(t("Калибровка по внешнему прибору", "Calibrate with an external meter"), "h"))
        L.addWidget(label(t("Включите ровный звук, лучше тестовый шум ресивера около 75 дБ. Поставьте прибор рядом с микрофоном, режим C и Slow.",
                            "Play a steady sound, ideally the receiver's test noise near 75 dB. Hold the meter next to the microphone, set to C and Slow."), "muted", True))
        self.shown = num(75, 30, 130, 1, t(" дБ", " dB"), 0.1)
        self.shown.setToolTip(t("Что показывает внешний прибор", "What the external meter shows"))
        self.cal_btn = button(t("Подогнать", "Match"), self.calibrate, "go"); L.addLayout(row(self.shown, self.cal_btn))
        self.cal_msg = label("", "muted", True); self.cal_msg.setMinimumHeight(34); L.addWidget(self.cal_msg)
        r = W.QVBoxLayout(); r.setSpacing(8); h.addLayout(r, 1)
        c1, a = frame(t("Последняя минута", "Last minute"), (10, 8, 10, 8)); d = t("дБ", "dB")
        self.hist = Chart("", d, logx=False, xunit=t("с", "s"), key="spl.level"); a.addWidget(self.hist); r.addWidget(c1, 2)
        c2, a = frame(None, (10, 8, 10, 8)); self.rng = Segments([("bass", t("Бас", "Bass")), ("full", t("Весь диапазон", "Full range"))], "bass")
        self.rng.changed.connect(lambda _k: self.view())
        a.addLayout(row(label(t("Спектр сейчас, полосы 1/12 октавы", "Spectrum now, 1/12-octave bands"), "h"), None, self.rng)); self.spec = Chart("", d, key="spl.spec", marks=False); a.addWidget(self.spec); r.addWidget(c2, 3)
        self.top = check(t("Поверх других окон", "Keep on top"), self.cfg.flags.get("spl_top", True), self.set_top)
        self.dev = label("", "muted"); v.addLayout(row(self.dev, None, self.top))
        self.set_top(self.top.isChecked())
        self.c_h = self.hist.curve([-60, 0], [0, 0], t("Уровень", "Level"), B.ACC, 2.0, key="level"); self.c_s = self.spec.curve([10, 20], [0, 0], t("Спектр", "Spectrum"), B.ACC, 2.0, key="spec"); self.hist.on_change = self.spec.on_change = self.recolour
        self.tm = QtCore.QTimer(self, interval=50); self.tm.timeout.connect(self.tick); app.job.busy_changed.connect(self.job_changed)
        self.view()

    def recolour(self):
        """These two curves are updated in place many times a second: the look is applied to them directly."""
        for ch, c, k in ((self.hist, self.c_h, "level"), (self.spec, self.c_s, "spec")):
            c.setPen(pg.mkPen(ch.colour(k, B.ACC), width=2.0)); ch.drawn[0]["color"] = ch.colour(k, B.ACC)

    # ---- microphone
    def set_top(self, on):
        vis = self.isVisible(); self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, on); self.cfg.flags["spl_top"] = bool(on); self.cfg.save()
        if vis:
            self.show()

    def allow(self):
        self.cfg.hw["enabled"] = True; self.cfg.save(); self.app.hw_changed(); self.open_mic()

    def showEvent(self, e):
        super().showEvent(e)
        if self.eng is None or self.stream is None:
            self.open_mic()

    def open_mic(self):
        self.app.ear.close(); self.app.ear.wait = time.time() + 0.5; self.close_mic(); hw = self.cfg.hw; self.gate.setVisible(not hw["enabled"]); self.body.setVisible(bool(hw["enabled"]))
        if not hw["enabled"]:
            return
        self.cal = H.load_cal(hw); self.off, self.how = H.mic_offset(self.cfg, self.cal); self.err = ""
        fs = int(hw["sweep"]["fs"])
        if self.eng is None or self.eng.fs != fs or getattr(self, "eng_cal", "") != H.cal_file(hw):
            self.eng = SplEngine(fs, self.cal, self.off); self.eng_cal = H.cal_file(hw)
        self.eng.offset = self.off; self.q.clear()
        if hw["backend"] == "sim":
            self.stream = "sim"; self.rng_ = np.random.default_rng(); self.last = time.time(); self.pink = np.zeros(7)
        elif not self.app.job.busy() or not self.app.job.mic:
            try:
                devs = audio_io.SoundCard.devices(); name = hw["in_dev"]
                i = audio_io.find(devs, name, "max_in") if name else None
                if name and i is None:
                    raise audio_io.AudioError(t(f"микрофон «{name}» не найден", f"microphone “{name}” not found"))
                self.stream = audio_io.MicStream(i, int(hw["in_ch"]) - 1, fs, exclusive=bool(hw["exclusive"]) and not H.APO)
            except Exception as e:              # noqa: BLE001
                self.err = tr(str(e))
        audio_io.TAP = self.tap
        name = t("симулятор (проверочный шум)", "simulator (test noise)") if hw["backend"] == "sim" else (hw["in_dev"] or t("вход по умолчанию", "default input"))
        self.dev.setText(t("Микрофон: ", "Microphone: ") + name + (f"  ·  {self.err}" if self.err else "")); self.show_trust(); self.tm.start()

    def close_mic(self):
        self.tm.stop(); audio_io.TAP = None
        if self.stream is not None and self.stream != "sim":
            self.stream.close()
        self.stream = None

    def tap(self, x, fs):
        if self.eng is not None and fs == self.eng.fs and self.stream != "sim":
            self.q.append(np.asarray(x, np.float32))

    def job_changed(self, on):
        """During a sweep the microphone is opened by the measurement, and the meter listens to the same samples."""
        if not self.isVisible() or self.stream == "sim" or not self.app.job.mic:
            return
        if on:
            if self.stream is not None:
                self.stream.close(); self.stream = None
        else:
            QtCore.QTimer.singleShot(200, lambda: self.isVisible() and self.open_mic())

    def closeEvent(self, e):
        self.close_mic(); self.app.spl_text(None); super().closeEvent(e)

    def reject(self):
        self.close()

    # ---- readings
    def pick(self, a, k):
        setattr(self, a, k)

    def show_trust(self):
        c = self.cfg.mic.get(self.cfg.hw["in_dev"] or "default")
        self.unit.setText(t("дБ SPL", "dB SPL") if self.how else "dBFS")
        if self.how == "meter":
            self.trust.setText(t(f"Откалибровано по прибору {c['date']}. Не меняйте громкость записи в системе.", f"Matched to a meter on {c['date']}. Do not change the system recording volume."))
        elif self.how == "file":
            self.trust.setText(t("Примерно: по файлу микрофона. Точно будет после калибровки по внешнему прибору.", "Approximate: from the microphone file. Accurate after matching an external meter."))
        else:
            self.trust.setText(t("Без калибровки: относительный уровень.", "Not calibrated: relative level."))
        self.trust.setStyleSheet(f"color: {B.GOOD if self.how == 'meter' else B.WARN};")
        z = 0 if self.how else -100
        self.bar.lo, self.bar.hi = 30 + z, 120 + z; self.view()

    def view(self):
        z = 0 if getattr(self, "how", None) else -110
        self.hist.view(-60, 0, 30 + z, 110 + z)
        self.spec.view(*((10, 300) if self.rng.value == "bass" else (20, 20000)), 10 + z, 110 + z)

    def tick(self):
        if self.stream == "sim":
            now = time.time(); n = min(int((now - self.last) * self.eng.fs), self.eng.fs); self.last = now
            x = self.rng_.standard_normal(n); y = np.fft.irfft(np.fft.rfft(x) / np.sqrt(np.arange(n // 2 + 1) + 2.0), n) if n > 8 else x
            x = 10 ** (-24 / 20) * y / (np.sqrt(np.mean(y ** 2)) + 1e-9) if n > 8 else x * 0
        else:
            xs = [self.q.popleft() for _ in range(len(self.q))]
            if self.stream is not None:
                xs.append(self.stream.read())
            x = np.concatenate(xs) if xs else np.zeros(0)
        if len(x) and not (self.app.job.busy() and self.app.job.mic) and self.stream != "sim":          # the strips on the pages listen to the same microphone
            self.app.ear.feed(x, self.eng.fs)
        if not len(x) or not self.eng.push(x):
            return
        r = self.eng.read(self.w8, self.tau)
        if r is None:
            return
        self.big.setText(f"{r['L']:.1f}"); self.big.setStyleSheet(f"font-size: 46pt; font-weight: 700; color: {B.BAD if r['clip'] else B.FG};")
        self.bar.set(r["L"], r["max"]); s = int(r["seconds"])
        for k, w in self.st.items():
            w.setText("—" if r[k] is None else f"{r[k]:.1f}")
        self.since.setText(t("Перегруз входа: убавьте звук", "Input overload: turn it down") if r["clip"] else t(f"с момента сброса {s // 60}:{s % 60:02d}", f"since reset {s // 60}:{s % 60:02d}"))
        self.app.spl_text(f"{r['L']:.0f} " + (t("дБ", "dB") if self.how else "dBFS"))
        self.k += 1
        if self.k % 2 == 0:
            a, b = self.eng.history(self.w8, self.tau)
            if len(a) > 1:
                self.c_h.setData(a, b); self.hist.lines[0] = (self.hist.lines[0][0], a, b, self.hist.drawn[0]["color"])
            f, y = self.eng.spectrum(); self.c_s.setData(np.log10(f), y); self.spec.lines[0] = (self.spec.lines[0][0], f, y, self.spec.drawn[0]["color"])

    def calibrate(self):
        if self.eng is None:
            return
        try:
            off, swing = self.eng.calibrate(self.shown.value(), "C")
        except ValueError as e:
            self.cal_msg.setText({"wait": t("Подождите три секунды и нажмите ещё раз.", "Wait three seconds and press again."),
                                  "clip": t("Вход перегружен. Убавьте звук и повторите.", "The input is overloaded. Turn it down and repeat."),
                                  "silent": t("С микрофона ничего не приходит.", "Nothing arrives from the microphone."),
                                  "unsteady": t("Звук слишком неровный. Нужен постоянный шум, музыка не подходит.", "The sound is too uneven. Use steady noise, not music.")}.get(str(e), str(e)))
            self.cal_msg.setStyleSheet(f"color: {B.WARN};"); return
        self.cfg.mic[self.cfg.hw["in_dev"] or "default"] = dict(offset=round(off, 2), date=time.strftime("%d.%m.%Y"), weight="C"); self.cfg.save()
        self.off, self.how = off, "meter"; self.eng.reset(); self.show_trust(); self.app.hw_changed()
        self.cal_msg.setText(t("Готово. Новые свипы тоже будут в этих децибелах.", "Done. New sweeps use the same decibels.")); self.cal_msg.setStyleSheet(f"color: {B.GOOD};")
