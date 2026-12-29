"""Generator: tone, sweep and noise on the chosen sub. With a miniDSP under control the other subs are muted by themselves."""
from __future__ import annotations

import time

import numpy as np
from PySide6 import QtCore, QtWidgets as W
from PySide6.QtCore import Qt

from subopt import audio_io, measure as M
from . import base as B, hw as H
from .base import t, label, button, row, num, frame, Segments


class GeneratorWindow(W.QDialog):
    def __init__(self, app):
        super().__init__(app, Qt.WindowType.Window); self.app = app; self.gen = None; self.want = None; self.cur = "?"
        self.setWindowTitle(t("Генератор · ", "Generator · ") + B.APP); self.setObjectName("page"); self.setMinimumWidth(460)
        v = W.QVBoxLayout(self); v.setContentsMargins(12, 12, 12, 12); v.setSpacing(8)
        c, a = frame(); v.addWidget(c)
        self.kind = Segments([("tone", t("Тон", "Tone")), ("sweep", t("Свип по кругу", "Looping sweep")), ("noise", t("Шум", "Noise"))], "tone"); self.kind.changed.connect(lambda _k: self.apply()); a.addLayout(row(self.kind, None))
        self.now = label("40 " + t("Гц", "Hz"), "big"); a.addWidget(self.now)
        self.sl = B.Slider(Qt.Orientation.Horizontal); self.sl.setRange(0, 1000); self.fr = num(40, 10, 400, 1, t(" Гц", " Hz"), 1)
        self.tone_box = W.QWidget(); h = row(self.sl, self.fr); self.tone_box.setLayout(h); a.addWidget(self.tone_box)
        self.f1, self.f2 = num(15, 10, 200, 0, t(" Гц", " Hz")), num(120, 20, 400, 0, t(" Гц", " Hz")); self.T = num(10, 2, 60, 0, t(" с", " s"))
        self.band = W.QWidget(); self.tl = label(t("за", "in"), "muted"); self.band.setLayout(row(label(t("от", "from"), "muted"), self.f1, label(t("до", "to"), "muted"), self.f2, self.tl, self.T, None)); a.addWidget(self.band)
        self.sl.valueChanged.connect(lambda i: self.set_f(10 * 40 ** (i / 1000), False)); self.fr.valueChanged.connect(lambda f: self.set_f(f, True)); self.set_f(40, True)
        for x in (self.f1, self.f2, self.T):
            x.valueChanged.connect(lambda _v: self.apply())
        self.lv = num(-30, -60, M.MAX_LEVEL_DBFS, 0, " dBFS"); self.lv.valueChanged.connect(lambda _v: self.apply()); a.addLayout(row(label(t("Уровень", "Level"), "muted"), self.lv, None))
        c, a = frame(t("Какой саб играет", "Which sub plays")); v.addWidget(c); self.box = W.QHBoxLayout(); a.addLayout(self.box); self.hint = label("", "muted", True); a.addWidget(self.hint)
        w = label(t("Начинайте тихо. Тон ниже настройки порта быстро выводит динамик саба за предел хода.", "Start quietly. A tone below the port tuning quickly drives the cone past its limit."), wrap=True); w.setStyleSheet(f"color: {B.WARN};"); v.addWidget(w)
        self.go = button(t("Включить", "Play"), self.toggle, "go"); v.addLayout(row(button(t("Открыть SPL-метр", "Open the SPL meter"), app.open_spl), None, self.go))
        self.tm = QtCore.QTimer(self, interval=100); self.tm.timeout.connect(self.tick); self.refresh()

    def set_f(self, f, typed):
        for w, x in ((self.sl, int(round(1000 * np.log(f / 10) / np.log(40)))), (self.fr, f)):
            w.blockSignals(True); w.setValue(x); w.blockSignals(False)
        self.now.setText(f"{f:.1f} " + t("Гц", "Hz")); self.apply()

    def refresh(self):
        while self.box.count():
            x = self.box.takeAt(0).widget()
            if x:
                x.deleteLater()
        auto = H.auto_dsp(self.app); self.auto = auto; items = [("all", t("Все", "All"))] + [(s["id"], s["name"]) for s in self.app.project.subs]
        self.who = Segments(items if auto else items[:1], "all"); self.who.changed.connect(self.pick); self.box.addWidget(self.who); self.box.addStretch(1); self.want = None
        self.hint.setText(t(f"Остальные сабы программа выключит через {H.dsp_name()}, а после остановки включит обратно.", f"The other subs are muted through {H.dsp_name()} and switched back on when you stop.") if auto
                          else t("Выбор саба работает, когда miniDSP или Equalizer APO управляется программой. Сейчас лишние сабы выключайте сами.", "Choosing a sub needs automatic control of a miniDSP or Equalizer APO. For now, switch the other subs off yourself."))

    def pick(self, k):
        self.want = None if k == "all" else k

    def apply(self):
        k = self.kind.value if hasattr(self, "kind") else "tone"
        if not hasattr(self, "band"):
            return
        self.tone_box.setVisible(k == "tone"); self.band.setVisible(k != "tone"); self.tl.setVisible(k == "sweep"); self.T.setVisible(k == "sweep")
        if k == "noise":
            self.now.setText(t("Розовый шум", "Pink noise"))
        elif k == "tone":
            self.now.setText(f"{self.fr.value():.1f} " + t("Гц", "Hz"))
        g = self.gen
        if g is not None:
            g.kind = k; g.freq = self.fr.value(); g.f1, g.f2 = self.f1.value(), max(self.f2.value(), self.f1.value() + 5); g.T = self.T.value(); g.level = self.lv.value()

    def playing(self):
        return self.gen is not None

    def toggle(self):
        if self.playing():
            self.app.job.stop(); self.go.setEnabled(False); return
        cfg = self.app.cfg; hw = cfg.hw
        if not self.app.need_hw():
            return
        job = self.app.job

        def work():
            rig = H.make_rig(self.app); sim = hw["backend"] == "sim"; out = None if sim else rig.card.out_dev
            g = audio_io.Generator(out, rig.n_out, rig.sub_channel, rig.st.fs, sim=sim, exclusive=not sim and rig.card.exclusive); self.cur = "?"
            try:
                self.gen = g; QtCore.QMetaObject.invokeMethod(self, "started", Qt.ConnectionType.QueuedConnection)
                while not job.stop_ev.is_set():
                    if rig.dsp is not None and self.cur != self.want:
                        w = self.want; g.on = False; time.sleep(0.3)        # silence first, then the switch
                        rig.solo(w); self.cur = w
                    g.on = True; time.sleep(0.05)
            finally:
                g.close(); self.gen = None
            return True
        if job.start(work, lambda _r: self.stopped(), lambda _e: self.stopped(), mic=False):
            self.go.setText(t("Остановить", "Stop"))

    @QtCore.Slot()
    def started(self):
        self.apply(); self.tm.start()

    def stopped(self):
        self.tm.stop(); self.go.setEnabled(True); self.go.setText(t("Включить", "Play")); self.apply()

    def tick(self):
        g = self.gen
        if g is not None and g.kind == "sweep":
            self.now.setText(f"{g.now():.0f} " + t("Гц", "Hz"))

    def closeEvent(self, e):
        if self.playing():
            self.app.job.stop()
        super().closeEvent(e)

    def reject(self):
        self.close()
