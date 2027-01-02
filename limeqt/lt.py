"""Linkwitz transform: extend a sealed sub downwards. A calculator with a chart."""
from __future__ import annotations

from dataclasses import replace

import numpy as np
from PySide6 import QtWidgets as W

from subopt import device, dsp, optimizer as O, profile as PF
from . import base as B, hw as H
from .chart import FINE, Chart
from .base import t, label, button, row, check, num, combo, Segments

QP = (0.71, 0.58, 0.5)


class LtDialog(W.QDialog):
    def __init__(self, app, sub, cone):
        super().__init__(app); self.app, self.s, self.cone = app, sub, cone; p = app.project; self.c = p.constraints[sub["id"]]; self.lock = True; self.setObjectName("page"); self.setWindowTitle("Linkwitz transform · " + sub["name"]); self.resize(940, 600)
        self.fit = PF.cone_fit(cone); self.box = PF.box_kind(cone); good = self.fit and self.box == "sealed"; now = self.c.lt or [self.fit["f0"] if good else 40.0, self.fit["q0"] if good else 0.7, 0.0, 0.71]
        if not now[2]:
            now[2] = round(now[0] / 10 ** (6 / 40), 1)          # no more than 6 dB of boost by default
        hz, db = t(" Гц", " Hz"), t(" дБ", " dB"); h = W.QHBoxLayout(self); h.setContentsMargins(16, 14, 16, 14); h.setSpacing(14); left = W.QWidget(); left.setFixedWidth(310); v = W.QVBoxLayout(left); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(8); h.addWidget(left)
        self.on = check(t("Включить", "Turn on"), bool(self.c.lt) or good, lambda _=0: self.draw()); v.addWidget(self.on); self.view = Segments([("easy", t("Просто", "Simple")), ("full", t("Все числа", "All numbers"))], "easy"); self.view.changed.connect(lambda _k: self.vis()); v.addLayout(row(self.view, None))
        v.addWidget(label(t("Саб сейчас", "The sub now"), "h")); self.f0, self.q0 = num(now[0], 15, 150, 1, hz, 0.5), num(now[1], 0.3, 2, 2, "", 0.01); self.src = label("", "muted", True); v.addLayout(row(label(t("Частота", "Frequency"), "muted"), self.f0, label("Q"), self.q0, None)); v.addWidget(self.src)
        v.addWidget(label(t("Каким станет", "What it becomes"), "h")); self.fp, self.up = num(now[2], 8, 150, 1, hz, 0.5), num(6, 0, 20, 1, db, 0.5); self.qp = num(now[3], 0.4, 1.2, 2, "", 0.01); self.ch_ = combo([t("Ровный до конца (Q 0,71)", "Flat to the end (Q 0.71)"), t("Мягче (Q 0,58)", "Softer (Q 0.58)"), t("Самый плавный (Q 0,5)", "Gentlest (Q 0.5)")], int(np.argmin([abs(now[3] - q) for q in QP])), lambda: self.qp.setValue(QP[self.ch_.currentIndex()]))
        v.addLayout(row(label(t("Играть вниз до", "Extend down to"), "muted"), None, self.fp)); v.addLayout(row(label(t("Это подъём внизу на", "Boost at the bottom"), "muted"), None, self.up)); v.addWidget(self.ch_); self.rq = W.QWidget(); r = row(label("Q", "muted"), None, self.qp); self.rq.setLayout(r); v.addWidget(self.rq)
        v.addWidget(label(t("Защита", "Protection"), "h")); self.hp = num(self.c.subsonic_hz or round(now[2] * 0.7, 0), 0, 60, 1, hz, 1); v.addLayout(row(label(t("Сабсоник, 0 — нет", "Subsonic, 0 = none"), "muted"), None, self.hp))
        self.room = check(t("Запас от цифрового перегруза", "Headroom against digital clipping"), p.settings.room_db, lambda _=0: self.draw(), t("Все сабы станут тише на величину подъёма, иначе громкий бас упрётся в цифровой предел. Общую громкость сабов потом поднимите в ресивере или на усилителях.", "All subs get quieter by the boost, otherwise loud bass hits the digital limit. Raise the overall sub level in the receiver or on the amplifiers afterwards.")); v.addWidget(self.room)
        self.info = label("", None, True); v.addWidget(self.info); v.addStretch(1); self.help = button("?", lambda: (self.reject(), app.show_physics("box")), tip=t("Закрытый, фазоинвертор и Linkwitz transform: статья в «Помощи»", "Sealed, ported and the Linkwitz transform: an article in Help")); self.help.setFixedWidth(30); self.ok = button(t("Применить", "Apply"), self.save, "go"); v.addLayout(row(self.ok, button(t("Отмена", "Cancel"), self.reject), None, self.help)); self.ch = Chart(t("дБ", "dB"), t("дБ", "dB"), key="lt", marks=False); self.ch.on_change = self.draw; h.addWidget(self.ch, 1)
        self.fp.valueChanged.connect(lambda _v: self.sync("fp")); self.up.valueChanged.connect(lambda _v: self.sync("up")); self.f0.valueChanged.connect(lambda _v: self.sync("f0"))
        for x in (self.q0, self.qp):
            x.valueChanged.connect(lambda _v: self.draw())
        self.hp_own = bool(self.c.subsonic_hz); self.hp.valueChanged.connect(lambda _v: self.lock or (setattr(self, "hp_own", True), self.draw()))
        if self.fit:
            q = self.fit; self.src.setText(t(f"По замеру у диффузора: {q['f0']:.0f} Гц, Q {q['q0']:.2f}, форма сошлась до {q['rms']:.1f} дБ.", f"From the cone measurement: {q['f0']:.0f} Hz, Q {q['q0']:.2f}, shape within {q['rms']:.1f} dB."))
        else:
            self.src.setText(t("Замера у диффузора нет. Сделайте его или возьмите числа из документации: частота и добротность саба в ящике (Fc, Qtc).", "No cone measurement. Make one, or take the numbers from the documentation: resonance and Q in the box (Fc, Qtc)."))
        self.lock = False; self.sync("fp"); self.vis()

    def vis(self):
        full = self.view.value == "full"; self.rq.setVisible(full); self.ch_.setVisible(not full); self.f0.setEnabled(full or not self.fit); self.q0.setEnabled(full or not self.fit)

    def sync(self, who):
        """Frequency and boost are the same thing said in two ways."""
        if self.lock:
            return
        self.lock = True
        if who == "up":
            self.fp.setValue(self.f0.value() / 10 ** (self.up.value() / 40))
        if not self.hp_own:
            self.hp.setValue(round(self.fp.value() * 0.7))
        self.up.setValue(max(0.0, 40 * np.log10(self.f0.value() / self.fp.value()))); self.lock = False; self.draw()

    def lt(self):
        return [round(x.value(), 2) for x in (self.f0, self.q0, self.fp, self.qp)]

    def cons(self):
        return replace(self.c, lt=self.lt() if self.on.isChecked() else None, subsonic_hz=self.hp.value(), subsonic_kind=self.c.subsonic_kind or "BW24")

    def draw(self):
        if self.lock:
            return
        self.ch.reset(); f = dsp.log_grid(8, 200, 48); lt = self.lt(); c = self.cons(); s = 2j * np.pi * f; hp = lambda a, q: s ** 2 / (s ** 2 + 2 * np.pi * a / q * s + (2 * np.pi * a) ** 2); base = hp(lt[0], lt[1])
        if self.cone is not None and self.cone.freq[0] < 140 and self.cone.freq[-1] > 60:
            g = dsp.log_grid(max(f[0], self.cone.freq[0]), min(f[-1], self.cone.freq[-1]), FINE); y = dsp.smooth_view(g, dsp.interp_fine(self.cone.freq, self.cone.H, g), 12); k = (g > 60) & (g < 140)
            if k.any():
                self.ch.curve(g, y - float(np.mean((y - 20 * np.log10(np.abs(np.interp(g, f, np.abs(base)))))[k])), t("Замер у диффузора", "Cone measurement"), B.CURVES[0], 1.4, alpha=0.8)
        a, b = 20 * np.log10(np.abs(base)), 20 * np.log10(np.abs(base * O.fixed_resp(c, f)) + 1e-9); self.ch.curve(f, a, t("Сейчас", "Now"), B.MUTED, 1.8, True); self.ch.curve(f, b, t("Станет", "Becomes"), B.MAIN, 3.0, z=4); self.ch.curve(f, 20 * np.log10(np.abs(O.fixed_resp(c, f)) + 1e-9), t("Фильтр", "Filter"), B.ACC, 1.6); self.ch.view(8, 200, -30, 15)
        g = O.lt_gain(c); x = []; col = B.FG; dev = device.active(self.app.project.settings)
        if self.on.isChecked():
            x.append(t(f"Наибольший подъём {g:.1f} дБ на входе саба: мощности там нужно в {10 ** (g / 10):.1f} раза больше. Ход диффузора растёт так же резко.", f"Peak boost {g:.1f} dB into the sub: {10 ** (g / 10):.1f} times the power there. Cone travel grows just as fast."))
            if g > 6.5:
                col = B.WARN; x.append(t("Это много. Начинайте на малой громкости.", "That is a lot. Start at a low volume."))
            if not self.hp.value():
                col = B.WARN; x.append(t("Без сабсоника диффузор ничем не защищён на инфранизких.", "Without a subsonic nothing protects the cone at the very bottom."))
            if self.box in ("ported", "steep"):
                col = B.BAD; x.append(t("Замер не похож на закрытый саб. Linkwitz transform здесь опасен для динамика.", "The measurement does not look like a sealed sub. A Linkwitz transform is dangerous for the driver here."))
            if dev and not dev["lt"]:
                col = B.WARN; x.append(t("В описании вашего эквалайзера Linkwitz transform не отмечен, поэтому он не будет учтён. Отметьте его в «Настройках», если устройство это умеет.", "Your equalizer's description has no Linkwitz transform, so it will not be used. Tick it in Settings if the device can do it."))
        else:
            x.append(t("Выключен.", "Off."))
        self.info.setText("\n\n".join(x)); self.info.setStyleSheet(f"color: {col};")

    def save(self):
        on = self.on.isChecked()
        if on and self.box in ("ported", "steep") and not self.app.yes(t("По замеру саб не похож на закрытый. С фазоинвертором Linkwitz transform может повредить динамик. Всё равно включить?", "The measurement does not look like a sealed sub. With a ported one a Linkwitz transform can damage the driver. Turn it on anyway?")):
            return
        p = self.app.project; self.c.lt = self.lt() if on else None
        if on:
            self.c.subsonic_hz = self.hp.value(); p.settings.room_db = self.room.isChecked()
        self.accept(); self.app.changed("Linkwitz transform: " + self.s["name"]); self.app.say(t("Linkwitz transform учтён. Пересчитайте сценарий и загрузите его.", "The Linkwitz transform is set. Run the scenario again and upload it.") if on else t("Linkwitz transform выключен. Пересчитайте сценарий.", "The Linkwitz transform is off. Run the scenario again."))
