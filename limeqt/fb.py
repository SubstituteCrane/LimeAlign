"""Feedback EQ page: upload, measure, compare, correct. Verification is here too."""
from __future__ import annotations

import copy
from dataclasses import asdict

import numpy as np
from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt

from subopt import dsp, feedback as FB, optimizer as O
from subopt.i18n import tr
from . import base as B, hw as H
from .chart import Chart
from .live import MicStrip
from .base import t, label, button, row, check, num, combo, frame, Segments, DockPage, table, fill, LogBox


class FeedbackPage(DockPage):
    def __init__(self, app):
        super().__init__(app); self.live = {}; self.final = None; self.on = False
        c = W.QWidget(); c.setObjectName("page"); v = W.QVBoxLayout(c); v.setContentsMargins(12, 12, 12, 0); v.setSpacing(8)
        self.kind = Segments([("fb", t("Фидбэк", "Feedback")), ("ver", t("Проверка", "Verification"))], "fb"); self.kind.changed.connect(lambda _k: self.refresh()); self.res = label("", "h", True)
        v.addLayout(row(self.kind, None))
        self.box, a = frame(); self.strip = MicStrip(app); r = W.QHBoxLayout(); r.setSpacing(8); r.addWidget(self.box, 1); r.addWidget(self.strip, 1); v.addLayout(r); g = W.QGridLayout(); a.addLayout(g); g.setColumnStretch(1, 1); self.start_cb = combo([]); self.start_cb.setMinimumWidth(230); self.where = combo([t("только главное место", "main seat only"), t("все точки, микрофон переставлять", "all positions, move the microphone")])
        g.addWidget(label(t("Начать с", "Start from"), "muted"), 0, 0); g.addWidget(self.start_cb, 0, 1); g.addWidget(self.mk_go(), 0, 2); g.addWidget(label(t("Мерить", "Measure"), "muted"), 1, 0); g.addWidget(self.where, 1, 1, 1, 2)
        self.it, self.tol, self.gen = num(3, 1, 10, 0, w=80), num(1, 0.2, 5, 1, t(" дБ", " dB"), w=90, tip=t("Насколько замер должен сойтись с прогнозом. Полоса вокруг целевой кривой здесь ни при чём, она задаётся на «Оптимизации».", "How closely the measurement must match the prediction. This is not the band around the target curve; that is set on Optimization.")), num(100, 50, 3000, 0, "", 50, w=90)
        self.tr_ = check(t("Переносить разницу тракта на другие точки", "Apply path differences to other positions"), True, tip=t("Задержка, уровень и полярность от места не зависят, поэтому найденная поправка верна и для остальных точек.", "Delay, level and polarity do not depend on the seat, so the correction holds for the other positions."))
        a.addLayout(row(label(t("Кругов до", "Rounds up to"), "muted"), self.it, label(t("Совпадение до", "Match within"), "muted"), self.tol, label(t("Поколений", "Generations"), "muted"), self.gen, None)); a.addWidget(self.tr_)
        self.fold = W.QWidget(); self.fl = label("", "muted"); r = row(label(t("Папка для файлов фильтров:", "Folder for filter files:"), "muted"), self.fl, button(t("Выбрать", "Choose"), self.folder), None); r.setContentsMargins(0, 0, 0, 0); self.fold.setLayout(r); a.addWidget(self.fold)
        self.ver, a = frame(); v.addWidget(self.ver); self.vs, self.vm = combo([], fn=self.compare), combo([], fn=self.compare); self.vs.setMinimumWidth(170); self.vm.setMinimumWidth(230)
        a.addLayout(row(label(t("Сценарий", "Scenario"), "muted"), self.vs, label(t("Контрольный замер", "Verification measurement"), "muted"), self.vm, None, button(t("Сделать замер сейчас", "Measure now"), self.measure, "go")))
        a.addWidget(label(t("Замер всех сабов вместе с загруженными фильтрами. Подойдёт и файл с источником «Проверочный замер». «Все вместе» без фильтров проверяет тайминг.", "All subs together with the filters loaded. A file with the source “Verification” also works. “All together” without filters checks the timing."), "muted", True))
        v.addWidget(self.res); bx, b = frame(None, (10, 8, 10, 8)); self.title = label("", "h"); self.ch = Chart(t("дБ", "dB"), t("дБ", "dB"), key="fb", smooth=12); self.ch.on_change = lambda: self.compare() if self.kind.value == "ver" else self.draw_live(); b.addWidget(self.title); b.addWidget(self.ch); v.addWidget(bx, 1); self.setCentralWidget(c)
        self.tab = table([t("Круг", "Round"), t("Сабы, дБ", "Subs, dB"), t("Сумма, дБ", "Sum, dB"), t("Ровность: замер", "Flatness: measured"), t("прогноз", "predicted")]); self.tab.horizontalHeader().setSectionResizeMode(W.QHeaderView.ResizeMode.Stretch)
        w = W.QWidget(); l1 = W.QVBoxLayout(w); l1.setContentsMargins(10, 6, 10, 10); l1.addWidget(self.tab); d1 = self.dock(t("Круги", "Rounds"), w, Qt.DockWidgetArea.BottomDockWidgetArea)
        w = W.QWidget(); l1 = W.QVBoxLayout(w); l1.setContentsMargins(10, 6, 10, 10); self.log = LogBox(); l1.addWidget(self.log); d2 = self.dock(t("Журнал", "Log"), w, Qt.DockWidgetArea.BottomDockWidgetArea)
        self.splitDockWidget(d1, d2, Qt.Orientation.Horizontal); self.resizeDocks([d1, d2], [170, 170], Qt.Orientation.Vertical); app.job.logged.connect(self.log.add); app.job.data.connect(self.on_data); app.job.busy_changed.connect(lambda _b: self.buttons())

    def mk_go(self):
        self.go = button(t("Запустить", "Start"), self.start, "go"); return self.go

    def buttons(self):
        self.go.setEnabled(self.on or not self.app.job.busy()); self.go.setText(t("Остановить", "Stop") if self.on else t("Запустить", "Start"))

    def folder(self):
        d = W.QFileDialog.getExistingDirectory(self, t("Папка для файлов фильтров", "Folder for filter files"))
        if d:
            self.app.cfg.hw["fb_folder"] = d; self.app.cfg.save(); self.refresh()

    def refresh(self):
        fb = self.kind.value == "fb"; self.box.setVisible(fb); self.strip.setVisible(fb and bool(self.app.cfg.hw["enabled"])); self.ver.setVisible(not fb); self.fold.setVisible(not H.auto_dsp(self.app)); self.fl.setText(self.app.cfg.hw["fb_folder"] or t("не выбрана", "not set"))
        n = [x["name"] for x in self.p.scenarios]; k = n.index(self.p.selected) if self.p.selected in n else -1
        self.start_cb.clear(); self.start_cb.addItems([t("Новый расчёт", "New run")] + n); self.start_cb.setCurrentIndex(k + 1)
        st = (self.app.cfg.state.get(self.app.cfg.key()) or {}).get("scenario"); self.vs.clear(); self.vs.addItems(n); self.vs.setCurrentIndex(n.index(st) if st in n and H.auto_dsp(self.app) else max(0, k))
        self.cands = [m for m in reversed(self.p.measurements) if not m.excluded and m.source in ("verify", "sum") and m.pos]; self.vm.clear(); self.vm.addItems([f"{m.filename} · {self.app.pos_title(m.pos)}" for m in self.cands]); self.buttons()
        if not fb:
            self.compare()
        elif not self.on:
            self.res.setText("" if not self.final else self.res.text()); self.draw_live()

    def start(self):
        if self.on:
            return self.app.job.stop()
        app = self.app; p = self.p; start = None
        if not app.need_hw():
            return
        if app.pages["opt"].busy():
            return app.say(t("Сначала дождитесь конца расчёта.", "Wait for the run to finish."))
        if H.auto_dsp(app) and H.outputs_clash(p):
            return app.say(H.clash_text())
        if p.mlp_id() not in p.opt_inputs()[0]:
            return app.say(t("Нужны замеры всех сабов на главном месте.", "All subs must be measured at the main seat."))
        if not H.auto_dsp(app) and not H.own_eq(p) and not app.cfg.hw["fb_folder"]:
            return app.say(t("Для ручной загрузки выберите папку для файлов.", "Choose a folder for the files first."))
        cfg = FB.FeedbackCfg(max_iter=int(self.it.value()), tol_db=self.tol.value(), positions="all" if self.where.currentIndex() else "mlp", reopt_generations=int(self.gen.value()), transfer_electrical=self.tr_.isChecked()); auto = H.auto_dsp(app)
        if auto and not app.yes(t(f"Программа будет писать фильтры в {H.place(app)} и выключать сабы на время замеров. Микрофон на главном месте, громкость умеренная" + ("" if H.APO else ", программа miniDSP закрыта") + "?",
                                  f"The program will write filters to {H.place(app)} and mute subs during the measurements. Is the microphone at the main seat, the volume moderate" + ("" if H.APO else " and the miniDSP app closed") + "?")
                                + ("" if app.cfg.key() in app.cfg.zero else t("\n\nУровни сабов через программу не выравнивались: текущий gain будет заменён.", "\n\nThe sub levels were not matched by the program: the current gain will be replaced."))):
            return
        k = self.start_cb.currentIndex(); p.snapshot(t("Перед фидбэком", "Before feedback"))
        if k > 0:
            s = p.scenarios[k - 1]
            if s.get("pending"):
                f = O.OptSettings.__dataclass_fields__; dev = p.settings.device; com = p.settings.common; p.settings = O.OptSettings(**{a: b for a, b in s["settings"].items() if a in f}); p.settings.device = dev; p.settings.common = com; f = O.SubConstraint.__dataclass_fields__
                for sid, c in s.get("constraints", {}).items():
                    if sid in p.constraints:
                        p.constraints[sid] = O.SubConstraint(**{a: b for a, b in c.items() if a in f})
            elif len(s["params"]) == len(p.subs):
                start = copy.deepcopy(s["params"])
        self.live, self.final = {}, None; self.tab.setRowCount(0); self.res.setText(""); job = app.job

        def work():
            rig = H.make_rig(app); rig.cur_pos = p.mlp_id() if auto and cfg.positions == "mlp" else None
            if auto:
                rig.clear({q["id"]: p.trim.get(q["id"], 0.0) for q in p.subs})
            return FB.run(p, rig, cfg, start_params=start, progress=job.progress, stop=job.stop_ev.is_set, on_data=lambda *a: job.data.emit(a))
        self.on = True
        if job.start(work, self.finish, self.failed):
            if auto:                            # until the job ends, nobody knows which round is in the preset
                app.cfg.state.pop(app.cfg.key(), None); app.cfg.save()
            self.buttons()
        else:
            self.on = False

    def failed(self, _e):
        self.on = False; self.app.changed(); self.res.setText(t("Остановлено. В пресете остались фильтры последнего круга.", "Stopped. The preset holds the filters of the last round.")); self.res.setStyleSheet(f"color: {B.WARN};")

    def on_data(self, a):
        kind, it, pid, sid, f, m, q = a
        if kind != "params":
            self.live[(pid, sid)] = (f, m, q); self.cur = (it, pid)
            if self.kind.value == "fb":
                self.draw_live()

    def pair(self, f, m, q, name, col, w=1.4, key="sum"):
        y, z = self.ch.level(f, m), self.ch.level(f, q); sh = float(np.median(y - z)); self.ch.curve(f, y, name, col, w + 0.4, z=3, key=key); self.ch.curve(f, z + sh, name + t(" · прогноз", " · predicted"), col if key != "sum" else B.ACC, w, True, key=key if key != "sum" else "pred"); return y

    def target(self, f, y):
        s = self.p.settings; T = O.target_curve(f, s); T = T + (s.level_db if s.use_level else float(np.mean(y - T))); self.ch.curve(f, T, t("Цель", "Target"), B.WARN, 1.3, True, key="target")
        if s.tol_show:
            k = (f >= s.f_lo - 1e-6) & (f <= s.f_hi + 1e-6); self.ch.band(f[k], (T - s.tol_db)[k], (T + s.tol_db)[k], B.WARN)

    def draw_live(self):
        self.ch.reset(); self.title.setText(t("Замер (сплошная) против прогноза (пунктир)", "Measured (solid) vs predicted (dashed)")); ys = []
        if self.final:
            f, m, q = self.final; ys.append(self.pair(f, m, q, t("Все вместе", "All together"), B.MAIN, 2.2)); self.target(f, ys[0])
        elif self.live:
            it, pid = self.cur; self.title.setText(t(f"Круг {it} · {self.app.pos_title(pid)}: замер (сплошная) и прогноз (пунктир)", f"Round {it} · {self.app.pos_title(pid)}: measured (solid) and predicted (dashed)"))
            for i, s in enumerate(self.p.subs):
                if (pid, s["id"]) in self.live:
                    ys.append(self.pair(*self.live[(pid, s["id"])], s["name"], B.sub_color(self.p, i), key=f"sub:{s['id']}"))
            if (pid, None) in self.live:
                x = self.live[(pid, None)]; ys.append(self.pair(*x, t("Все вместе", "All together"), B.MAIN, 2.2)); self.target(x[0], ys[-1])
        if ys:
            a = np.concatenate(ys); self.ch.view(max(10, self.p.settings.f_lo * 0.9), self.p.settings.f_hi * 1.1, max(a.min() - 3, a.max() - 45), a.max() + 5)

    def finish(self, r):
        self.on = False; p = self.p; k = 1; names = {x["name"] for x in p.scenarios}; b = t("Фидбэк", "Feedback")
        while f"{b} {k}" in names:
            k += 1
        name = f"{b} {k}"; mlp = p.mlp_id(); self.final = r["final"].get(mlp)
        p.scenarios.append(dict(name=name, mode="feedback", mode_title=t("С фидбэком", "With feedback"), params=r["params"], metrics=r["metrics"], positions=r["positions"], settings=asdict(p.settings), constraints={a: asdict(c) for a, c in p.constraints.items()}, created=H.stamp(),
                                feedback=dict(converged=r["converged"], iterations=[dict(iter=x["iter"], worst=x["worst"], worst_sum=x["worst_sum"]) for x in r["iterations"]])))
        p.selected = name; rows = []
        for x in r["iterations"]:
            s = x["sums"].get(mlp) or next(iter(x["sums"].values())); rows.append((x["iter"], f"{x['worst']:.2f}" if x["worst"] < 90 else t("фаза не совпала", "phase mismatch"), f"{x['worst_sum']:.2f}", f"{s['flat_meas']:.2f}", f"{s['flat_pred']:.2f}"))
        if H.auto_dsp(self.app):
            self.app.cfg.state[self.app.cfg.key()] = dict(clean=False, scenario=name, time=H.stamp()); self.app.cfg.save()
        self.app.changed(t("Фидбэк: ", "Feedback: ") + name); fill(self.tab, rows)
        self.res.setText((t("Замер совпал с прогнозом. ", "The measurement matches the prediction. ") if r["converged"] else t("Допуск не достигнут, оставлены последние замеренные фильтры. ", "Tolerance not reached; the last measured filters are kept. ")) + t(f"Сценарий «{name}» уже в эквалайзере.", f"Scenario “{name}” is already in the equalizer.")); self.res.setStyleSheet(f"color: {B.GOOD if r['converged'] else B.WARN};")

    # ---- verification
    def measure(self):
        app = self.app; pid = self.p.mlp_id()
        if not app.need_hw() or not pid:
            return

        def work():
            rig = H.make_rig(app); rig.cur_pos = pid; rig.solo(None) if rig.dsp is not None else None; f, Hh = rig.measure(pid, "sum"); return f, Hh, rig.st, rig.last

        def done(res):
            m = H.store_measurement(app, res, pid, "verify"); m.meta["scenario"] = (app.cfg.state.get(app.cfg.key()) or {}).get("scenario"); self.kind.set("ver"); app.changed(t("Контрольный замер", "Verification measurement"))
        if app.yes(t("Микрофон на главном месте, фильтры загружены?", "Is the microphone at the main seat, with the filters loaded?")):
            app.job.start(work, done)

    def compare(self):
        self.ch.reset(); self.res.setText(""); self.title.setText(t("Прогноз против реального замера", "Prediction vs the real measurement")); i, k = self.vm.currentIndex(), self.vs.currentIndex()
        if not 0 <= i < len(self.cands):
            self.res.setText(t("Контрольного замера пока нет.", "No verification measurement yet.")); self.res.setStyleSheet(f"color: {B.MUTED};"); return
        m = self.cands[i]; parts = [self.p.find(m.pos, f"sub:{s['id']}") for s in self.p.subs]; s = self.p.scenarios[k] if 0 <= k < len(self.p.scenarios) else None; use = m.source == "verify"
        if not all(parts) or use and (not s or s.get("pending") or len(s["params"]) != len(parts)):
            self.res.setText(t("Для этой точки нужны отдельные замеры сабов и готовый сценарий.", "This position needs separate sub measurements and a computed scenario.")); self.res.setStyleSheet(f"color: {B.WARN};"); return
        st = self.p.settings; f = dsp.log_grid(max(st.f_lo, 15), min(st.f_hi, m.freq[-1]), 48); pr = O.predict(parts, s["params"] if use else None, self.p.cons_list(), f, with_hp=use); me = dsp.interp_complex(m.freq, m.H, f)
        a, b = dsp.smooth_db(f, pr), dsp.smooth_db(f, me); d = b - a; off = float(np.median(d)); rms = float(np.sqrt(np.mean((d - off) ** 2))); ok = rms < 1.5
        self.res.setText(t(f"Расхождение формы {rms:.1f} дБ, сдвиг уровня {off:+.1f} дБ. ", f"Shape differs by {rms:.1f} dB, level by {off:+.1f} dB. ") + (t("Совпадает с прогнозом.", "Matches the prediction.") if ok else t("Не совпадает: проверьте, что загружено, и что условия замера те же.", "No match: check what is loaded and that the conditions are the same."))); self.res.setStyleSheet(f"color: {B.GOOD if ok else B.BAD};")
        a, b = self.ch.level(f, pr), self.ch.level(f, me); self.ch.curve(f, a + off, t("Прогноз", "Predicted"), B.ACC, 1.8, True, key="pred"); self.ch.curve(f, b, t("Замер", "Measured"), B.MAIN, 2.6, z=4, key="sum"); y = np.concatenate([a + off, b]); self.ch.view(f[0], f[-1], y.min() - 4, y.max() + 4)
