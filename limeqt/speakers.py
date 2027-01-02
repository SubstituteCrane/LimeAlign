"""Speakers page: the stage center and the blend of the subs with the main speakers."""
from __future__ import annotations

import copy

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets as W
from PySide6.QtCore import Qt

from subopt import device, dsp, mains as MM, optimizer as O
from subopt.i18n import tr
from . import base as B, hw as H
from .chart import FINE, Chart, param
from .base import t, label, button, row, check, num, combo, frame, Segments, DockPage
from .physics import ask

NAMES = {"L": ("Левая", "Left"), "R": ("Правая", "Right"), "C": ("Центр", "Center")}


class SceneView(W.QWidget):
    """Top view: the speakers, the seat, where to move."""

    def __init__(self):
        super().__init__(); self.setMinimumHeight(210); self.s = None; self.o = MM.DEFAULT

    def show_(self, s, o):
        self.s, self.o = s, o; self.update()

    def paintEvent(self, _e):
        p = QtGui.QPainter(self); p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing); w, h = self.width(), self.height(); o = self.o; k = min((h - 74) / max(o["dist"], 0.5), (w - 90) / max(o["width"], 0.5)); cx, y0 = w / 2, 34; C = QtGui.QColor
        xl, xr, y1 = cx - o["width"] / 2 * k, cx + o["width"] / 2 * k, y0 + o["dist"] * k; x = cx - ((self.s or {}).get("shift_cm") or 0.0) / 100 * k * (1 if self.s else 0)
        p.setPen(QtGui.QPen(C(B.LINE), 1, Qt.PenStyle.DashLine)); p.drawLine(QtCore.QPointF(cx, y0), QtCore.QPointF(cx, y1 + 14)); p.setPen(QtGui.QPen(C(B.MUTED), 1.2)); [p.drawLine(QtCore.QPointF(a, y0), QtCore.QPointF(x, y1)) for a in (xl, xr)]
        near = self.s and not self.s["ok"] and self.s["near"]
        for a, n in ((xl, "L"), (xr, "R")):
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(C(B.WARN if near == n else B.CURVES[0])); p.drawRoundedRect(QtCore.QRectF(a - 11, y0 - 24, 22, 24), 3, 3); p.setPen(C(B.FG)); p.drawText(QtCore.QRectF(a - 60, y0 - 24, 42, 24) if n == "L" else QtCore.QRectF(a + 18, y0 - 24, 42, 24), Qt.AlignmentFlag.AlignVCenter | (Qt.AlignmentFlag.AlignRight if n == "L" else Qt.AlignmentFlag.AlignLeft), n)
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(C(B.LIME)); p.drawEllipse(QtCore.QPointF(x, y1), 8, 8)
        if self.s and not self.s["ok"] and self.s["shift_cm"] is not None:
            d = 1 if self.s["shift_cm"] > 0 else -1; a = x + d * 16; b = a + d * 34; p.setPen(QtGui.QPen(C(B.ACC), 3)); p.drawLine(QtCore.QPointF(a, y1), QtCore.QPointF(b, y1)); [p.drawLine(QtCore.QPointF(b, y1), QtCore.QPointF(b - d * 8, y1 + e)) for e in (-6, 6)]
        p.end()


class SpeakersPage(DockPage):
    def __init__(self, app):
        super().__init__(app); self.prm = None; self.lock = True; self.tm = QtCore.QTimer(self, interval=180, singleShot=True); self.tm.timeout.connect(self.compute)
        c = W.QWidget(); c.setObjectName("page"); v = W.QVBoxLayout(c); v.setContentsMargins(24, 16, 16, 12); v.setSpacing(8); self.setCentralWidget(c)
        self.kind = Segments([("scene", t("Центр сцены", "Stage center")), ("joint", t("Стык с сабами", "Blend with subs"))], "scene"); self.kind.changed.connect(lambda _k: self.refresh()); v.addLayout(self.head(t("Колонки", "Speakers"), self.kind, ask(app, "mains")))
        f, a = frame(); v.addWidget(f); self.mb = [button(t("Замерить левую и правую", "Measure left and right"), lambda: self.measure(["L", "R"]), "go")] + [button(t(*NAMES[k]), lambda k=k: self.measure([k])) for k in "LRC"]; a.addLayout(row(*self.mb, None)); self.have = label("", "muted", True); a.addWidget(self.have)
        self.hint = label("", "muted", True); a.addWidget(self.hint); self.st = W.QStackedWidget(); v.addWidget(self.st, 1)
        # --- stage
        f, a = frame(); self.st.addWidget(f); self.big = label("", "big", True); a.addWidget(self.big); self.todo = label("", None, True); a.addWidget(self.todo); self.view = SceneView(); a.addWidget(self.view, 1); self.lv = label("", "muted", True); a.addWidget(self.lv)
        # --- blend
        f, a = frame(); self.st.addWidget(f); self.kp = label("", "big", True); a.addWidget(self.kp); self.who = Segments([(k, t(*NAMES[k])) for k in "LRC"], "L"); self.who.changed.connect(lambda _k: self.draw()); self.sep = check(t("По отдельности", "Separately"), True, lambda _=0: self.draw()); a.addLayout(row(self.sep, None, self.who))
        self.ch = Chart(t("дБ", "dB"), t("дБ", "dB"), key="spk", smooth=24); self.ch.on_change = self.draw; self.ch.params = lambda _f, _y: [param("sep", t("По отдельности", "Separately"), "check", self.sep.isChecked(), self.sep.setChecked)]; a.addWidget(self.ch, 1); self.steps = label("", None, True); a.addWidget(self.steps); self.sv = button(t("Сохранить как сценарий", "Save as a scenario"), self.save, "go", t("Поправка сабов добавится к фильтрам, потом загрузите сценарий на шаге «Расчёт»", "The sub correction is added to the filters; then upload the scenario on the Run step"))
        self.chk = button(t("Проверить замером", "Check by measuring"), self.verify, tip=t("Верните в ресивере рабочую частоту раздела, загрузите сценарий и замерьте колонку вместе с сабами", "Restore the working crossover in the receiver, upload the scenario and measure the speaker together with the subs")); a.addLayout(row(self.sv, self.chk, None))
        self.dock(t("Настройки", "Settings"), self.form(), Qt.DockWidgetArea.RightDockWidgetArea, scroll=True); app.job.busy_changed.connect(lambda _b: self.buttons())

    def form(self):
        s = W.QWidget(); g = W.QVBoxLayout(s); g.setContentsMargins(12, 10, 12, 12); g.setSpacing(8); self.f = {}; m, hz = t(" м", " m"), t(" Гц", " Hz")
        self.b1 = W.QWidget(); a = W.QGridLayout(self.b1); a.setContentsMargins(0, 0, 0, 0)
        for i, (k, n, lo, hi) in enumerate((("width", t("Между колонками", "Between the speakers"), 0.5, 10), ("dist", t("От линии колонок до места", "From the speaker line to the seat"), 0.5, 12))):
            x = self.f[k] = num(1, lo, hi, 2, m, 0.05); a.addWidget(label(n, "muted", True), i, 0); a.addWidget(x, i, 1)
        g.addWidget(self.b1); self.b2 = W.QWidget(); q = W.QVBoxLayout(self.b2); q.setContentsMargins(0, 0, 0, 0); q.setSpacing(8)
        self.base = combo([], fn=self.edited, tip=t("Какие фильтры сабов взять за основу", "Which sub filters to start from")); q.addWidget(label(t("Фильтры сабов", "Sub filters"), "h")); q.addWidget(self.base)
        q.addWidget(label(t("Раздел в ресивере", "Receiver crossover"), "h")); self.f["fc"] = num(80, 30, 250, 0, hz, 10); q.addLayout(row(label(t("Частота", "Frequency"), "muted"), None, self.f["fc"]))
        sl = [t("12 дБ/окт.", "12 dB/oct."), t("24 дБ/окт.", "24 dB/oct.")]; self.hp, self.lp = combo(sl, fn=self.edited), combo(sl, fn=self.edited); tip = t("Чаще всего ресиверы режут колонки на 12 дБ, а сабы на 24 дБ на октаву. Точнее скажет инструкция", "Most receivers cut the speakers at 12 dB and the subs at 24 dB per octave. The manual tells for sure"); self.hp.setToolTip(tip); self.lp.setToolTip(tip)
        q.addLayout(row(label(t("Колонки", "Speakers"), "muted"), None, self.hp)); q.addLayout(row(label(t("Сабы", "Subs"), "muted"), None, self.lp)); self.inc = check(t("Колонки сняты уже с разделом", "Speakers were measured with the crossover on"), fn=lambda _=0: self.edited()); q.addWidget(self.inc)
        q.addWidget(label(t("Что можно менять у сабов", "What may change in the subs"), "h")); self.sw = {k: check(n, fn=lambda _=0: self.edited()) for k, n in (("sub_delay", t("Задержка", "Delay")), ("invert", t("Полярность", "Polarity")), ("allpass", "All-pass"))}; [q.addWidget(x) for x in self.sw.values()]; g.addWidget(self.b2)
        g.addWidget(label(t("Колонки в ресивере", "Speakers in the receiver"), "h")); self.spk = check(t("Есть возможность менять задержку на колонках", "The speaker delay can be changed"), fn=lambda _=0: self.edited()); g.addWidget(self.spk); self.b3 = W.QWidget(); q = W.QVBoxLayout(self.b3); q.setContentsMargins(0, 0, 0, 0); g.addWidget(self.b3)
        self.unit = Segments([("ms", t("Миллисекунды", "Milliseconds")), ("m", t("Метры", "Meters"))], "ms"); self.unit.changed.connect(lambda _k: self.edited()); q.addLayout(row(self.unit, None)); self.f["step_ms"] = num(0.1, 0.01, 5, 2, t(" мс", " ms"), 0.01); self.f["step_m"] = num(0.05, 0.01, 1, 2, m, 0.01); self.f["max_ms"] = num(15, 1, 100, 0, t(" мс", " ms"))
        self.ls = label(t("Шаг ресивера", "Receiver step"), "muted"); q.addLayout(row(self.ls, None, self.f["step_ms"], self.f["step_m"])); q.addLayout(row(label(t("Не больше", "At most"), "muted"), None, self.f["max_ms"])); g.addStretch(1)
        for x in self.f.values():
            x.valueChanged.connect(lambda _v: self.edited())
        return s

    # ---- data
    def o(self):
        return MM.options(self.p.settings)

    def edited(self):
        if self.lock:
            return
        o = self.o(); o.update({k: x.value() for k, x in self.f.items()}); o.update({k: x.isChecked() for k, x in self.sw.items()}); o.update(hp=("BW12", "LR24")[self.hp.currentIndex()], lp=("BW12", "LR24")[self.lp.currentIndex()], included=self.inc.isChecked(), spk=self.spk.isChecked(), unit=self.unit.value, base=self.base.currentText() if self.base.currentIndex() > 0 else ""); self.p.settings.mains = o; self.app.touch(); self.vis(); self.tm.start()

    def vis(self):
        o = self.o(); self.b3.setVisible(o["spk"]); self.f["step_ms"].setVisible(o["unit"] == "ms"); self.f["step_m"].setVisible(o["unit"] == "m"); j = self.kind.value == "joint"; self.b1.setVisible(not j); self.b2.setVisible(j)

    def m(self, k, src="spk"):
        return self.p.find(self.p.mlp_id(), f"{src}:{k}") if self.p.mlp_id() else None

    def buttons(self):
        [x.setEnabled(not self.app.job.busy()) for x in self.mb]; self.chk.setEnabled(not self.app.job.busy()); self.sv.setEnabled(bool(self.prm))

    def refresh(self):
        p = self.p; o = self.o(); self.lock = True
        for k, x in self.f.items():
            x.setValue(float(o[k]))
        for k, x in self.sw.items():
            x.setChecked(bool(o[k]))
        self.hp.setCurrentIndex(o["hp"] == "LR24"); self.lp.setCurrentIndex(o["lp"] == "LR24"); self.inc.setChecked(o["included"]); self.spk.setChecked(o["spk"]); self.unit.set(o["unit"])
        n = [x["name"] for x in p.scenarios if not x.get("pending") and not x.get("mains") and len(x["params"]) == len(p.subs)]; sel = next((x for x in p.scenarios if x["name"] == p.selected), {}); want = o.get("base") or (sel.get("mains") or {}).get("base") or p.selected; self.base.clear(); self.base.addItems([t("Без фильтров", "No filters")] + n); self.base.setCurrentIndex(n.index(want) + 1 if want in n else 0); self.lock = False
        have = [k for k in "LRC" if self.m(k)]; self.have.setText(t("Замерены: ", "Measured: ") + ", ".join(t(*NAMES[k]).lower() for k in have) if have else t("Замеров колонок пока нет. Замерьте их здесь или добавьте файлы REW и назначьте источник «Левая колонка», «Правая колонка».", "No speaker measurements yet. Measure here, or add REW files and set the source to Left speaker, Right speaker."))
        for k, b in self.who.btn.items():
            b.setVisible(k in have)
        if have and self.who.value not in have:
            self.who.set(have[0])
        j = self.kind.value == "joint"; self.hint.setText(t("Микрофон на главном месте. В ресивере поставьте колонкам «полный диапазон» (Large, Full Band): раздел программа добавит в расчёте сама.", "Microphone at the main seat. Set the speakers to full range (Large, Full Band) in the receiver: the program adds the crossover in the calculation.") if j else t("Микрофон там, где голова слушателя, на высоте ушей. Нужен опорный сигнал времени, он задаётся в «Настройках».", "Microphone where the listener's head is, at ear height. A timing reference is needed; it is set in Settings."))
        self.st.setCurrentIndex(int(j)); self.vis(); self.compute()

    def scene_now(self):
        a, b = MM.arrival(self.m("L")), MM.arrival(self.m("R"))
        if a is None or b is None:
            return None
        x, y = MM.level(self.m("L")), MM.level(self.m("R")); return MM.scene(a, b, self.o(), None if x is None or y is None else x - y)

    # ---- run
    def compute(self):
        self.prm = None
        self.scene() if self.kind.value == "scene" else self.joint(); self.buttons()

    def scene(self):
        o = self.o(); s = self.scene_now(); self.view.show_(s, o)
        if s is None:
            two = self.m("L") and self.m("R"); self.big.setText(t("Нужны замеры левой и правой колонок", "Left and right speaker measurements are needed")); self.todo.setText(t("В этих замерах нет времени прихода. Снимите их с опорным сигналом: в REW это Use acoustic timing reference.", "These measurements have no arrival time. Take them with a timing reference: in REW it is Use acoustic timing reference.") if two else ""); self.lv.setText(""); self.big.setStyleSheet(""); return
        self.big.setStyleSheet(f"color: {B.GOOD if s['ok'] else B.WARN};"); near = t(*NAMES[s["near"]]).lower(); ms = t("мс", "ms"); m = t("м", "m")
        if s["ok"]:
            self.big.setText(t("Вы ровно посередине", "You are exactly in the middle")); self.todo.setText(t(f"Звук обеих колонок приходит одновременно, разница {abs(s['diff_ms']):.2f} мс.", f"Both speakers arrive together, {abs(s['diff_ms']):.2f} ms apart."))
        else:
            self.big.setText(t(f"Сдвиньтесь на {abs(s['shift_cm']):.0f} см {'вправо' if s['shift_cm'] > 0 else 'влево'}", f"Move {abs(s['shift_cm']):.0f} cm to the {'right' if s['shift_cm'] > 0 else 'left'}") if s["shift_cm"] is not None else t("Разница слишком велика для этих размеров", "The difference is too large for these dimensions"))
            x = t(f"Колонка ближе: {near}. Её звук приходит раньше на {abs(s['diff_ms']):.2f} мс, это {abs(s['path_cm']):.0f} см пути.", f"The {near} speaker is closer: it arrives {abs(s['diff_ms']):.2f} ms earlier, {abs(s['path_cm']):.0f} cm of path.")
            if o["spk"] and s["add_ms"] > 0:
                x += "<br><br><b>" + t("Или, если место менять нельзя: ", "Or, if the seat must stay: ") + "</b>" + self.how([s["near"]], s["add_ms"]) + (t(f" Останется {abs(s['left_ms']):.2f} мс.", f" {abs(s['left_ms']):.2f} ms will remain.") if abs(s["left_ms"]) > 0.02 else "")
            elif not o["spk"]:
                x += "<br><br>" + t("Если место менять нельзя, включите справа «Есть возможность менять задержку на колонках».", "If the seat must stay, turn on “The speaker delay can be changed” on the right.")
            self.todo.setText(x)
        d = s["level_db"]; self.lv.setText("" if d is None else t("Громкость колонок одинаковая.", "The speakers are equally loud.") if abs(d) < 0.7 else t(f"{'Левая' if d > 0 else 'Правая'} громче на {abs(d):.1f} дБ: сцену тянет к ней. Выровняйте уровни каналов в ресивере.", f"The {'left' if d > 0 else 'right'} one is {abs(d):.1f} dB louder and pulls the stage towards it. Match the channel levels in the receiver."))

    def how(self, who, ms):
        """What to do in the receiver. Distance is usually set there: a smaller distance means more delay."""
        o = self.o(); n = ", ".join(t(*NAMES[k]).lower() for k in who); d = ms / 1000 * MM.C
        return t(f"уменьшите в ресивере расстояние на {d:.2f} м ({n}).", f"reduce the distance in the receiver by {d:.2f} m ({n}).") if o["unit"] == "m" else t(f"добавьте в ресивере задержку {ms:.2f} мс ({n}).", f"add {ms:.2f} ms of delay in the receiver ({n}).")

    def joint(self):
        p = self.p; o = self.o(); spk = {k: self.m(k) for k in "LRC" if self.m(k)}; ms = [p.find(p.mlp_id(), f"sub:{s['id']}") for s in p.subs] if p.mlp_id() else []; self.steps.setText(""); self.data = None; self.kp.setStyleSheet("")
        if not spk or not ms or not all(ms):
            self.kp.setText(t("Нужны замеры колонок и всех сабов на главном месте", "Speakers and all subs must be measured at the main seat")); return self.draw()
        if any(not m.meta.get("has_phase", True) or m.meta.get("timing_ref") in (None, False, "none") for m in list(spk.values()) + ms):
            self.kp.setText(t("В замерах нет фазы или опорного сигнала времени", "The measurements lack phase or a timing reference")); return self.draw()
        cons = p.cons_list(); s = next((x for x in p.scenarios if x["name"] == self.base.currentText()), None) if self.base.currentIndex() > 0 else None; par = s["params"] if s else None
        lo, hi = max(m.freq[0] for m in ms + list(spk.values())), min(m.freq[-1] for m in ms + list(spk.values())); f = dsp.log_grid(max(lo, o["fc"] / 4), min(hi, o["fc"] * 4), 48); sub = O.predict(ms, par, cons, f, with_hp=par is not None); H_ = {k: dsp.interp_complex(m.freq, m.H, f) for k, m in spk.items()};
        if abs(MM.level_gap(f, sub, H_, o)) > 35:       # not loudness but different units: REW files are in dB SPL, built-in ones without calibration in dBFS
            self.kp.setText(t("Замеры сабов и колонок в разных единицах", "Subs and speakers are in different units")); self.steps.setText(t("Уровни расходятся больше чем на 35 дБ: похоже, одни замеры из REW, а другие встроенные. Снимите сабы и колонки одним способом и с одной громкостью.", "The levels differ by more than 35 dB: probably some measurements come from REW and others are built in. Measure subs and speakers the same way at the same volume.")); return self.draw()
        base = par or O.identity_params(len(p.subs)); dev = device.active(p.settings); cap = dev["delay_max"] if dev else 80.0
        slots = dev is None and all(len(q["allpass"]) + len([1 for z in q["peq"] if abs(z[1]) > 0.05]) < 10 for q in base) or dev is None and H.shared_ap(self.app) and len((O.common_of(base) or {}).get("peq", [])) + len((O.common_of(base) or {}).get("allpass", [])) < 10 or dev is not None and all(len(q["allpass"]) < dev["n_ap"] for q in base); sc = self.scene_now(); shift = {sc["near"]: sc["add_ms"]} if sc and o["spk"] and not sc["ok"] and sc["add_ms"] > 0 else {}
        try:
            r = MM.align(f, sub, H_, o, d_max=max(0.0, min(20.0, cap - max(q["delay_ms"] for q in base))), d_step=dev["delay_step"] if dev and dev["delay_step"] else 0.01, polarity=not dev or dev["polarity"], allpass=slots, spk_shift=shift)
        except ValueError as e:
            self.kp.setText(tr(str(e))); return self.draw()
        self.prm = dict(r, base=s["name"] if s else "", shift=shift); g = dsp.log_grid(f[0], f[-1], FINE); self.data = (g, O.predict(ms, par, cons, g, with_hp=par is not None, interp=dsp.interp_fine), {k: dsp.interp_fine(m.freq, m.H, g) for k, m in spk.items()}); a, b = r["before"], r["after"]; self.kp.setText(t("Гашение у раздела: ", "Cancellation at the crossover: ") + f"{a:.1f} <span style='color:{B.MUTED}'>→</span> <span style='color:{B.GOOD if b < 3 else B.WARN}'>{b:.1f}</span> " + t("дБ", "dB")); x = []
        q = [t(f"задержка +{r['delay_ms']:.2f} мс", f"delay +{r['delay_ms']:.2f} ms")] * (r["delay_ms"] > 0) + [t("перевернуть полярность", "invert the polarity")] * bool(r["invert"]) + [f"all-pass {fr:g} {t('Гц', 'Hz')}, Q {z:g}" for fr, z in r["allpass"]]; x.append("<b>" + t("Сабы, все одинаково: ", "All subs alike: ") + "</b>" + (", ".join(q) if q else t("ничего менять не нужно", "nothing to change")) + ".")
        if shift:
            x.append("<b>" + t("Сцена: ", "Stage: ") + "</b>" + self.how(list(shift), next(iter(shift.values()))))
        if r["spk_ms"] > 0:
            x.append("<b>" + t("Колонки: ", "Speakers: ") + "</b>" + self.how(list(spk), r["spk_ms"]) + t(f" Остальным колонкам столько же. Проще сделать иначе: увеличить расстояние сабвуфера на {r['spk_ms'] / 1000 * MM.C:.2f} м.", f" The same for all other speakers. An easier way: increase the subwoofer distance by {r['spk_ms'] / 1000 * MM.C:.2f} m."))
        elif b > 3 and not o["spk"]:
            x.append(t("Похоже, сабы опаздывают. Если ресивер умеет задерживать колонки, включите это справа.", "The subs seem to be late. If the receiver can delay the speakers, turn that on on the right."))
        g = MM.level_gap(f, sub, H_, o)
        if abs(g) > 3:
            x.append(t(f"Сабы {'громче' if g > 0 else 'тише'} колонок на {abs(g):.0f} дБ около раздела.", f"The subs are {abs(g):.0f} dB {'louder' if g > 0 else 'quieter'} than the speakers around the crossover."))
        self.steps.setText("<br>".join(x)); self.draw()

    def draw(self):
        self.ch.reset()
        if not getattr(self, "data", None) or not self.prm:
            return
        o = self.o(); f, sub, H_ = self.data; k = self.who.value if self.who.value in H_ else next(iter(H_)); S, M = MM.parts(f, sub, H_[k] * np.exp(-2j * np.pi * f * self.prm["shift"].get(k, 0.0) / 1000), o); G = MM.tweak(f, self.prm); y = lambda x: self.ch.level(f, x); a, b = y(S + M), y(S * G + M)
        if self.sep.isChecked():
            self.ch.curve(f, y(S), t("Сабы", "Subs"), B.CURVES[1], 1.4, alpha=0.8, key="subs"); self.ch.curve(f, y(M), t(*NAMES[k]), B.CURVES[0], 1.4, alpha=0.8, key="spk")
        self.ch.curve(f, a, t("Вместе сейчас", "Together now"), B.MUTED, 1.8, True, key="before"); self.ch.curve(f, b, t("Вместе после", "Together after"), B.MAIN, 3.0, z=4, key="after"); c = self.m(k, "chk"); ys = [a, b]
        if c is not None:
            q = y(dsp.interp_fine(c.freq, c.H, f)); q = q - float(np.median(q - b)); self.ch.curve(f, q, t("Проверочный замер", "Verification"), B.ACC, 2.2, z=5, key="check"); ys.append(q)
        z = np.concatenate(ys); self.ch.view(f[0], f[-1], max(z.min() - 3, z.max() - 45), z.max() + 5)

    def save(self):
        p = self.p; r = self.prm; s = next((x for x in p.scenarios if x["name"] == r["base"]), None); n = (s["name"] if s else t("Сабы", "Subs")) + t(" + колонки", " + speakers"); old = next((x for x in p.scenarios if x["name"] == n), None)
        if s:
            d = copy.deepcopy(s)
        else:
            pids, mp = p.opt_inputs(); b = O.Problem(mp, pids, [x["id"] for x in p.subs], p.mlp_id(), p.cons_list(), p.settings, p.pos_weights()).baseline(); d = dict(mode="mains", metrics=dict(base_flat=b["flat"], flat=b["flat"], base_stsv=b["stsv"], stsv=b["stsv"], base_eff=b["eff"], eff=b["eff"], levels=[]), positions=pids, params=O.identity_params(len(p.subs)), settings={}, constraints={})
        d.update(name=n, mode_title=t("С колонками", "With speakers"), params=MM.apply(d["params"], r, H.shared_ap(self.app)), created=H.stamp(), mains={k: r[k] for k in ("base", "delay_ms", "invert", "allpass", "spk_ms")})
        if old:
            p.scenarios.remove(old)
        p.scenarios.append(d); p.selected = n; self.app.changed(t("Стык с колонками: ", "Blend with speakers: ") + n); self.app.say(t(f"Сценарий «{n}» готов. Загрузите его на шаге «Расчёт».", f"Scenario “{n}” is ready. Upload it on the Run step."))

    # ---- measurements
    def measure(self, who, src="spk"):
        app = self.app; p = self.p
        if not app.need_hw():
            return
        if not p.mlp_id():
            p.add_position()
        if int(app.cfg.hw["ref_ch"]) <= 0:
            return app.say(t("Нужен опорный сигнал: задайте «Канал опоры» в «Настройках».", "A timing reference is needed: set the reference channel in Settings."))
        n = max(MM.SPEAKERS[k] for k in who)
        if n > int(app.cfg.hw["n_out"]):
            return app.say(t(f"У выбранного выхода только {app.cfg.hw['n_out']} кан.", f"The chosen output has only {app.cfg.hw['n_out']} channels."))
        txt = t("Свип прозвучит через колонки во всём диапазоне. Начинайте с умеренной громкости.\n\nМикрофон на главном месте?", "A full-range sweep will play through the speakers. Start at a moderate volume.\n\nIs the microphone at the main seat?") if src == "spk" else t("Раздел в ресивере включён, сценарий загружен, микрофон на главном месте?", "Is the crossover in the receiver on, the scenario uploaded and the microphone at the main seat?")
        if not app.yes(txt):
            return
        pid = p.mlp_id()

        def work():
            rig = H.make_rig(app); rig.cur_pos = pid; out = []
            if src == "spk":
                rig.silence()
            elif rig.dsp is not None:
                rig.solo(None)
            for k in who:
                if app.job.stop_ev.is_set():
                    break
                f, h, arr, st = rig.measure_speaker(MM.SPEAKERS[k] - 1, t(*NAMES[k]).lower()); out.append((k, (f, h, st, rig.last), arr))
            return out

        def done(out):
            for k, res, arr in out:
                m = H.store_measurement(app, res, pid, f"{src}:{k}")
                if arr is not None:
                    m.meta["arrival_ms"] = round(arr, 3)
            if out:
                app.changed(t("Замер колонок", "Speaker measurement")); r = min(x[1][3].snr_db for x in out)
                if r < 25:
                    app.say(t(f"Запас над шумом только {r:.0f} дБ: прибавьте громкость и повторите.", f"Only {r:.0f} dB above the noise: turn it up and repeat."))
        app.job.start(work, done)

    def verify(self):
        self.measure([self.who.value], "chk")
