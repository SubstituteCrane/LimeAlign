"""Verification: Feedback EQ (upload, measure, compare, correct) and a single measurement against the prediction."""
from __future__ import annotations

import copy
from dataclasses import asdict

import numpy as np
from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt

from subopt import dsp, feedback as FB, optimizer as O
from subopt.i18n import tr
from . import base as B, hw as H
from .chart import FINE, Chart
from .live import MicStrip
from .base import t, label, button, row, check, num, combo, frame, toggle, line, many, clear_layout, Elided, Segments, DockPage, table, fill, LogBox
from .icons import icon, pix
from .parts import Figure, Groups, Sentence, figure


def dense(x):
    """Curves of a round for the chart: closer points along a smooth curve. The figures come from the points of the round."""
    f, m, q = x; g = dsp.log_grid(f[0], f[-1], FINE); return g, dsp.interp_fine(f, m, g), dsp.interp_fine(f, q, g)


class Round(W.QFrame):
    """One round: how far the measurement was from the prediction and what was corrected after it."""

    def __init__(self, x, on, tol, fn):
        super().__init__(); self.setObjectName("opt"); self.setProperty("on", bool(on)); self.fn = fn; w = x["worst"]; ok = w <= tol and x["worst_sum"] <= tol; h = W.QHBoxLayout(self); h.setContentsMargins(12, 8, 12, 9); h.setSpacing(10); i = label(""); i.setPixmap(pix("check" if ok else "undo", B.GOOD if ok else B.WARN, 18, 1.6)); h.addWidget(i, 0, Qt.AlignmentFlag.AlignTop); v = W.QVBoxLayout(); v.setSpacing(1); h.addLayout(v, 1); d = t("дБ", "dB"); m = max(w, x["worst_sum"])
        a = label(t(f"Круг {x['iter']}: ", f"Round {x['iter']}: ") + (t("совпало", "matches") if ok else t("фаза не совпала", "phase mismatch") if w >= 90 else t(f"разошлось на {m:.1f} {d}", f"{m:.1f} {d} off"))); a.setStyleSheet("font-weight: 600;"); a.setMinimumWidth(10); v.addWidget(a); self.b = label(x.get("fix") or (t(f"Разница {m:.1f} {d}", f"Difference {m:.1f} {d}") if w < 90 else ""), "small", True); self.b.setMinimumWidth(10); v.addWidget(self.b); self.setMinimumWidth(150); self.setMaximumWidth(520); self.setCursor(Qt.CursorShape.PointingHandCursor) if fn else None

    def mousePressEvent(self, e):
        if self.fn and e.button() == Qt.MouseButton.LeftButton:
            self.fn()


class FeedbackPage(DockPage):
    def __init__(self, app):
        super().__init__(app); self.live = {}; self.final = None; self.on = False; self.hist = {}; self.rounds = []; self.pick_ = None; self.cur = (0, None); self.words_ = ("", None)
        c = W.QWidget(); c.setObjectName("page"); v = W.QVBoxLayout(c); v.setContentsMargins(24, 16, 24, 8); v.setSpacing(10)
        self.kind = Segments([("fb", t("Фидбэк EQ", "Feedback EQ")), ("ver", t("Контрольный замер", "Verification measurement"))], "fb"); self.kind.changed.connect(lambda _k: self.refresh()); self.b_set = button("", lambda: self.show_dock(self.d_set), "chip", t("Все настройки проверки сразу, панелью слева", "All settings of the verification at once, in a panel on the left")); self.b_set.setIcon(icon("wrench", B.MUTED)); self.b_set.setAccessibleName(t("Все настройки", "All settings")); v.addLayout(self.head(t("Проверка", "Verification"), self.kind, self.b_set)); self.res = self.sub_; self.res.setVisible(True)
        self.words = Sentence(); v.addWidget(self.words); self.form(); self.words.picked.connect(lambda k, b: self.g.open(k, b))
        self.ver, a = frame(None, (0, 0, 0, 0), True); v.addWidget(self.ver); self.vs, self.vm = combo([], fn=self.compare), combo([], fn=self.compare); self.vs.setMinimumWidth(150); self.vm.setMinimumWidth(190); [x.setSizeAdjustPolicy(W.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon) for x in (self.vs, self.vm)]
        a.addLayout(row(label(t("Сценарий", "Scenario"), "muted"), self.vs, label(t("Контрольный замер", "Verification measurement"), "muted"), self.vm, None))
        a.addWidget(label(t("Замер всех сабов вместе с загруженными фильтрами. Подойдёт и файл с источником «Проверочный замер». «Все вместе» без фильтров проверяет тайминг.", "All subs together with the filters loaded. A file with the source “Verification” also works. “All together” without filters checks the timing."), "muted", True))
        self.cw = W.QScrollArea(); self.cw.setWidgetResizable(True); self.cw.setFrameShape(W.QFrame.Shape.NoFrame); self.cw.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff); self.cw.setStyleSheet(f"QScrollArea {{ background: {B.BG}; }}"); w = W.QWidget(); w.setObjectName("page"); self.cards = W.QHBoxLayout(w); self.cards.setContentsMargins(0, 0, 0, 0); self.cards.setSpacing(8); self.cw.setWidget(w); self.cw.setFixedHeight(72); v.addWidget(self.cw)
        h = W.QHBoxLayout(); h.setSpacing(24); v.addLayout(h, 1); bx, b = frame(None, (0, 0, 0, 0), True); b.setSpacing(4); self.title = Elided("", "h"); self.each = toggle(t("Каждый саб", "Each sub"), fn=lambda _=0: self.draw_live(), tip=t("Замер и прогноз каждого саба в этом круге", "Measured and predicted for every sub of this round")); r = row(self.title, self.each); r.setStretch(0, 1); self.ch = Chart(t("дБ", "dB"), t("дБ", "dB"), key="fb", smooth=12); self.ch.on_change = lambda: self.compare() if self.kind.value == "ver" else self.draw_live(); b.addLayout(r); b.addWidget(self.ch, 1); h.addWidget(bx, 1)
        # --- on the right: the figures, what is in the equalizer, the microphone
        w = W.QWidget(); w.setObjectName("page"); sr = W.QScrollArea(); sr.setWidgetResizable(True); sr.setFrameShape(W.QFrame.Shape.NoFrame); sr.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff); sr.setStyleSheet(f"QScrollArea {{ background: {B.BG}; }}"); sr.setWidget(w); sr.setFixedWidth(272); q = W.QVBoxLayout(w); q.setContentsMargins(0, 4, 8, 0); q.setSpacing(8); self.f1, self.f2 = Figure(t("Ровность по замеру", "Flatness, measured")), Figure(t("По прогнозу", "Predicted")); q.addLayout(row(self.f1, self.f2)); q.addSpacing(4); self.info = W.QGridLayout(); self.info.setVerticalSpacing(7); self.info.setColumnStretch(0, 1); q.addLayout(self.info); self.b_back = button(t("Вернуть как было", "Roll back"), lambda: app.pages["opt"].rollback(), tip=t("Убрать фильтры, задержки и инверсию. Выровненные уровни сабов останутся.", "Remove filters, delays and inversion. The matched sub levels stay.")); self.b_back.setIcon(icon("undo", B.FG, off=B.OFF)); q.addLayout(row(self.b_back, None)); q.addStretch(1); self.strip = MicStrip(app); self.strip.setMaximumHeight(130); q.addWidget(self.strip); h.addWidget(sr); self.setCentralWidget(c)
        self.tab = table([t("Круг", "Round"), t("Сабы, дБ", "Subs, dB"), t("Сумма, дБ", "Sum, dB"), t("Ровность: замер", "Flatness: measured"), t("прогноз", "predicted")]); self.tab.horizontalHeader().setSectionResizeMode(W.QHeaderView.ResizeMode.Stretch)
        self.d_set = self.dock(t("Все настройки", "All settings"), self.g, Qt.DockWidgetArea.LeftDockWidgetArea, scroll=True, shown=False)
        w = W.QWidget(); l1 = W.QVBoxLayout(w); l1.setContentsMargins(10, 6, 10, 10); l1.addWidget(self.tab); d1 = self.dock(t("Круги", "Rounds"), w, Qt.DockWidgetArea.BottomDockWidgetArea, shown=False)
        w = W.QWidget(); l1 = W.QVBoxLayout(w); l1.setContentsMargins(10, 6, 10, 10); self.log = LogBox(); l1.addWidget(self.log); d2 = self.d_log = self.dock(t("Журнал", "Log"), w, Qt.DockWidgetArea.BottomDockWidgetArea, shown=False)
        self.splitDockWidget(d1, d2, Qt.Orientation.Horizontal); self.resizeDocks([d1, d2], [170, 170], Qt.Orientation.Vertical); app.job.logged.connect(self.log.add); app.job.data.connect(self.on_data); app.job.busy_changed.connect(lambda _b: self.buttons())
        self.b_log = button(t("Журнал", "Log"), lambda: self.show_dock(self.d_log)); self.b_tab = button(t("Круги", "Rounds"), lambda: self.show_dock(d1), tip=t("Все круги таблицей", "All rounds as a table")); self.b_meas = button(t("Сделать замер сейчас", "Measure now"), self.measure); self.go = button(t("Запустить", "Start"), self.start); self.b_next = button(t("Дальше: колонки", "Next: speakers"), lambda: app.show_page("spk")); self.foot(self.b_log, self.b_tab, self.b_meas, self.go, self.b_next)

    def form(self):
        """Fields of the settings: all in the panel, one group at a time under the words."""
        self.g = Groups(self); self.start_cb = combo([], fn=self.say_words); self.start_cb.setMinimumWidth(200); self.where = combo([t("только главное место", "main seat only"), t("все точки, микрофон переставлять", "all positions, move the microphone")], fn=self.say_words)
        self.it, self.tol, self.gen = num(3, 1, 10, 0, w=80), num(1, 0.2, 5, 1, t(" дБ", " dB"), w=90, tip=t("Насколько замер должен сойтись с прогнозом. Полоса вокруг целевой кривой здесь ни при чём, она задаётся на шаге «Расчёт».", "How closely the measurement must match the prediction. This is not the band around the target curve; that is set on Run.")), num(100, 50, 3000, 0, "", 50, w=90)
        self.tr_ = check(t("Переносить разницу тракта на другие точки", "Apply path differences to other positions"), True, tip=t("Задержка, уровень и полярность от места не зависят, поэтому найденная поправка верна и для остальных точек.", "Delay, level and polarity do not depend on the seat, so the correction holds for the other positions."), fn=lambda _=0: self.say_words()); [x.valueChanged.connect(lambda _v: self.say_words()) for x in (self.it, self.tol, self.gen)]
        self.fold = W.QWidget(); self.fl = label("", "muted", True); q = W.QVBoxLayout(self.fold); q.setContentsMargins(0, 0, 0, 0); q.addWidget(self.fl); q.addLayout(row(button(t("Выбрать", "Choose"), self.folder), None)); self.g.add("start", t("Начать с", "Start from"), self.start_cb); self.g.add("where", t("Мерить", "Measure"), self.where)

        def pair(n, x):
            w = W.QWidget(); r = row(label(n, "muted"), None, x); w.setLayout(r); return w
        self.g.add("it", t("Круги", "Rounds"), pair(t("Кругов до", "Rounds up to"), self.it)); self.g.add("tol", t("Совпадение", "Match"), pair(t("Совпадение до", "Match within"), self.tol)); w = W.QWidget(); q = W.QVBoxLayout(w); q.setContentsMargins(0, 0, 0, 0); q.addWidget(pair(t("Поколений", "Generations"), self.gen)); q.addWidget(self.tr_); self.g.add("fix", t("Поправка", "Correction"), w); self.g.add("fold", t("Папка для файлов фильтров", "Folder for filter files"), self.fold); self.g.end()

    def say_words(self):
        """The settings as a sentence."""
        en = B.LANG == "en"; n, g = int(self.it.value()), int(self.gen.value()); a = [t("Начать с", "Start from"), ("start", self.start_cb.currentText() or "—"), t(", мерить", ", measure"), ("where", t("все точки", "all positions") if self.where.currentIndex() else self.where.currentText()), t(", поправлять, пока разница больше", ", correct while the difference is above"), ("tol", f"{self.tol.value():g} " + t("дБ", "dB")), t(", до", ", up to"), ("it", many(n, "round", "rounds") if en else many(n, "круга", "кругов", "кругов")), t("по", "of"), ("fix", many(g, "generation", "generations") if en else many(g, "поколению", "поколения", "поколений"))]
        self.words.put(*a, *([t(". Файлы в папку", ". Files go to"), ("fold", self.app.cfg.hw["fb_folder"].replace("\\", "/").rstrip("/").split("/")[-1] or t("не выбрана", "not set")), "."] if not H.auto_dsp(self.app) else ["."]))

    def buttons(self):
        fb = self.kind.value == "fb"; busy = self.app.job.busy(); st = self.app.cfg.state.get(self.app.cfg.key()) or {}; on = bool(self.app.cfg.hw["enabled"]); s = next((x for x in self.p.scenarios if x["name"] == self.p.selected), None); good = bool(s and (s.get("feedback") or {}).get("converged"))
        self.go.setEnabled(self.on or not busy); self.go.setText(t("Остановить", "Stop") if self.on else t("Запустить", "Start") if not self.rounds else t("Запустить ещё раз", "Start again")); self.go.setVisible(fb); self.b_tab.setVisible(fb and bool(self.rounds)); self.b_meas.setVisible(not fb); self.b_meas.setEnabled(not busy); self.b_next.setVisible(not self.on); self.b_next.setEnabled(not busy); self.b_back.setVisible(H.auto_dsp(self.app)); self.b_back.setEnabled(not busy); self.prime(None if self.on else self.b_next if good or not fb and self.ok_ else (self.go if on and self.p.mlp_id() in self.p.opt_inputs()[0] else None) if fb else self.b_meas if on else None)
        self.foot_hint.setText("" if self.on else t("Верните в ресивере частоту раздела, потом сведите сабы с колонками.", "Restore the crossover frequency on the receiver, then blend the subs with the speakers.") if good else t("Микрофон на главном месте, громкость та же, что при замерах.", "The microphone at the main seat, the volume the same as during the measurements.") if on else t("Нужен доступ к микрофону: включите его в «Настройках».", "Microphone access is needed: turn it on in Settings.")); self.state_()

    ok_ = False                                 # the last comparison of the verification matched

    def state_(self):
        """What is in the equalizer now."""
        clear_layout(self.info); app = self.app; st = app.cfg.state.get(app.cfg.key()) or {}; auto = H.auto_dsp(app); rows = [(t("Сейчас в ", "Now in ") + H.dsp_name(), (st.get("scenario") or (t("без фильтров", "no filters") if st else t("неизвестно", "unknown"))) + (" *" if st.get("edited") else ""))] if auto else [(t("Эквалайзер", "Equalizer"), app.pages["opt"].dsp_words()[1])]
        if auto and not H.APO:
            rows.append((t("Пресет", "Preset"), str(app.cfg.hw["preset"])))
        if auto and st.get("time"):
            rows.append((t("Записано", "Written"), st["time"]))
        if self.rounds and self.kind.value == "fb":
            rows.append((t("Кругов", "Rounds"), t(f"{len(self.rounds)} из {int(self.it.value())}", f"{len(self.rounds)} of {int(self.it.value())}")))
        for i, (a, b) in enumerate(rows):
            x = label(b if len(b) < 24 else b[:22] + "…"); x.setToolTip(b); x.setStyleSheet("font-weight: 600;"); x.setAlignment(Qt.AlignmentFlag.AlignRight); self.info.addWidget(label(a, "muted"), 2 * i, 0); self.info.addWidget(x, 2 * i, 1); self.info.addWidget(line(), 2 * i + 1, 0, 1, 2)

    # ---- rounds
    def from_scenario(self):
        """Rounds of the chosen scenario, when the program was closed since then: the figures without the curves."""
        s = next((x for x in self.p.scenarios if x["name"] == self.p.selected), None); return list((s or {}).get("feedback", {}).get("iterations", []))

    def show_rounds(self):
        clear_layout(self.cards); n = len(self.rounds); cur = self.pick_ if self.pick_ is not None else self.rounds[-1]["iter"] if n else None
        for i, x in enumerate(self.rounds):
            if i:
                a = label(""); a.setPixmap(pix("arrow", B.FAINT, 16)); self.cards.addWidget(a)
            self.cards.addWidget(Round(x, x["iter"] == cur, self.tol.value(), (lambda k=x["iter"]: self.pick_round(k)) if x["iter"] in self.hist else None), 1)
        self.cards.addStretch(1 if n < 3 else 0); self.cw.setVisible(bool(n) and self.kind.value == "fb")

    def pick_round(self, k):
        """Curves of one round. The last one shows the result."""
        self.pick_ = None if self.rounds and k == self.rounds[-1]["iter"] else k; self.show_rounds(); self.draw_live()

    def folder(self):
        B.close_popups(); d = W.QFileDialog.getExistingDirectory(self, t("Папка для файлов фильтров", "Folder for filter files"))
        if d:
            self.app.cfg.hw["fb_folder"] = d; self.app.cfg.save(); self.refresh()

    def refresh(self):
        fb = self.kind.value == "fb"; self.words.setVisible(fb); self.b_set.setVisible(fb); self.each.setVisible(fb); self.strip.setVisible(fb and bool(self.app.cfg.hw["enabled"])); self.ver.setVisible(not fb); self.g.g["fold"][1].parentWidget().setVisible(not H.auto_dsp(self.app)); self.fl.setText(self.app.cfg.hw["fb_folder"] or t("не выбрана", "not set"))
        n = [x["name"] for x in self.p.scenarios]; k = n.index(self.p.selected) if self.p.selected in n else -1
        self.start_cb.clear(); self.start_cb.addItems([t("Новый расчёт", "New run")] + n); self.start_cb.setCurrentIndex(k + 1); self.say_words()
        st = (self.app.cfg.state.get(self.app.cfg.key()) or {}).get("scenario"); self.vs.clear(); self.vs.addItems(n); self.vs.setCurrentIndex(n.index(st) if st in n and H.auto_dsp(self.app) else max(0, k))
        self.cands = [m for m in reversed(self.p.measurements) if not m.excluded and m.source in ("verify", "sum") and m.pos]; self.vm.clear(); self.vm.addItems([f"{m.filename} · {self.app.pos_title(m.pos)}" for m in self.cands])
        if not self.on and not self.hist:
            self.rounds = self.from_scenario()
        self.show_rounds()
        if not fb:
            self.compare()
        elif not self.on:
            self.result(*self.words_) if self.final else self.result("")
            self.draw_live()
        self.buttons()

    def result(self, text, color=None):
        """The outcome in words, under the name of the page."""
        self.res.setText(text or (t("Программа загрузит фильтры, замерит сабы и сравнит с прогнозом. Если разошлось, поправит и повторит.", "The program uploads the filters, measures the subs and compares with the prediction. If they differ, it corrects and repeats.") if self.kind.value == "fb" else "")); self.res.setStyleSheet(f"color: {color};" if color and text else ""); self.res.setVisible(bool(self.res.text()))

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
                f = O.OptSettings.__dataclass_fields__; dev = p.settings.device; p.settings = O.OptSettings(**{a: b for a, b in s["settings"].items() if a in f}); p.settings.device = dev; H.places(app, p.settings); f = O.SubConstraint.__dataclass_fields__
                for sid, c in s.get("constraints", {}).items():
                    if sid in p.constraints:
                        p.constraints[sid] = O.SubConstraint(**{a: b for a, b in c.items() if a in f})
            elif len(s["params"]) == len(p.subs):
                start = copy.deepcopy(s["params"])
        self.live, self.final = {}, None; self.hist, self.rounds, self.pick_ = {}, [], None; self.tab.setRowCount(0); self.result(t("Идёт проверка.", "Verification is running.")); self.show_rounds(); job = app.job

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
        self.on = False; self.app.changed(); self.result(t("Остановлено. В пресете остались фильтры последнего круга.", "Stopped. The preset holds the filters of the last round."), B.WARN)

    def on_data(self, a):
        kind, it, pid, sid, f, m, q = a
        if kind != "params":
            self.live[(pid, sid)] = (f, m, q); self.hist.setdefault(it, {})[(pid, sid)] = (f, m, q); self.cur = (it, pid)
            if self.kind.value == "fb":
                self.draw_live()

    def pair(self, f, m, q, name, col, w=1.4, key="sum"):
        y, z = self.ch.level(f, m), self.ch.level(f, q); sh = float(np.median(y - z)); self.ch.curve(f, y, name, col, w + 0.4, z=3, key=key); self.ch.curve(f, z + sh, name + t(" · прогноз", " · predicted"), col if key != "sum" else B.ACC, w, True, key=key if key != "sum" else "pred"); return y

    def target(self, f, y):
        s = self.p.settings; T = O.target_curve(f, s); T = T + (s.level_db if s.use_level else float(np.mean(y - T))); self.ch.curve(f, T, t("Цель", "Target"), B.WARN, 1.3, True, key="target")
        if s.tol_show:
            k = (f >= s.f_lo - 1e-6) & (f <= s.f_hi + 1e-6); self.ch.band(f[k], (T - s.tol_db)[k], (T + s.tol_db)[k], B.WARN)

    def draw_live(self):
        self.ch.reset(); self.title.setText(t("Замер (сплошная) против прогноза (пунктир)", "Measured (solid) vs predicted (dashed)")); ys = []; live, (it, pid) = self.live, self.cur; subs = self.on or self.each.isChecked(); self.figures()
        if self.pick_ in self.hist and not self.on:
            it, live = self.pick_, self.hist[self.pick_]
        if self.final and self.pick_ is None and not subs:
            f, m, q = dense(self.final); ys.append(self.pair(f, m, q, t("Все вместе", "All together"), B.MAIN, 2.2)); self.target(f, ys[0])
        elif live:
            self.title.setText(t(f"Круг {it} · {self.app.pos_title(pid)}: замер (сплошная) и прогноз (пунктир)", f"Round {it} · {self.app.pos_title(pid)}: measured (solid) and predicted (dashed)"))
            for i, s in enumerate(self.p.subs):
                if subs and (pid, s["id"]) in live:
                    ys.append(self.pair(*dense(live[(pid, s["id"])]), s["name"], B.sub_color(self.p, i), key=f"sub:{s['id']}"))
            if (pid, None) in live:
                x = dense(live[(pid, None)]); ys.append(self.pair(*x, t("Все вместе", "All together"), B.MAIN, 2.2)); self.target(x[0], ys[-1])
        if ys:
            a = np.concatenate(ys); self.ch.view(max(10, self.p.settings.f_lo * 0.9), self.p.settings.f_hi * 1.1, max(a.min() - 3, a.max() - 45), a.max() + 5)

    def figures(self):
        """Flatness of the round on the chart, measured and predicted."""
        x = next((q for q in self.rounds if q["iter"] == self.pick_), self.rounds[-1] if self.rounds else {}); d = t("дБ", "dB"); [f.setVisible("meas" in x) for f in (self.f1, self.f2)]
        if "meas" in x:
            self.f1.v.setText(figure(f"{x['meas']:.1f}", d)); self.f2.v.setText(figure(f"{x['pred']:.1f}", d))

    def fix_text(self, x):
        """What the program corrected after this round."""
        out = []; q = [d["level_db"] for d in (x.get("corrections") or {}).values()]; base = max(q) if q and min(map(abs, q)) > 15 else 0.0       # files and the program's own measurements have different zero of the level
        for sid, d in (x.get("corrections") or {}).items():
            q = self.p.sub(sid); w = []; ms, db = d["delay_ms"], d["level_db"] - base
            if d["invert"]:
                w.append(t("обратная полярность", "inverted polarity"))
            if abs(ms) >= 0.1:
                w.append(t(f"{'опоздал' if ms > 0 else 'пришёл раньше'} на {abs(ms):.1f} мс", f"{abs(ms):.1f} ms {'late' if ms > 0 else 'early'}"))
            if abs(db) >= 0.2:
                w.append(t(f"играл {'громче' if db > 0 else 'тише'} на {abs(db):.1f} дБ", f"{abs(db):.1f} dB {'louder' if db > 0 else 'quieter'}"))
            if q and w:
                out.append(f"{q['name']}: " + ", ".join(w))
        return "; ".join(out)

    def finish(self, r):
        self.on = False; p = self.p; k = 1; names = {x["name"] for x in p.scenarios}; b = t("Фидбэк", "Feedback")
        while f"{b} {k}" in names:
            k += 1
        name = f"{b} {k}"; mlp = p.mlp_id(); self.final = r["final"].get(mlp)
        p.scenarios.append(dict(name=name, mode="feedback", mode_title=t("С фидбэком", "With feedback"), params=r["params"], metrics=r["metrics"], positions=r["positions"], settings=asdict(p.settings), constraints={a: asdict(c) for a, c in p.constraints.items()}, created=H.stamp(),
                                feedback=dict(converged=r["converged"], iterations=[])))
        p.selected = name; rows = []; self.rounds = p.scenarios[-1]["feedback"]["iterations"]; self.pick_ = None
        for x in r["iterations"]:
            s = x["sums"].get(mlp) or next(iter(x["sums"].values())); self.rounds.append(dict(iter=x["iter"], worst=float(x["worst"]), worst_sum=float(x["worst_sum"]), meas=float(s["flat_meas"]), pred=float(s["flat_pred"]), fix=self.fix_text(x))); rows.append((x["iter"], f"{x['worst']:.2f}" if x["worst"] < 90 else t("фаза не совпала", "phase mismatch"), f"{x['worst_sum']:.2f}", f"{s['flat_meas']:.2f}", f"{s['flat_pred']:.2f}"))
        if H.auto_dsp(self.app):
            self.app.cfg.state[self.app.cfg.key()] = dict(clean=False, scenario=name, time=H.stamp()); self.app.cfg.save()
        self.words_ = ((t("Замер совпал с прогнозом. ", "The measurement matches the prediction. ") if r["converged"] else t("Допуск не достигнут, оставлены последние замеренные фильтры. ", "Tolerance not reached; the last measured filters are kept. ")) + t(f"Сценарий «{name}» уже в эквалайзере.", f"Scenario “{name}” is already in the equalizer."), B.GOOD if r["converged"] else B.WARN); self.app.changed(t("Фидбэк: ", "Feedback: ") + name); fill(self.tab, rows); self.result(*self.words_)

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
        self.ok_ = False; self.ch.reset(); self.result(""); [f.hide() for f in (self.f1, self.f2)]; self.title.setText(t("Прогноз против реального замера", "Prediction vs the real measurement")); i, k = self.vm.currentIndex(), self.vs.currentIndex()
        if not 0 <= i < len(self.cands):
            self.result(t("Контрольного замера пока нет.", "No verification measurement yet."), B.MUTED); return self.buttons()
        m = self.cands[i]; parts = [self.p.find(m.pos, f"sub:{s['id']}") for s in self.p.subs]; s = self.p.scenarios[k] if 0 <= k < len(self.p.scenarios) else None; use = m.source == "verify"
        if not all(parts) or use and (not s or s.get("pending") or len(s["params"]) != len(parts)):
            self.result(t("Для этой точки нужны отдельные замеры сабов и готовый сценарий.", "This position needs separate sub measurements and a computed scenario."), B.WARN); return self.buttons()
        st = self.p.settings; f = dsp.log_grid(max(st.f_lo, 15), min(st.f_hi, m.freq[-1]), 48); pr = O.predict(parts, s["params"] if use else None, self.p.cons_list(), f, with_hp=use); me = dsp.interp_complex(m.freq, m.H, f)
        a, b = dsp.smooth_db(f, pr), dsp.smooth_db(f, me); d = b - a; off = float(np.median(d)); rms = float(np.sqrt(np.mean((d - off) ** 2))); ok = self.ok_ = rms < 1.5
        self.result(t(f"Расхождение формы {rms:.1f} дБ, сдвиг уровня {off:+.1f} дБ. ", f"Shape differs by {rms:.1f} dB, level by {off:+.1f} dB. ") + (t("Совпадает с прогнозом.", "Matches the prediction.") if ok else t("Не совпадает: проверьте, что загружено, и что условия замера те же.", "No match: check what is loaded and that the conditions are the same.")), B.GOOD if ok else B.BAD); self.buttons()
        f = dsp.log_grid(f[0], f[-1], FINE); a, b = self.ch.level(f, O.predict(parts, s["params"] if use else None, self.p.cons_list(), f, with_hp=use, interp=dsp.interp_fine)), self.ch.level(f, dsp.interp_fine(m.freq, m.H, f)); self.ch.curve(f, a + off, t("Прогноз", "Predicted"), B.ACC, 1.8, True, key="pred"); self.ch.curve(f, b, t("Замер", "Measured"), B.MAIN, 2.6, z=4, key="sum"); y = np.concatenate([a + off, b]); self.ch.view(f[0], f[-1], y.min() - 4, y.max() + 4)
