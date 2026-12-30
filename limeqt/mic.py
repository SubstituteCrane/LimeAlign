"""Microphone page: built-in measurements and the near-field profile of the subs."""
from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt

from subopt import dsp, measure as M, profile as PF
from subopt.i18n import tr
from . import base as B, hw as H
from .chart import Chart
from .live import MicStrip
from .base import t, label, button, row, check, combo, frame, Segments, DockPage, clear_layout, LogBox
from .physics import ask


class MicPage(DockPage):
    def __init__(self, app):
        super().__init__(app); self.last = None
        c = W.QWidget(); c.setObjectName("page"); v = W.QVBoxLayout(c); v.setContentsMargins(12, 12, 12, 0); v.setSpacing(8)
        self.kind = Segments([("meas", t("Замеры на местах", "Seat measurements")), ("near", t("Профиль сабов", "Sub profile"))], "meas"); self.kind.changed.connect(lambda _k: self.refresh())
        v.addLayout(row(self.kind, None, ask(app, "measure"), button(t("SPL-метр", "SPL meter"), app.open_spl), button(t("Генератор", "Generator"), app.open_gen),
                        button(t("Проверить уровень", "Check level"), self.level, tip=t("Короткий шум на уровне свипа: хватает ли громкости и нет ли перегруза", "A short noise at sweep level: is it loud enough, is there overload")),
                        button(t("Замер шума", "Measure noise"), self.noise, tip=t("Замер тишины: насколько сабы громче фона", "Records silence: how far the subs are above the background"))))
        self.off, o = frame(); o.addLayout(row(label(t("Доступ к микрофону и miniDSP выключен.", "Microphone and miniDSP access is off.")), None, button(t("Открыть «Оборудование»", "Open Hardware"), lambda: app.show_page("hw"), "go"))); v.addWidget(self.off)
        self.meas, m = frame(); self.strip = MicStrip(app); r = W.QHBoxLayout(); r.setSpacing(8); r.addWidget(self.meas, 1); r.addWidget(self.strip, 1); v.addLayout(r)
        self.pos = combo([]); self.pos.setMinimumWidth(130); self.pos.currentIndexChanged.connect(lambda _i: self.moved())
        m.addLayout(row(label(t("Микрофон стоит:", "Microphone at:"), "muted"), self.pos, button(t("Новая точка", "New position"), self.new_pos), None)); self.btns = W.QVBoxLayout(); self.btns.setSpacing(6); m.addLayout(self.btns); m.addWidget(self.order_lbl()); m.addStretch(1)
        self.near, n = frame(); v.addWidget(self.near)
        n.addWidget(label(t("Микрофон в 2 см от центра диффузора, потом у края порта. По провалу у диффузора программа найдёт настройку порта и поставит безопасные пределы.",
                            "Microphone 2 cm from the cone center, then at the port edge. The program finds the port tuning from the cone dip and sets safe limits."), "muted", True)); self.nf = W.QGridLayout(); n.addLayout(self.nf)
        self.res = label("", "h", True); v.addWidget(self.res)
        box, b = frame(None, (10, 8, 10, 8)); self.ch = Chart(t("дБ", "dB"), t("дБ", "dB"), key="mic", smooth=12); self.ch.on_change = self.draw; b.addWidget(self.ch); v.addWidget(box, 1); self.setCentralWidget(c)
        w = W.QWidget(); l1 = W.QVBoxLayout(w); l1.setContentsMargins(10, 6, 10, 10); self.log = LogBox(); l1.addWidget(self.log); d = self.dock(t("Журнал", "Log"), w, Qt.DockWidgetArea.BottomDockWidgetArea)
        self.resizeDocks([d], [130], Qt.Orientation.Vertical); app.job.logged.connect(self.log.add)

    def order_lbl(self):
        self.order = label("", "muted", True); return self.order

    def pid(self):
        if not self.p.positions:
            self.p.add_position(); self.app.changed()
        i = self.pos.currentIndex(); return self.p.positions[max(0, min(i, len(self.p.positions) - 1))]["id"]

    def moved(self):
        """Another position is chosen: its curves, and whether it takes part in the run."""
        self.draw(); self.state()

    def state(self):
        """Under the buttons: which measurements of this position the run will use."""
        p = self.p
        if self.kind.value == "near" or not p.positions:
            return self.res.setText("")
        q = p.positions[max(0, self.pos.currentIndex())]; have = [(s["name"], p.find(q["id"], f"sub:{s['id']}")) for s in p.subs]; miss = [n for n, m in have if m is None]; name = q["name"]; c = B.WARN
        if len(miss) == len(have):
            x = t(f"{name}: замеров ещё нет.", f"{name}: no measurements yet."); c = B.MUTED
        elif miss:
            x = t(f"{name}: не хватает замера: {', '.join(miss)}. Пока его нет, точка в расчёт не войдёт.", f"{name}: missing: {', '.join(miss)}. Until it is measured, this position is not used in the run.")
        elif q["id"] not in p.opt_inputs()[0]:
            x = t(f"{name}: все сабы замерены, но в расчёте точка не участвует: важность 0 или она дополнительная.", f"{name}: all subs are measured, but the run does not use this position: its importance is 0 or it is an extra one.")
        else:
            x = t(f"{name}: в расчёт пойдут ", f"{name}: the run will use ") + ", ".join(n + (f" ({m.meta['time']})" if m.meta.get("time") else "") for n, m in have) + "."; c = B.GOOD
        self.res.setText(x); self.res.setStyleSheet(f"color: {c};")

    def new_pos(self):
        self.p.add_position(); self.app.changed(); self.pos.setCurrentIndex(len(self.p.positions) - 1)

    def refresh(self):
        p = self.p; on = self.app.cfg.hw["enabled"]; near = self.kind.value == "near"; auto = H.auto_dsp(self.app)
        self.off.setVisible(not on); self.meas.setVisible(on and not near); self.near.setVisible(near); self.strip.setVisible(bool(on)); self.order.setVisible(len(p.positions) > 1); i = self.pos.currentIndex(); self.pos.blockSignals(True); self.pos.clear(); self.pos.addItems([self.app.pos_title(q["id"]) for q in p.positions])
        ids = [q["id"] for q in p.positions]; self.pos.setCurrentIndex(i if 0 <= i < len(ids) else (ids.index(p.mlp_id()) if p.mlp_id() in ids else 0)); self.pos.blockSignals(False)
        self.order.setText(t("Главное место меряйте последним и больше не трогайте микрофон.", "Measure the main seat last and leave the microphone there.") if len(ids) > 1 else "")
        clear_layout(self.btns); top, low = W.QHBoxLayout(), W.QHBoxLayout()
        if auto:
            self.btns.addLayout(top); top.addWidget(button(t("Все сабы по очереди", "All subs in turn"), lambda: self.sequence([self.pid()]), "go", t("Каждый саб отдельно, затем все вместе. Лишние выключаются сами.", "Each sub alone, then all together. The rest are muted automatically.")))
            if len(ids) > 1:
                top.addWidget(button(t("Обойти все точки", "Go through all positions"), self.tour, tip=t("Программа ведёт по точкам: сначала побочные, главное место последним", "The program guides you: side positions first, the main seat last")))
            top.addStretch(1)
        self.btns.addLayout(low)
        for s in p.subs:
            low.addWidget(button(s["name"], lambda s=s: self.one(f"sub:{s['id']}", s["id"])))
        low.addWidget(button(t("Все вместе", "All together"), lambda: self.one("sum", None))); low.addStretch(1)
        clear_layout(self.nf)
        for r, s in enumerate(p.subs):
            pr = p.profiles.get(s["id"]) or {}; self.nf.addWidget(label(s["name"]), r, 0)
            sealed = bool(s.get("sealed"))
            for c, (k, n) in enumerate((("cone", t("Диффузор", "Cone")), ("port", t("Порт", "Port"))), 1):
                if sealed and k == "port":
                    continue
                b = button(n, lambda s=s, k=k: self.one(f"nf_{k}:{s['id']}", s["id"])); b.setEnabled(bool(on)); self.nf.addWidget(b, r, c)
            have = any(self.near_files(s["id"])); a = button(t("Проверить корпус", "Check the box") if sealed else t("Найти настройку порта", "Find the port tuning"), lambda s=s: self.analyze(s)); a.setEnabled(have); self.nf.addWidget(a, r, 3)
            x = t(f"Порт {pr['fb']:.0f} Гц: сабсоник {pr['subsonic_hz']:g} Гц, без подъёмов ниже {pr['noboost_below']:g} Гц", f"Port {pr['fb']:.0f} Hz: subsonic {pr['subsonic_hz']:g} Hz, no boost below {pr['noboost_below']:g} Hz") if pr.get("fb") and not sealed else ("" if have else t("нужен замер", "needs a measurement"))
            x = self.box_text(pr["box"]) if sealed and pr.get("box") else x; lt = self.p.constraints[s["id"]].lt if sealed else None; x += (("  ·  " if x else "") + f"Linkwitz {lt[0]:g} → {lt[2]:g} " + t("Гц", "Hz")) if lt else ""
            self.nf.addWidget(label(x, "muted"), r, 4); b = button(t("В пределы", "Apply to limits"), lambda s=s: self.apply(s)); b.setEnabled(bool(pr.get("fb")) and not sealed); self.nf.addWidget(b, r, 5); b.setVisible(not sealed); b = button("Linkwitz transform", lambda s=s: self.linkwitz(s), tip=t("Продлить бас закрытого саба вниз", "Extend a sealed sub lower") if sealed else t("Только для закрытого саба. Отметьте «Закрытый» у саба на странице «Замеры».", "Only for a sealed sub. Tick Sealed at the sub on the Measurements page.")); b.setEnabled(sealed); self.nf.addWidget(b, r, 6); self.nf.setColumnStretch(4, 1)
        self.draw(); self.state()          # the verdict of a new measurement is written over this line later

    # ---- measurements
    def one(self, source, sid):
        if not self.app.need_hw():
            return
        pid = self.pid(); near = source.startswith("nf_"); name = self.app.source_title(source); auto = H.auto_dsp(self.app)

        def work():
            rig = H.make_rig(self.app, near=near); rig.cur_pos = pid
            if near:
                rig.st.level_dbfs -= 10; rig.spl, rig.has_spl = M.spl_offset(rig.st, rig.cal)
                if not self.app.job.ask(t(f"Поставьте микрофон вплотную: {name}.", f"Place the microphone close: {name}.")):
                    return None
            if rig.dsp is not None:
                rig.solo(sid)
            else:
                rig.cur_solo = "?"; rig.solo(sid)
            f, Hh = rig.measure(pid, sid or "sum"); return f, Hh, rig.st, rig.last

        def done(res):
            if res is None:
                return
            m = H.store_measurement(self.app, res, pid, source, near); self.last = m; self.app.changed(t("Встроенный замер: ", "Built-in measurement: ") + m.filename); self.verdict(m, res[3])
        self.app.job.start(work, done)

    def verdict(self, m, r):
        c = B.GOOD if r.snr_db >= 30 else B.WARN if r.snr_db >= 20 else B.BAD
        self.res.setText(t(f"{m.filename}: запас над шумом {r.snr_db:.0f} дБ" + ("" if r.snr_db >= 30 else ", прибавьте громкость"), f"{m.filename}: {r.snr_db:.0f} dB above noise" + ("" if r.snr_db >= 30 else ", turn it up"))); self.res.setStyleSheet(f"color: {c};")

    def sequence(self, pids, ask=False):
        if not self.app.need_hw():
            return
        if H.outputs_clash(self.p):
            return self.app.say(H.clash_text())
        job = self.app.job

        def work():
            rig = H.make_rig(self.app); out = []; rig.cur_pos = None
            for pid in pids:
                if ask and not rig.move_to(pid):
                    break
                for sid, f, Hh, r in rig.measure_sequence(pid, True, lambda k, n, *_a: (job.log(t(f"Готово {k} из {n}", f"{k} of {n} done")), job.stop_ev.is_set() and (_ for _ in ()).throw(RuntimeError(t("остановлено", "stopped"))))):
                    out.append((pid, sid, (f, Hh, rig.st, r)))
            return out

        def done(out):
            if not out:
                return
            for pid, sid, res in out:
                self.last = H.store_measurement(self.app, res, pid, "sum" if sid == "sum" else f"sub:{sid}")
            self.app.changed(t(f"Встроенные замеры: {len(out)}", f"Built-in measurements: {len(out)}")); self.verdict(self.last, min((x[2][3] for x in out), key=lambda r: r.snr_db))
        job.start(work, done)

    def tour(self):
        mlp = self.p.mlp_id(); self.sequence([q["id"] for q in self.p.positions if q["id"] != mlp] + [mlp], True)

    def level(self):
        if not self.app.need_hw():
            return

        def done(r):
            bad = r["peak"] > -3; low = r["snr"] < 30; c = B.BAD if bad else B.WARN if low else B.GOOD
            x = f"{r['spl']:.0f} " + t("дБ SPL", "dB SPL") if r.get("spl") is not None else f"{r['level']:.0f} dBFS"
            self.res.setText(t(f"Уровень {x}, запас над шумом {r['snr']:.0f} дБ: ", f"Level {x}, {r['snr']:.0f} dB above noise: ") + (t("перегруз, убавьте громкость", "overload, turn it down") if bad else t("мало, прибавьте громкость", "too low, turn it up") if low else t("хорошо", "good")))
            self.res.setStyleSheet(f"color: {c};")
        self.app.job.start(lambda: H.make_rig(self.app).level_check(), done)

    def noise(self):
        if not self.app.need_hw():
            return
        pid = self.pid()

        def work():
            rig = H.make_rig(self.app); return rig.measure_noise(), rig.st

        def done(x):
            (f, Hh), st = x; p = self.p; p._n += 1
            m = M.to_measurement(f"m{p._n}", f"{p.pos(pid)['name']}-" + t("шум", "noise"), f, Hh, st, None, dict(has_phase=False)); m.pos, m.source = pid, "noise"; p.measurements.append(m); self.last = m
            self.app.changed(t("Замер шума", "Noise measurement")); self.res.setText(t("Замер шума сохранён, проверка в «Советах».", "Noise saved; see the check in Advice.")); self.res.setStyleSheet("")
        self.app.job.start(work, done)

    # ---- profile
    def near_files(self, sid):
        f = lambda k: next((m for m in reversed(self.p.measurements) if m.source == f"nf_{k}:{sid}" and not m.excluded), None); return f("cone"), f("port")

    def box_text(self, b):
        k = {"ported": t("похож на фазоинвертор!", "looks ported!"), "steep": t("спад слишком крутой: встроенный фильтр?", "roll-off too steep: a built-in filter?"), "sealed": t("закрытый", "sealed")}.get(b["kind"], t("форма спада непонятна", "unclear roll-off")); return t(f"{b['f0']:.0f} Гц, Q {b['q0']:.2f}, {k}", f"{b['f0']:.0f} Hz, Q {b['q0']:.2f}, {k}")

    def linkwitz(self, s):
        from .lt import LtDialog
        LtDialog(self.app, s, self.near_files(s["id"])[0]).exec()

    def analyze(self, s):
        if s.get("sealed"):
            m = self.near_files(s["id"])[0]; b = PF.cone_fit(m)
            if not b:
                return self.app.say(t("Нужен замер у диффузора от 15 Гц и ниже.", "A cone measurement down to 15 Hz is needed."))
            self.p.profiles[s["id"]] = dict(box=dict(b, kind=PF.box_kind(m))); return self.app.changed(t("Профиль саба", "Sub profile"))
        r = PF.analyze(*self.near_files(s["id"])); self.p.profiles[s["id"]] = r; self.app.changed(t("Профиль саба", "Sub profile"))
        if not r.get("fb"):
            self.app.say(t("Настройку порта найти не удалось: нужен провал у диффузора или пик у порта в 12–70 Гц. У закрытого саба порта нет, и пределы задавать не нужно.",
                           "No port tuning found: it needs a cone dip or a port peak in 12–70 Hz. A sealed sub has no port and needs no such limits."))

    def apply(self, s):
        pr, c = self.p.profiles[s["id"]], self.p.constraints[s["id"]]; c.subsonic_hz, c.subsonic_kind, c.noboost_below = pr["subsonic_hz"], "BW24", pr["noboost_below"]
        self.app.changed(t("Пределы из профиля", "Limits from the profile")); self.app.say(t(f"{s['name']}: сабсоник {c.subsonic_hz:g} Гц, без подъёмов ниже {c.noboost_below:g} Гц.", f"{s['name']}: subsonic {c.subsonic_hz:g} Hz, no boost below {c.noboost_below:g} Hz."))

    def draw(self):
        ch = self.ch; ch.reset(); p = self.p; ms = []
        if self.kind.value == "near":
            for j, s in enumerate(p.subs):
                for m, d in zip(self.near_files(s["id"]), (False, True)):
                    if m:
                        ms.append((m, s["name"] + (t(" · порт", " · port") if d else t(" · диффузор", " · cone")), B.sub_color(p, j), d, f"sub:{s['id']}"))
                fb = (p.profiles.get(s["id"]) or {}).get("fb")
                if fb:
                    ch.addItem(pg.InfiniteLine(np.log10(fb), angle=90, pen=pg.mkPen(B.sub_color(p, j), style=Qt.PenStyle.DotLine)))
        elif p.positions:
            pid = p.positions[max(0, self.pos.currentIndex())]["id"]
            for j, s in enumerate(p.subs):
                m = p.find(pid, f"sub:{s['id']}")
                if m:
                    ms.append((m, s["name"], B.sub_color(p, j), False, f"sub:{s['id']}"))
            m = p.find(pid, "sum"); n = next((x for x in reversed(p.measurements) if x.source == "noise" and x.pos == pid), None)
            ms += [(m, t("Все вместе, только для проверки", "All together, only a check"), B.MUTED, True, "sum")] if m else []; ms += [(n, t("Шум", "Noise"), B.CURVES[4], True, "noise")] if n else []
        ys = []
        for m, name, col, d, key in ms:
            f = dsp.log_grid(max(10, m.freq[0]), min(300, m.freq[-1]), 48); ys.append(ch.response(f, dsp.interp_complex(m.freq, m.H, f), name, col, 1.3 if d and self.kind.value != "near" else 2.2, d, 0.7 if d and self.kind.value != "near" else 1.0, key=key))
        if ys:
            a = np.concatenate(ys); ch.view(10, 200, max(np.percentile(a, 2) - 4, a.max() - 70), a.max() + 4)
