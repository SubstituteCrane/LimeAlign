"""Measurement files and their charts; subs and positions; level matching (its page is in levels.py)."""
from __future__ import annotations

import math

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets as W
from PySide6.QtCore import Qt

from subopt import dsp, gainmatch as G, measure as M
from subopt.i18n import tr
from . import base as B, hw as H
from .chart import Chart, param
from .base import t, label, button, row, check, num, combo, Segments, DockPage, table, wrap_phase, clear_layout, frame, line
from .parts import Option

NEAR_DROP = 10.0        # it is loud close up: the sweep is this much quieter than usual


class PrepDialog(W.QDialog):
    """Before the first clearing of a preset: later the old setup can only be restored from a file."""

    def __init__(self, app, ask):
        super().__init__(app); self.setWindowTitle(B.APP); self.setObjectName("page"); self.setMinimumWidth(520)
        v = W.QVBoxLayout(self); v.setContentsMargins(20, 18, 20, 18); v.setSpacing(9)
        v.addWidget(label(t("Перед очисткой пресета", "Before clearing the preset"), "h")); v.addWidget(label(ask, wrap=True))
        if not app.cfg.flags.get("prep_done"):
            v.addWidget(label(t("Проверьте, что всё готово:", "Check that everything is ready:"), "muted"))
            for x in prep_list():
                v.addWidget(label("•  " + x, wrap=True))
            self.no = check(t("Больше не показывать этот список", "Do not show this list again")); v.addWidget(self.no)
        else:
            self.no = None
        ok = button(t("Очистить", "Clear"), self.accept, "go"); v.addLayout(row(None, button(t("Отмена", "Cancel"), self.reject), ok)); self.app = app

    def accept(self):
        if self.no is not None and self.no.isChecked():
            self.app.cfg.flags["prep_done"] = True; self.app.cfg.save()
        super().accept()


def prep_list():
    return [t("Equalizer APO установлен на то устройство, через которое идёт звук, и в «Настройках» указана его папка.", "Equalizer APO is installed on the device that plays the sound, and its folder is set in Settings.") if H.APO else
            t("Конфигурация miniDSP сохранена в файл в программе miniDSP, а сама программа закрыта.", "The miniDSP configuration is saved to a file in the miniDSP app, and that app is closed."),
            t("На сабах кроссовер (low-pass) на максимуме или включён режим LFE / Bypass. Фаза 0, встроенный эквалайзер саба выключен.", "On the subs: crossover (low-pass) at maximum, or LFE / Bypass mode. Phase 0, the sub's own EQ off."),
            t("В ресивере выключены коррекция комнаты (например, Dirac Live, Audyssey или YPAO) и эквалайзер.", "On the receiver: room correction (e.g. Dirac Live, Audyssey or YPAO) and EQ are off."),
            t("В ресивере частота раздела и «LPF of LFE» на максимуме. Старые значения записаны.", "On the receiver: crossover frequency and “LPF of LFE” at maximum. Old values are written down."),
            t("Громкость выставлена и дальше не меняется.", "The volume is set and stays the same from now on.")]


class WriteDialog(W.QDialog):
    """After the automatic measurement: which set of gains to write to the preset."""

    def __init__(self, panel, lv, var, can_shift, sweeps, now=False):
        super().__init__(panel.app); self.panel = panel; p = panel.p; pr = panel.app.cfg.hw["preset"]
        auto = H.auto_dsp(panel.app); self.var = var
        self.setWindowTitle(B.APP); self.setObjectName("page"); self.setMinimumWidth(620); v = W.QVBoxLayout(self); v.setContentsMargins(20, 18, 20, 18); v.setSpacing(10)
        v.addWidget(label(t(f"Записать gain в {H.place(panel.app)}?", f"Write the gains to {H.place(panel.app)}?") if auto else t("Уровни сабов", "Sub levels"), "h"))
        v.addWidget(label(t("Меняется только gain на выходах сабов. Программа запомнит его как свой «ноль»: при возврате фильтров он останется.",
                            "Only the sub output gains change. The program keeps them as its “zero”: they stay when filters are rolled back."), "muted", True))
        g = W.QGridLayout(); d = t(" дБ", " dB"); z = lambda x: f"{x:+.1f}{d}" if x else "0"
        for c, x in enumerate((t("Саб", "Sub"), t("Уровень", "Level"), t("Убавить", "Cut"), t("Прибавить", "Boost"), t("Свои", "My own"))):
            g.addWidget(label(x, "muted"), 0, c)
        self.own = {}
        for r, s in enumerate(p.subs, 1):
            i = s["id"]
            for c, x in enumerate((s["name"], f"{lv[i]:.1f}{d}" if i in lv else "—", z(var["cut"][i]) if var else "—", z(var["boost"][i]) if var else "—")):
                g.addWidget(label(x), r, c)
            e = self.own[i] = num(p.trim.get(i, 0.0) if now or not var else min(var["cut"][i], G.GAIN_MAX), -40, G.GAIN_MAX, 1, d, 0.5); e.valueChanged.connect(lambda _v: self.fresh()); g.addWidget(e, r, 4)
        v.addLayout(g); self.shift = check(t("Обновить замеры в проекте под новые уровни", "Update the project measurements to the new levels"), can_shift,
                                           tip=t("Отдельные замеры сабов точно пересчитаются по уровню. «Все вместе» выключатся, их стоит повторить.", "Separate sub measurements are recomputed exactly. Combined ones are excluded; repeat them."))
        self.shift.setVisible(can_shift and auto); v.addWidget(self.shift); over = bool(var) and max(var["boost"].values()) > G.GAIN_MAX
        if over:
            w = label(t(f"«Прибавить» недоступно: программа пишет не больше +{G.GAIN_MAX:g} дБ.", f"“Boost” is unavailable: at most +{G.GAIN_MAX:g} dB is written."), wrap=True); w.setStyleSheet(f"color: {B.WARN};"); v.addWidget(w)
        self.btn = {}
        for k, n in (("cut", t("Убавить громкие", "Cut the loud")), ("boost", t("Прибавить тихие", "Boost the quiet"))):
            b = self.btn[k] = button(n, lambda k=k: self.pick(k), "go" if k == ("cut" if now else panel.choice()) else None); b.setEnabled(bool(var) and panel.differs(var[k]) and not (k == "boost" and over))
        self.btn["own"] = button(t("Записать свои", "Write my own") if auto else t("Взять свои", "Use my own"), lambda: self.pick("own")); self.fresh()
        v.addLayout(row(self.btn["cut"], self.btn["boost"], self.btn["own"], None, button(t("Не записывать", "Do not write"), self.reject)))

    def mine(self):
        return {i: round(e.value(), 1) + 0.0 for i, e in self.own.items()}

    def fresh(self):
        self.btn["own"].setEnabled(self.panel.differs(self.mine()))

    def pick(self, k):
        self.accept(); self.panel.write(self.mine() if k == "own" else self.var[k], self.shift.isChecked())


class LevelPanel(W.QWidget):
    """Common level of the subs: how to match them and what comes out. The page around it is in levels.py."""

    def __init__(self, page):
        super().__init__(); self.page = page; self.app = page.app; self.raw = {"near": {}, "mlp": {}}; self.sweeps = {}; self.mode_ = "near"; self.var = None; self.lv = {}; self.shown = None; self.lock = False
        v = W.QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(9)
        self.mode = Segments([("mlp", t("Главное место", "Main seat")), ("near", t("Ближнее поле", "Near field"))], "mlp"); self.mode.changed.connect(lambda _k: (self.refresh(), self.app.way()))
        self.mode.setToolTip("<p>" + t("Вблизи микрофон в 2 см от центра диффузора: комната не мешает, сабы получают поровну работы. На главном месте сабы станут одинаково громкими для вас: они сравниваются на каждой частоте от 20 до 80 Гц или в вашем диапазоне, и один пик комнаты ничего не решает.",
                                       "Near field: microphone 2 cm from the cone center, the room is excluded and the subs share the work. At the main seat they become equally loud for you: they are compared at every frequency from 20 to 80 Hz or in a range of your own, so one room peak does not decide.") + "</p>")
        v.addWidget(label(t("Где сравнивать", "Where to compare"), "h")); self.where = Segments([("usual", ""), ("own", t("Свой диапазон", "My own range"))], "usual"); self.where.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Fixed); self.where.changed.connect(self.pick_band); v.addWidget(self.where)
        self.box = W.QWidget(); b = W.QVBoxLayout(self.box); b.setContentsMargins(0, 0, 0, 0); b.setSpacing(9); hz = t(" Гц", " Hz"); a, z = G.LIMITS; self.lo, self.hi = num(20, a, math.floor(z / G.CLOSEST), 0, hz, w=96), num(80, math.ceil(a * G.CLOSEST), z, 0, hz, w=96)
        for i, (x, n) in enumerate(((self.lo, t("Нижняя граница", "Lower edge")), (self.hi, t("Верхняя граница", "Upper edge")))):
            x.setMinimumWidth(96); x.setAccessibleName(n); x.valueChanged.connect(lambda f, i=i: self.typed(i, f))
        b.addLayout(row(label(t("от", "from"), "muted"), self.lo, label(t("до", "to"), "muted"), self.hi, None)); b.addWidget(label(t("Границы можно тянуть на графике за ручки внизу.", "Drag the edges by the handles at the bottom of the chart."), "small", True))
        self.here, self.there = label("", "muted"), label("", "muted"); self.diff = W.QWidget(); self.diff.setLayout(row(self.here, None, self.there)); b.addWidget(self.diff); self.odd = label("", wrap=True); self.odd.setStyleSheet(f"color: {B.WARN};"); b.addWidget(self.odd); v.addWidget(self.box); v.addSpacing(6)
        self.hw = label(t("Как выровнять", "How to match"), "h"); v.addWidget(self.hw); g = W.QButtonGroup(self)
        self.ap = {k: Option(n, g, lambda: self.refresh()) for k, n in (("cut", t("Убавить громкие", "Cut the loud")), ("boost", t("Прибавить тихие", "Boost the quiet")))}
        self.own = Option(t("Свои значения…", "My own values…"), g, lambda: self.refresh(), t("Задать gain каждого саба самому.", "Set the gain of every sub yourself.")); self.ap["cut"].setChecked(True); [v.addWidget(x) for x in (*self.ap.values(), self.own)]
        v.addSpacing(6); self.g = W.QGridLayout(); self.g.setHorizontalSpacing(12); self.g.setVerticalSpacing(8); v.addLayout(self.g); v.addSpacing(4)
        self.clear = check(t("Сначала очистить фильтры", "Clear the filters first"), True, tip=t("Выходы сабов в нейтраль: PEQ, задержка, инверсия, кроссовер с сабсоником, FIR, компрессор. Другие выходы не трогаются, вход — только если включён общий PEQ.",
                                                                                                                        "Sub outputs to neutral: PEQ, delay, invert, crossover with subsonic, FIR, compressor. Other outputs are untouched; the input only if the shared PEQ is on."))
        v.addWidget(self.clear); v.addStretch(1); self.run = button(t("Замерить все сабы", "Measure all subs"), self.run_all); self.note = label("", "muted", True)
        self.app.job.statused.connect(lambda s, _x: self.busy_here() and self.note.setText(s))

    def choice(self):
        return next((k for k, x in self.ap.items() if x.isChecked()), "own")

    @property
    def p(self):
        return self.app.project

    def busy_here(self):
        return self.app.job.busy() and getattr(self, "mine", False)

    def levels(self, band=None):
        """Levels just measured; if there are none, from the project measurements. They are not mixed: their zero may differ. band: not the one in use but this one."""
        k = self.mode.value; band = band or G.band_of(self.p, k); new = {i: v for i, v in self.raw[k].items() if self.p.sub(i)}
        return G.compare(new, k, band) if new else G.from_project(self.p, k, band)

    # ---- where the levels are compared: the usual range or the user's own one, kept in the project for each place of the microphone
    def set_band(self, **k):
        """Change the own range. Nothing is redrawn here."""
        m = self.mode.value; self.p.bands[m] = dict(G.own_band(self.p, m), **k); self.app.touch()

    def pick_band(self, k):
        self.set_band(on=k == "own"); self.app.changed()

    def typed(self, i, f):
        """An edge from its field. When it comes too close to the other edge, that one gives way."""
        if self.lock:
            return
        x = G.own_band(self.p, self.mode.value); self.set_band(**(dict(lo=f, hi=max(x["hi"], math.ceil(f * G.CLOSEST))) if i == 0 else dict(hi=f, lo=min(x["lo"], math.floor(f / G.CLOSEST))))); self.app.changed()

    def spread(self, lv):
        """How far apart the subs play now if their levels are lv, dB; None: some are not known."""
        v = [lv[s["id"]] + self.p.trim.get(s["id"], 0.0) for s in self.p.subs if s["id"] in lv]; return max(v) - min(v) if len(v) == len(self.p.subs) > 1 else None

    def show_band(self, free):
        """The block on top: which range is in use and what it changes."""
        m = self.mode.value; x = G.own_band(self.p, m); a, b = G.USUAL[m]; hz = t("Гц", "Hz"); d = t("дБ", "dB"); self.lock = True; self.where.btn["usual"].setText(t("Обычный", "Usual") + f", {a:.0f}–{b:.0f} {hz}"); self.where.value = "own" if x["on"] else "usual"; self.where.btn[self.where.value].setChecked(True); self.lo.setValue(x["lo"]); self.hi.setValue(x["hi"]); self.lock = False
        [w.setEnabled(free) for w in (self.where, self.lo, self.hi)]; self.box.setVisible(x["on"])
        if not x["on"]:
            return
        now, was = self.spread(self.lv), self.spread(G.variants(self.p, self.levels(G.USUAL[m]), m)[0]); self.diff.setVisible(now is not None and was is not None)
        if now is not None and was is not None:
            bold = lambda v: f"<b style='color:{B.FG}'>{v:.1f} {d}</b>"; self.here.setText(t("Разница здесь ", "Apart here ") + bold(now)); self.there.setText(t("в обычном ", "in the usual ") + bold(was))
        c = self.curves().values(); lo, hi = (max(f[0] for f, *_x in c), min(f[-1] for f, *_x in c)) if c else (0, 1e9); a, b = x["lo"], x["hi"]; words = []
        if now is not None and (a < lo * 0.98 or b > hi * 1.02):
            words.append(t(f"Замеры есть на {lo:.0f}–{hi:.0f} Гц, дальше сравнивать нечего.", f"The measurements cover {lo:.0f}–{hi:.0f} Hz, there is nothing to compare beyond."))
        if m == "mlp" and b < a * G.NARROW:
            words.append(t("Диапазон узкий: всё может решить один пик комнаты. Лучше взять шире.", "A narrow range: one room peak may decide everything. A wider one is better."))
        self.odd.setText(" ".join(words)); self.odd.setVisible(bool(words))

    def differs(self, g):
        return any(abs(v - self.p.trim.get(i, 0.0)) > 0.05 for i, v in g.items())

    def refresh(self):
        auto = H.auto_dsp(self.app); on = self.app.cfg.hw["enabled"]; near = self.mode.value == "near"; free = not self.app.job.busy(); p = self.p
        self.clear.setVisible(auto); self.run.setVisible(auto); self.run.setEnabled(free); clear_layout(self.g); d = t(" дБ", " dB")
        self.lv, self.var = lv, var = G.variants(p, self.levels(), self.mode.value); k = self.choice(); want = var[k] if var and k != "own" else None; self.show_band(free)
        for c, x in enumerate([t("Саб", "Sub")] + (["⌀, ″"] if near else []) + [t("Сейчас", "Now"), t("Станет", "Then")]):
            self.g.addWidget(label(x, "muted"), 0, c)
        for r, s in enumerate(p.subs, 1):
            i = s["id"]; dot = f"<span style='color:{B.sub_color(p, r - 1)}'>●</span> "
            if auto or not on:
                self.g.addWidget(label(dot + s["name"][:16]), r, 0)
            else:
                b = button(t("Замер: ", "Measure: ") + s["name"][:12], lambda i=i: self.run_one(i)); b.setEnabled(free); self.g.addWidget(b, r, 0)
            c = 1
            if near:
                e = num(s.get("cone_in") or 0, 0, 32, 1, w=74, tip=t("Диаметр диффузора в дюймах. Нужен, только если сабы разные. 0 — не задан.", "Cone diameter in inches. Needed only if the subs differ. 0 means not set."))
                e.valueChanged.connect(lambda v, s=s: self.cone(s, v)); self.g.addWidget(e, r, c); c += 1
            self.g.addWidget(label(f"{lv[i] + p.trim.get(i, 0.0):.1f}{d}" if i in lv else "—"), r, c); self.g.addWidget(label(f"{lv[i] + want[i]:.1f}{d}" if want and i in lv else "—"), r, c + 1)
        self.g.setColumnStretch(0, 1); say = lambda g: ", ".join(f"{p.sub(i)['name']} {v:+.1f}{d}" for i, v in g.items() if v) or t("ничего менять не нужно", "nothing to change")
        self.ap["cut"].put((say(var["cut"]) + t(". Запас динамиков не тратится.", ". The drivers keep their headroom.")) if var else t("Тихий саб остаётся как есть, громкие опускаются к нему.", "The quiet sub stays, the loud ones come down to it.")); self.ap["boost"].put(say(var["boost"]) if var else t("Громкий саб остаётся как есть, тихие поднимаются к нему.", "The loud sub stays, the quiet ones go up to it.")); self.own.put(t("Вписать gain каждого саба", "Type in the gain of every sub"))
        [x.setEnabled(bool(var) and free) for x in self.ap.values()]; self.own.setEnabled(free)
        if not self.busy_here():
            self.say(var, near, on)
        if self.shown:
            self.shown()

    def act(self):
        """The main button: write the chosen way of matching."""
        k = self.choice(); self.ask_own() if k == "own" else self.apply(k)

    def say(self, var, near, on):
        p = self.p; col = B.MUTED; now = ", ".join(f"{s['name']} {p.trim[s['id']]:+.1f}" for s in p.subs if p.trim.get(s["id"])); d = max(var["boost"].values()) if var else 0
        if G.stale(p):
            x, col = t("Часть замеров сделана при другом уровне сабов. Пересчитайте их кнопкой в «Советах» или повторите.", "Some measurements were made at other sub levels. Recompute them in Advice or repeat."), B.WARN
        elif now:
            x = t(f"«Ноль» программы: {now} дБ. Прибавляется к gain сценариев и остаётся при возврате.", f"The program's zero: {now} dB. Added to scenario gains and kept on rollback.")
        elif p.matched and not p.matched.get("in_dsp", True):
            x = t("Уровни выровнены ручками сабов.", "Matched with the subs' own knobs.")
        elif not var:
            x = (t("Микрофон в 2 см от центра диффузора, у всех сабов одинаково.", "Microphone 2 cm from the cone center, the same for all subs.") if near else t("Микрофон на главном месте, на высоте головы.", "Microphone at the main seat, head height."))
            if not on:
                x = t("Нужны замеры всех сабов или доступ к микрофону.", "Needs all subs measured, or microphone access.")
        elif d < 0.5:
            x, col = t("Уровни уже совпадают.", "The levels already match."), B.GOOD
        else:
            x = t(f"Разница {d:.1f} дБ. Лучше выровнять до расчёта.", f"{d:.1f} dB apart. Better matched before the run.")
        self.note.setText(x); self.note.setStyleSheet(f"color: {col};")

    def cone(self, s, v):
        s["cone_in"] = v if v >= 3 else 0.0; self.app.touch(); QtCore.QTimer.singleShot(0, self.refresh)

    # ---- measuring
    def _rig(self):
        rig = H.make_rig(self.app, near=self.mode_ == "near"); rig.cur_pos = self.p.mlp_id()
        if self.mode_ == "near":
            rig.st.level_dbfs -= NEAR_DROP; rig.spl, rig.has_spl = M.spl_offset(rig.st, rig.cal)
        return rig

    def _where(self, name):
        return t(f"Поставьте микрофон в 2 см от центра диффузора «{name}».", f"Place the microphone 2 cm from the center of the “{name}” cone.")

    def _go(self, job, done):
        self.mine = True
        if self.app.job.start(job, lambda r: (setattr(self, "mine", False), done(r)), lambda _e: (setattr(self, "mine", False), self.refresh())):
            self.refresh()
        else:
            self.mine = False

    def run_all(self):
        if H.outputs_clash(self.p):
            return self.app.say(H.clash_text())
        clear = self.clear.isChecked(); near = self.mode.value == "near"; pr = self.app.cfg.hw["preset"]
        how = t("Перед каждым сабом программа попросит переставить микрофон.", "You will be asked to move the microphone before each sub.") if near else t("Поставьте микрофон на главное место. Сабы сыграют по очереди сами.", "Place the microphone at the main seat. The subs play one by one.")
        if clear:
            if PrepDialog(self.app, t(f"Фильтры сабов {H.in_place(self.app)} будут стёрты, включая сабсоник. Затем начнётся замер. ", f"The sub filters {H.in_place(self.app)} will be erased, including subsonic. Then the measurement starts. ") + how).exec() != W.QDialog.DialogCode.Accepted:
                return
        elif not self.app.yes(t("Фильтры останутся, gain выходов сабов на время замера станет 0 дБ. ", "Filters stay; the sub output gain is 0 dB during the measurement. ") + how):
            return
        if not self.p.mlp_id():
            self.p.add_position()
        self.mode_ = self.mode.value; subs = [dict(s) for s in self.p.subs]; old = dict(self.p.trim); job = self.app.job; key = self.app.cfg.key()

        def work():
            rig = self._rig(); out = {}
            try:
                rig.clear({}) if clear else rig.set_gains({})
                for s in subs:
                    if near and not job.ask(self._where(s["name"])) or job.stop_ev.is_set():
                        raise RuntimeError(t("остановлено", "stopped"))
                    rig.solo(s["id"]); f, Hh = rig.measure(rig.cur_pos, s["id"]); out[s["id"]] = (f, Hh, rig.st, rig.last)
            finally:
                rig.release()
                if old:                         # until an option is chosen the previous matching stays in force
                    rig.set_gains(old)
            return out

        def done(out):
            if clear:
                self.app.cfg.state[key] = dict(clean=True, scenario=None, time=H.stamp()); self.app.cfg.save()
            self.got(out, 0.0, clear and not near)
        self._go(work, done)

    def run_one(self, sid):
        if not self.p.mlp_id():
            self.p.add_position()
        self.mode_ = self.mode.value; name = self.p.sub(sid)["name"]; near = self.mode_ == "near"; base = self.p.trim.get(sid, 0.0)

        def work():
            rig = self._rig(); q = t(f"Оставьте включённым только «{name}», остальные сабы выключите.\n", f"Leave only “{name}” on, turn the other subs off.\n")
            if not self.app.job.ask(q + (self._where(name) if near else t("Микрофон на главном месте.", "Microphone at the main seat."))):
                return {}
            rig.cur_solo = sid; f, Hh = rig.measure(rig.cur_pos, sid); return {sid: (f, Hh, rig.st, rig.last)}
        self._go(work, lambda out: self.got(out, base))

    def curves(self):
        """Curves behind the levels: sub -> (f, H, dB to add so that they stand where the sub plays now)."""
        k = self.mode.value; p = self.p; new = {i: v for i, v in self.raw[k].items() if p.sub(i)}
        if new:
            return {i: (f, h, p.trim.get(i, 0.0) - b) for i, (f, h, b) in new.items()}
        out = {}
        for s in p.subs:
            i = s["id"]; m = p.find(p.mlp_id(), f"sub:{i}") if k == "mlp" else next((x for x in p.measurements if x.source == f"nf_cone:{i}" and not x.excluded), None)
            if m is not None:
                out[i] = (m.freq, m.H, p.trim.get(i, 0.0) - G.base_of(p, m, i))
        return out

    def got(self, out, base, keep=False):
        if self.mode.value != self.mode_:
            self.mode.set(self.mode_)
        for sid, (f, Hh, _s, _r) in out.items():
            self.raw[self.mode_][sid] = (f, Hh, base)
        if out and self.mode_ == "mlp":
            self.sweeps = dict(out) if keep else {}
        self.refresh(); weak = [self.p.sub(k)["name"] for k, v in out.items() if v[3].snr_db < 20]
        if weak:
            self.note.setText(t("Слишком тихо над шумом: ", "Too close to the noise: ") + ", ".join(weak) + t(". Прибавьте громкость и повторите.", ". Turn it up and repeat.")); self.note.setStyleSheet(f"color: {B.WARN};")

    def own_sweeps(self):
        p = self.p
        if self.mode_ != "mlp" or set(self.sweeps) != {s["id"] for s in p.subs}:
            return {}
        rew = any(m.source and m.source.startswith("sub:") and not m.excluded and m.meta.get("origin") != "builtin" for m in p.measurements)
        return {} if rew else self.sweeps

    def has_subs(self):
        return any(m.source and m.source.startswith("sub:") for m in self.p.measurements)

    def ask_own(self):
        self.mode_ = self.mode.value; self.ask_write(True)

    def ask_write(self, now=False):
        sw = self.own_sweeps(); lv = G.variants(self.p, self.levels(), self.mode.value)[0]
        self.dialog = WriteDialog(self, lv, self.var, bool(sw) or self.has_subs(), bool(sw), now); self.dialog.open()

    def apply(self, k):
        self.mode_ = self.mode.value
        if H.auto_dsp(self.app):
            return self.ask_write()
        self.by_hand(self.var[k])

    def by_hand(self, g):
        g = dict(g); rows = "\n".join(f"{s['name']}: {g[s['id']]:+.1f} " + t("дБ", "dB") for s in self.p.subs)
        b = W.QMessageBox(self.app); b.setWindowTitle(B.APP); b.setText(rows + t("\n\nГде вы это выставите?", "\n\nWhere will you set this?"))
        a1 = b.addButton(t("В gain эквалайзера", "In the equalizer gain"), W.QMessageBox.ButtonRole.YesRole); a2 = b.addButton(t("Ручками сабов", "With the subs' knobs"), W.QMessageBox.ButtonRole.NoRole)
        b.addButton(t("Отмена", "Cancel"), W.QMessageBox.ButtonRole.RejectRole); b.exec()
        if b.clickedButton() in (a1, a2):
            self.commit(g, b.clickedButton() is a1, self.has_subs() and self.app.yes(t("Обновить замеры в проекте под новые уровни? Перемерять не нужно, это точный пересчёт. «Все вместе» стоит повторить.",
                                                                                       "Update the project measurements to the new levels? No need to measure again, this is exact. Repeat the combined ones.")))

    def write(self, g, shift):
        if not H.auto_dsp(self.app):
            return self.by_hand(g)
        g = dict(g); self._go(lambda: self._rig().set_gains(g) or True, lambda _r: self.commit(g, True, shift))

    def commit(self, g, in_dsp, shift):
        p = self.p; sw = self.own_sweeps(); p.snapshot(t("Перед выравниванием уровней", "Before level matching"))
        if shift and sw:
            for sid, res in sw.items():
                H.store_measurement(self.app, res, p.mlp_id(), f"sub:{sid}").meta["trim"] = 0.0
        ch = G.commit(p, g, self.mode_, in_dsp, shift); self.sweeps = {}
        if in_dsp and H.auto_dsp(self.app):
            H.store_zero(self.app)
        if not in_dsp:
            self.raw = {"near": {}, "mlp": {}}
        self.app.changed(); self.app.say(t("Уровни сабов выровнены.", "Sub levels matched.") + (t(" Сценарии посчитаны на старых уровнях: пересчитайте их.", " Scenarios used the old levels: run them again.") if ch and p.scenarios else ""))


class SetupPanel(W.QWidget):
    """Subs and seats: names, outputs, boxes, importance. It stands beside the files and, wide, on Preparation."""

    def __init__(self, app, wide=False):
        super().__init__(); self.app = app; o = self.lay = W.QBoxLayout(W.QBoxLayout.Direction.LeftToRight if wide else W.QBoxLayout.Direction.TopToBottom, self); o.setContentsMargins(*((0, 0, 0, 0) if wide else (12, 10, 12, 12))); o.setSpacing(28 if wide else 10); self.wide = wide; self.left, self.right = W.QVBoxLayout(), W.QVBoxLayout()
        for v in (self.left, self.right):
            v.setSpacing(7); o.addLayout(v, 1 if wide else 0)
        if not wide:
            o.addStretch(1)

    @property
    def p(self):
        return self.app.project

    def refresh(self):
        clear_layout(self.left); clear_layout(self.right); p = self.p; auto = not H.own_eq(p); v = self.left
        v.addWidget(label(t("Сабы", "Subs"), "h"))
        for s in p.subs:
            e = W.QLineEdit(s["name"]); e.setAccessibleName(t("Название саба", "Sub name")); e.editingFinished.connect(lambda s=s, e=e: self.rename(s, e)); it = [label(f"<span style='color:{B.sub_color(p, p.subs.index(s))}'>●</span>"), e]
            if auto:
                if H.APO:
                    o = combo(H.CHANNELS, H.out_of(p, s), tip=t("Канал звуковой карты, к которому подключён саб. Не выбирайте каналы, на которых играют колонки", "Sound card channel this sub is connected to. Do not choose channels used by speakers"))
                    o.activated.connect(lambda i, s=s: (s.update(apo_ch=H.CHANNELS[i]), self.later()))
                else:
                    o = combo([t("Выход ", "Output ") + str(i) for i in range(1, 5)], H.out_of(p, s), tip=t("Выход miniDSP, к которому подключён саб", "miniDSP output of this sub"))
                    o.activated.connect(lambda i, s=s: (s.update(output=f"Output {i + 1}"), self.later()))
                it.append(o)
            q = check(t("Закрытый", "Sealed"), s.get("sealed"), lambda on, s=s: (s.update(sealed=bool(on)), self.later()), t("Закрытый ящик без порта. Без галочки саб считается фазоинвертором, это безопаснее. Пассивный излучатель тоже считайте фазоинвертором.", "A closed box without a port. Without the tick the sub is treated as ported, which is safer. Treat a passive radiator as ported too."))
            if self.wide:
                it.append(q)
            if len(p.subs) > 1:
                it.append(self.cross(lambda s=s: self.del_sub(s), t("Убрать саб", "Remove the sub")))
            v.addLayout(row(*it, spacing=6))
            if not self.wide:
                r = row(q, None); r.setContentsMargins(18, 0, 0, 4); v.addLayout(r)
        v.addLayout(row(button(t("Добавить саб", "Add a sub"), lambda: (p.add_sub(), self.later())), button(t("Куда поставить сабы…", "Where to put the subs…"), self.app.open_places, tip=t("Замерить саб на нескольких возможных местах и сравнить все сочетания", "Measure a sub at several possible places and compare all combinations")), None)); v.addStretch(1); v = self.right
        if not self.wide:
            v.addWidget(line())
        tip = t("Важность места для расчёта: 2 — вдвое важнее обычного, 0 — место не учитывать. Влияет на разброс между местами и гашение; ровность считается по главному месту.", "How much the seat matters to the run: 2 is twice the usual, 0 ignores the seat. It affects the seat-to-seat spread and cancellation; flatness is judged at the main seat."); many = len(p.positions) > 1; h = label(t("Важность", "Importance") if many else "", "muted"); h.setToolTip(f"<p>{tip}</p>" if many else "")
        v.addLayout(row(label(t("Точки прослушивания", "Listening positions"), "h"), None, h)); self.grp = W.QButtonGroup(self)
        for q in p.positions:
            e = W.QLineEdit(q["name"]); e.setAccessibleName(t("Название точки", "Position name")); e.editingFinished.connect(lambda q=q, e=e: self.rename(q, e)); r = W.QRadioButton("MLP"); r.setToolTip(t("Главное место", "Main listening position")); r.setChecked(q["id"] == p.mlp_id()); self.grp.addButton(r)
            r.clicked.connect(lambda _=0, q=q: (p.set_mlp(q["id"], user=True), self.later())); n = sum(1 for m in p.measurements if m.pos == q["id"] and not m.excluded)
            v.addLayout(row(e, r, label(t(f"{n} зам.", f"{n} meas.") + (t(" · доп.", " · extra") if q.get("extra") else ""), "muted"), *([self.weight(q, tip)] if many else []), self.cross(lambda q=q: self.del_pos(q), t("Убрать точку", "Remove the position")), spacing=6))
        v.addLayout(row(button(t("Добавить точку", "Add a position"), lambda: (p.add_position(), self.later())), None)); v.addStretch(1)

    @staticmethod
    def cross(fn, tip):
        b = button("✕", fn, "quiet", tip); b.setAccessibleName(tip); b.setFixedWidth(30); return b

    def weight(self, q, tip):
        """Importance of a seat. The main seat cannot be ignored."""
        x = num(max(float(q.get("weight", 1.0)), 0.1 if q.get("mlp") else 0), 0.1 if q.get("mlp") else 0, 10, 1, "", 0.5, tip, w=62); x.setAccessibleName(t("Важность", "Importance"))

        def put(v):
            q["weight"] = float(v); self.app.touch(); self.app.stale_all("meas")
        x.valueChanged.connect(put); return x

    def later(self):
        QtCore.QTimer.singleShot(0, self.app.changed)

    def del_sub(self, s):
        if self.app.yes(t(f"Убрать «{s['name']}»? Его замеры останутся в списке без разметки, сценарии придётся пересчитать.", f"Remove “{s['name']}”? Its measurements stay in the list without a label; scenarios must be run again.")):
            self.p.snapshot(t("Перед удалением саба", "Before removing a sub")); self.p.remove_sub(s["id"]); self.later()

    def del_pos(self, q):
        if not any(m.pos == q["id"] for m in self.p.measurements) or self.app.yes(t(f"Убрать точку «{q['name']}»? Её замеры останутся без точки.", f"Remove “{q['name']}”? Its measurements lose their position.")):
            self.p.snapshot(t("Перед удалением точки", "Before removing a position")); self.p.remove_position(q["id"]); self.later()

    def rename(self, obj, e):
        x = e.text().strip()
        if x and x != obj["name"]:
            obj["name"] = x; self.later()


class MeasPage(DockPage):
    def __init__(self, app):
        super().__init__(app)
        c = W.QWidget(); c.setObjectName("page"); v = W.QVBoxLayout(c); v.setContentsMargins(24, 16, 24, 12); v.setSpacing(8)
        self.count = label("", "muted"); self.step = Segments([("meas", t("С мест", "At the seats")), ("near", t("Профиль сабов", "Sub profile")), ("files", t("Файлы и кривые", "Files and curves"))], "files"); self.step.changed.connect(self.elsewhere); v.addLayout(self.head(t("Замеры", "Measurements"), self.step))
        self.b_add = button(t("Добавить файлы", "Add files"), self.add, tip=t("Экспорт из REW: Measurement as text, с фазой и без сглаживания", "From REW: Measurement as text, with phase and no smoothing")); self.b_next = button(t("Дальше: расчёт", "Next: the run"), lambda: self.app.show_page("opt")); self.foot(self.b_add, self.b_next)
        self.b_setup = button(t("Сабы и точки", "Subs and positions"), lambda: self.show_dock(self.docks[0]), tip=t("Названия, выходы, корпус и важность мест рядом со списком файлов. То же самое есть на шаге «Подготовка».", "Names, outputs, boxes and importance of the seats beside the list of files. The same is on Preparation.")); v.addLayout(row(self.count, None, self.b_setup,
                        button("?", lambda: (self.app.pages["help"].kind.set("files"), self.app.show_page("help", True)), tip=t("Как экспортировать из REW", "How to export from REW")), button(t("Исключить / вернуть", "Exclude / restore"), self.exclude), button(t("Удалить", "Delete"), self.delete)))
        sp = W.QSplitter(Qt.Orientation.Vertical); sp.setHandleWidth(8); v.addWidget(sp, 1)
        up = W.QWidget(); u = W.QVBoxLayout(up); u.setContentsMargins(0, 0, 0, 0); u.setSpacing(6)
        self.tab = table([t("Замер", "Measurement"), t("Точка", "Position"), t("Источник", "Source"), t("Заметки", "Notes")])
        hh = self.tab.horizontalHeader(); hh.setSectionResizeMode(W.QHeaderView.ResizeMode.Stretch)
        self.tab.itemChanged.connect(self.ticked); self.tab.itemSelectionChanged.connect(self.on_sel)
        for k, f in ((QtGui.QKeySequence(QtGui.QKeySequence.StandardKey.Delete), self.delete), (QtGui.QKeySequence("Space"), self.toggle)):
            QtGui.QShortcut(k, self.tab, f, context=Qt.ShortcutContext.WidgetShortcut)
        u.addWidget(self.tab, 1); self.a_pos, self.a_src = combo([]), combo([]); self.a_pos.setMinimumWidth(110); self.a_src.setMinimumWidth(190)
        self.a_btn = button(t("Назначить", "Assign"), self.assign); self.tpl = W.QLineEdit(); self.tpl.setMaximumWidth(150)
        self.tpl.setToolTip(t("Шаблон имени файла: {p} — номер точки, {s} — номер саба", "File name template: {p} is the position number, {s} the sub number")); self.tpl.editingFinished.connect(self.template)
        u.addLayout(row(label(t("Выделенным:", "Selected:"), "muted"), self.a_pos, self.a_src, self.a_btn, None, label(t("Шаблон имени", "Name template"), "muted"), self.tpl)); sp.addWidget(up)
        box, b = frame(None, (0, 4, 0, 0), True); b.setSpacing(4)
        self.phase = check(t("Фаза", "Phase"), True, lambda on: self.ph.setVisible(on)); b.addLayout(row(label(t("Отмеченные замеры", "Ticked measurements"), "h"), None, self.phase))
        inner = W.QSplitter(Qt.Orientation.Vertical); inner.setHandleWidth(4); b.addWidget(inner, 1)
        self.ch = Chart(t("дБ", "dB"), t("дБ", "dB"), key="meas", smooth=12, legend=False); self.ph = Chart("°", "°", 0, master=self.ch); self.ch.on_change = self.recolour; self.ch.on_hide = self.tick_one; self.ch.params = lambda _f, _y: [param("phase", t("Фаза", "Phase"), "check", self.phase.isChecked(), self.phase.setChecked)]; self.ph.setXLink(self.ch); self.ch.links, self.ph.links = [self.ph], [self.ch]
        self.ph.getPlotItem().getAxis("left").setTicks([[(-180, "−180"), (0, "0"), (180, "180")]]); self.ph.setMouseEnabled(y=False)
        inner.addWidget(self.ch); inner.addWidget(self.ph); inner.setSizes([500, 110]); inner.setStretchFactor(0, 5); inner.setStretchFactor(1, 1)
        sp.addWidget(box); sp.setSizes([270, 500]); sp.setStretchFactor(1, 1); self.setCentralWidget(c)
        self.setup = SetupPanel(self.app); self.setup.refresh(); self.dock(t("Сабы и точки", "Subs and positions"), self.setup, Qt.DockWidgetArea.RightDockWidgetArea, scroll=True, shown=False)
        self.level = LevelPanel(self)

    def elsewhere(self, k):
        """The other two views of this step are on the microphone page."""
        if k != "files":
            self.step.btn["files"].setChecked(True); self.step.value = "files"; self.app.pages["mic"].kind.set(k); self.app.show_page("mic")

    # ---- files
    def add(self):
        fs, _ = W.QFileDialog.getOpenFileNames(self, t("Замеры REW", "REW measurements"), "", "REW (*.txt *.frd *.wav)")
        if fs:
            a, err = self.p.add_files(fs)
            if err:
                W.QMessageBox.warning(self, B.APP, "\n".join(tr(x) for x in err))
            self.app.changed(t(f"Импорт файлов: {len(a)}", f"Import: {len(a)} files")); self.check_import(a)

    def check_import(self, ms):
        """The file was read but something is missing: say so at once and show how to export."""
        ms = [m for m in ms if m.source not in ("noise", "verify")]; bad = []
        n = lambda q: ", ".join(m.filename for m in q[:6]) + ("…" if len(q) > 6 else "")
        for q, x in (([m for m in ms if not m.meta.get("has_phase", True)], t("Нет фазы, свести сабы по ним нельзя", "No phase, so the subs cannot be aligned")), ([m for m in ms if "/" in str(m.meta.get("smoothing", ""))], t("Включено сглаживание, затухание и фаза исказятся", "Smoothing is on, which distorts decay and phase")),
                     ([m for m in ms if m.meta.get("has_phase", True) and not m.meta.get("timing_ref")], t("Не видно опорного сигнала времени, задержки между сабами могут быть неверны", "No timing reference found, so delays between subs may be wrong"))):
            if q:
                bad.append(f"• {x}:\n{n(q)}")
        if bad:
            b = W.QMessageBox(self.app); b.setWindowTitle(B.APP); b.setText(t("Файлы добавлены, но их лучше экспортировать заново.", "The files were added, but it is better to export them again.") + "\n\n" + "\n\n".join(bad)); h = b.addButton(t("Как экспортировать из REW", "How to export from REW"), W.QMessageBox.ButtonRole.HelpRole); b.addButton(W.QMessageBox.StandardButton.Ok); b.exec()
            if b.clickedButton() is h:
                self.app.pages["help"].kind.set("files"); self.app.show_page("help", True)

    def template(self):
        x = self.tpl.text().strip()
        if x and x != self.p.template:
            self.p.template = x; self.p.relabel_all(); self.app.changed()

    def sel(self):
        ms = self.p.measurements; return [ms[i.row()] for i in self.tab.selectionModel().selectedRows() if i.row() < len(ms)]

    def on_sel(self):
        self.a_btn.setEnabled(bool(self.sel())); self.draw()

    def assign(self):
        i = self.a_pos.currentIndex(); src = self.srcs[self.a_src.currentIndex()][0]
        for m in self.sel():
            if i < len(self.p.positions):
                m.pos = self.p.positions[i]["id"]
            m.source, m.auto = src, False
        self.app.changed()

    def exclude(self):
        s = self.sel()
        for m in s:
            m.excluded = not m.excluded; m.meta.pop("show", None)
        if s:
            self.app.changed()

    def toggle(self):
        s = self.sel(); on = not all(self.shown(m) for m in s)
        for m in s:
            m.meta["show"] = on
        self.app.touch(); self.refresh()

    def delete(self):
        s = self.sel()
        if s and self.app.yes(t("Удалить из проекта? Файлы на диске не трогаются.", "Delete from the project? Files on disk are not touched.") + "\n\n" + "\n".join("• " + m.filename for m in s[:10]) + ("\n…" if len(s) > 10 else "")):
            r = min(self.p.measurements.index(m) for m in s); ids = {m.id for m in s}; self.p.snapshot(t("Перед удалением замеров", "Before deleting measurements"))
            self.p.measurements = [m for m in self.p.measurements if m.id not in ids]; self.app.changed(); self.tab.selectRow(min(r, self.tab.rowCount() - 1)); self.tab.setFocus()

    @staticmethod
    def shown(m):
        v = m.meta.get("show"); return (not m.excluded) if v is None else bool(v)

    def ticked(self, it):
        if it.column() == 0:
            self.p.measurements[it.row()].meta["show"] = it.checkState() == Qt.CheckState.Checked; self.app.touch(); self.draw()

    def tick_one(self, key, on):
        """A curve hidden from the menu of the chart is the same as an unticked measurement."""
        r = next((i for i, m in enumerate(self.p.measurements) if m.id == key), None)
        if r is not None:
            self.tab.item(r, 0).setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)

    def recolour(self):
        """The look of the chart has changed: the marks in the list follow it."""
        self.tab.blockSignals(True)
        for r, m in enumerate(self.p.measurements):
            px = QtGui.QPixmap(14, 14); px.fill(QtGui.QColor(self.ch.colour(m.id, B.CURVES[r % len(B.CURVES)]))); self.tab.item(r, 0).setIcon(QtGui.QIcon(px))
        self.tab.blockSignals(False); self.draw()

    def refresh(self):
        p = self.p; keep = {m.id for m in self.sel()}; self.tab.blockSignals(True); self.tab.setRowCount(len(p.measurements))
        for r, m in enumerate(p.measurements):
            note = [t("исключён", "excluded")] if m.excluded else []
            if not m.meta.get("has_phase", True) and m.source not in ("noise", "verify"):
                note.append(t("нет фазы", "no phase"))
            if m.meta.get("snr") is not None:
                note.append(t(f"запас {m.meta['snr']:.0f} дБ", f"SNR {m.meta['snr']:.0f} dB"))
            if m.meta.get("dated"):
                note.append(str(m.meta["dated"]))
            pos = p.pos(m.pos)["name"] + (" · MLP" if m.pos == p.mlp_id() else "") if m.pos and p.pos(m.pos) else "—"
            for c, tx in enumerate((m.filename, pos, self.app.source_title(m.source), " · ".join(note))):
                it = W.QTableWidgetItem(tx)
                if c == 0:
                    it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable); it.setCheckState(Qt.CheckState.Checked if self.shown(m) else Qt.CheckState.Unchecked)
                    px = QtGui.QPixmap(14, 14); px.fill(QtGui.QColor(self.ch.colour(m.id, B.CURVES[r % len(B.CURVES)]))); it.setIcon(QtGui.QIcon(px))
                if m.excluded:
                    it.setForeground(QtGui.QColor(B.OFF))
                self.tab.setItem(r, c, it)
        self.tab.clearSelection()
        for r, m in enumerate(p.measurements):
            if m.id in keep:
                self.tab.selectionModel().select(self.tab.model().index(r, 0), QtCore.QItemSelectionModel.SelectionFlag.Select | QtCore.QItemSelectionModel.SelectionFlag.Rows)
        self.tab.blockSignals(False); self.count.setText(t(f"замеров: {len(p.measurements)}", f"measurements: {len(p.measurements)}")); self.tpl.setText(p.template)
        self.srcs = [(k, self.app.source_title(k)) for k in [f"sub:{s['id']}" for s in p.subs] + ["sum", "verify"] + [f"spk:{k}" for k in "LRC"] + [f"chk:{k}" for k in "LRC"] + [f"nf_{a}:{s['id']}" for s in p.subs for a in ("cone", "port")] + ["noise"]]
        for w, items in ((self.a_pos, [q["name"] for q in p.positions]), (self.a_src, [x[1] for x in self.srcs])):
            i = w.currentIndex(); w.clear(); w.addItems(items); w.setCurrentIndex(max(0, min(i, len(items) - 1)))
        self.setup.refresh(); self.level.refresh(); self.on_sel(); n, full = p.done_of(); self.prime(self.b_next if n and n == full else self.b_add); self.foot_hint.setText(t(f"Замерено {n} из {full}: каждый саб отдельно в каждой точке.", f"{n} of {full} measured: every sub alone at every position."))

    def draw(self):
        self.ch.reset(); self.ph.reset(); sel = {m.id for m in self.sel()}; ys = []; f1 = 100.0
        for r, m in enumerate(self.p.measurements):
            if not self.shown(m):
                continue
            f = dsp.log_grid(max(10, m.freq[0]), min(300, m.freq[-1]), 48); Hh = dsp.interp_complex(m.freq, m.H, f); y = self.ch.level(f, Hh); f1 = max(f1, f[-1])
            if m.source != "noise":
                ys.append(y)
            kw = dict(key=m.id, color=B.CURVES[r % len(B.CURVES)], dash=m.excluded, alpha=0.35 if sel and m.id not in sel else 1.0, z=5 if m.id in sel else 1)
            self.ch.curve(f, y, m.filename, width=3 if m.id in sel else 1.8, **kw)
            if m.meta.get("has_phase", True):
                fp, yp = wrap_phase(f, Hh); self.ph.curve(fp, yp, m.filename, width=1.2, **kw)
        if ys:
            a = np.concatenate(ys); self.ch.view(10, f1, np.percentile(a, 1) - 6, a.max() + 4); self.ph.home = (1, math.log10(f1), -200, 200); self.ph.setYRange(-200, 200, padding=0)
