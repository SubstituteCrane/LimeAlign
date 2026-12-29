"""Страница «Оптимизация»: расчёт, сценарии, загрузка в miniDSP и возврат."""
from __future__ import annotations

import math
import os
import threading
import time
from dataclasses import asdict

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets as W
from PySide6.QtCore import Qt

from subopt import device, dsp, optimizer as O
from subopt.i18n import tr
from . import base as B, hw as H
from .base import t, label, button, row, check, num, combo, frame, Segments, Chart, DockPage, table, fill
from .physics import ask

TARGETS = ("flat", "house", "file", "points")
CONS = [("max_boost", ("Подъём не больше, дБ", "Max boost, dB")), ("noboost_below", ("Без подъёмов ниже, Гц", "No boost below, Hz")), ("max_cut", ("Срез не больше, дБ", "Max cut, dB")),
        ("n_peq", ("PEQ, шт.", "PEQ count")), ("n_ap", ("All-pass, шт.", "All-pass count")), ("gain_min", ("Gain от, дБ", "Gain from, dB")), ("gain_max", ("Gain до, дБ", "Gain to, dB")),
        ("delay_max", ("Задержка до, мс", "Max delay, ms")), ("subsonic_hz", ("Сабсоник, Гц (0 — нет)", "Subsonic, Hz (0 = none)")),
        ("peq_f_min", ("PEQ от, Гц (0 — авто)", "PEQ from, Hz (0 = auto)")), ("peq_f_max", ("PEQ до, Гц (0 — авто)", "PEQ to, Hz (0 = auto)")),
        ("peq_q_min", ("PEQ: Q от", "PEQ: Q from")), ("peq_q_max", ("PEQ: Q до", "PEQ: Q to")), ("ap_f_min", ("All-pass от, Гц (0 — авто)", "All-pass from, Hz (0 = auto)")),
        ("ap_f_max", ("All-pass до, Гц (0 — авто)", "All-pass to, Hz (0 = auto)")), ("ap_q_min", ("All-pass: Q от", "All-pass: Q from")), ("ap_q_max", ("All-pass: Q до", "All-pass: Q to"))]


def modes():
    return [("complex", t("Комплексный", "Balanced")), ("mlp", t("Только главное место", "Main seat only")), ("stsv", t("Одинаково на всех местах", "Same at every seat")),
            ("phase", t("Только фаза и задержки", "Phase and delays only")), ("spl", t("Максимум громкости", "Maximum output")), ("custom", t("Свои веса", "Own weights"))]


class OptPage(DockPage):
    done = QtCore.Signal(object); prog = QtCore.Signal(int, int, float); snap = QtCore.Signal(object); fail = QtCore.Signal(str)

    def __init__(self, app):
        super().__init__(app); self.th = None; self.leaving = False; self.stop_ev = threading.Event(); self.preview = None; self.base = None; self.hold = None; self.hnd = []; self.undo = []; self.dragging = False; self.lock = True        # до первого заполнения форма пуста и в проект не пишет
        c = W.QWidget(); c.setObjectName("page"); v = W.QVBoxLayout(c); v.setContentsMargins(0, 12, 12, 0); v.setSpacing(8)
        k = W.QHBoxLayout(); k.setSpacing(8); self.kpi = {}
        for key, name in (("flat", t("Ровность на MLP", "Flatness at MLP")), ("stsv", t("Разброс между местами", "Seat-to-seat spread")), ("loss", t("Самое сильное гашение", "Strongest cancellation")), ("band", t("В допуске на MLP", "Within tolerance at MLP"))):
            f, fl = frame(None, (12, 8, 8, 8)); fl.setSpacing(0); self.kpi[key] = label("—", "big"); self.kpi[key].setStyleSheet("font-size: 17pt;"); self.kpi[key].setMinimumWidth(10); f.setMinimumWidth(10); fl.addWidget(label(name, "muted")); fl.addWidget(self.kpi[key]); k.addWidget(f)
        v.addLayout(k); box, b = frame(None, (10, 8, 10, 8))
        self.where = Segments([("mlp", "MLP"), ("all", t("Все места", "All positions"))], "mlp"); self.where.changed.connect(lambda _k: self.draw())
        self.vsubs = check(t("Сабы отдельно", "Each sub"), fn=lambda _=0: self.draw()); self.vph = check(t("Фаза", "Phase"), fn=lambda _=0: self.draw()); self.title = label("", "h")
        b.addLayout(row(self.title, None, self.vsubs, self.vph, self.where, ask(app, "aim"))); sp = W.QSplitter(Qt.Orientation.Vertical); sp.setHandleWidth(4); b.addWidget(sp, 1)
        self.ch = Chart(t("дБ", "dB"), t("дБ", "dB")); self.ph = Chart("°", "°", 0); self.ph.setXLink(self.ch); self.ch.links, self.ph.links = [self.ph], [self.ch]
        self.ph.getPlotItem().getAxis("left").setTicks([[(-180, "−180"), (0, "0"), (180, "180")]]); self.ph.setMouseEnabled(y=False)
        self.pbx = W.QWidget(); pv = W.QVBoxLayout(self.pbx); pv.setContentsMargins(0, 0, 0, 0); pv.setSpacing(4); k0 = app.cfg.flags.get("phase_view", "sum")
        self.phk = Segments([("sum", t("Общая", "Sum")), ("sub", t("Каждый саб", "Each sub")), ("diff", t("Разница", "Difference"))], k0 if k0 in ("sum", "sub", "diff") else "sum"); self.phk.changed.connect(self.phase_kind); self.pref = B.Combo(); self.pref.setMinimumWidth(110); self.pref.setToolTip("<p>" + t("С каким сабом сравнивать остальные", "Which sub to compare the others with") + "</p>"); self.pref.activated.connect(lambda _i: self.draw()); self.phint = label("", "muted"); self.phint.setSizePolicy(W.QSizePolicy.Policy.Ignored, W.QSizePolicy.Policy.Preferred)
        r = row(self.phk, self.pref, self.phint, ask(app, "sum")); r.setStretch(2, 1); pv.addLayout(r); pv.addWidget(self.ph, 1); sp.addWidget(self.ch); sp.addWidget(self.pbx); sp.setSizes([460, 190]); sp.setStretchFactor(0, 5)
        self.ch.setToolTip(""); self.ch.scene().sigMouseClicked.connect(self.clicked)
        c2 = QtGui.QColor(B.ACC); a1, a2 = QtGui.QColor(c2), QtGui.QColor(c2); a1.setAlpha(14); a2.setAlpha(30)
        self.region = pg.LinearRegionItem(brush=pg.mkBrush(a1), hoverBrush=pg.mkBrush(a2), pen=pg.mkPen(B.ACC, width=1.5), hoverPen=pg.mkPen(B.ACC, width=3)); self.region.setZValue(-5); self.region.sigRegionChanged.connect(self.range_moved); self.region.sigRegionChangeFinished.connect(self.range_done); self.grips = []
        for i, ln in enumerate(self.region.lines):
            g = B.Grip(self.ch, ln, lambda x, i=i: self.move_edge(i, x), self.range_done, lambda pos: self.near_pt(pos) is not None); g.keep = True; self.grips.append(g)
        # --- запись в miniDSP
        self.dsp_box = W.QWidget(); self.dsp_lbl = label("", "muted", True); self.b_up = button(t("Загрузить в miniDSP", "Upload to miniDSP"), self.upload, "go")
        self.b_back = button(t("Вернуть", "Roll back"), self.rollback, tip=t("Убрать фильтры, задержки и инверсию. Выровненные уровни сабов останутся.", "Remove filters, delays and inversion. The matched sub levels stay."))
        r = row(self.dsp_lbl, self.b_back, self.b_up); r.setContentsMargins(0, 0, 0, 0); r.setStretch(0, 1); self.dsp_box.setLayout(r); b.addWidget(self.dsp_box)
        v.addWidget(box, 1); self.setCentralWidget(c)
        self.dock(t("Настройки", "Settings"), self.form(), Qt.DockWidgetArea.LeftDockWidgetArea, scroll=True); self.bottom()
        QtGui.QShortcut(QtGui.QKeySequence(QtGui.QKeySequence.StandardKey.Undo), self, self.undo_pt, context=Qt.ShortcutContext.WidgetWithChildrenShortcut); self.done.connect(self.finished); self.prog.connect(self.progress); self.snap.connect(self.live); self.fail.connect(self.failed)

    # ---- форма
    def form(self):
        s = W.QWidget(); g = W.QVBoxLayout(s); g.setContentsMargins(12, 10, 12, 12); g.setSpacing(8); hz, db = t(" Гц", " Hz"), t(" дБ", " dB"); self.f = {}
        self.name = W.QLineEdit(); self.name.setPlaceholderText(t("Имя сценария (необязательно)", "Scenario name (optional)")); g.addWidget(self.name)
        self.go = button(t("Рассчитать", "Run"), self.start, "go"); g.addWidget(self.go)
        self.bar = W.QProgressBar(); self.bar.setTextVisible(False); self.bar.setFixedHeight(6); g.addWidget(self.bar)
        self.msg = label(t("График обновляется прямо во время расчёта.", "The chart updates during the run."), "muted", True); self.msg.setMinimumHeight(52); self.msg.setAlignment(Qt.AlignmentFlag.AlignTop); g.addWidget(self.msg)
        self.mode = B.Combo(); [self.mode.addItem(n, k) for k, n in modes()]; self.mode.activated.connect(lambda _i: self.edited())
        g.addWidget(label(t("Цель расчёта", "Goal"), "h")); g.addWidget(self.mode)
        self.wbox = W.QWidget(); wg = W.QGridLayout(self.wbox); wg.setContentsMargins(0, 0, 0, 0)
        for i, (k, n) in enumerate((("w_flat", t("Ровность на главном месте", "Flatness at the main seat")), ("w_stsv", t("Разброс между местами", "Seat-to-seat spread")), ("w_eff", t("Гашение сабов", "Sub cancellation")), ("w_delay", t("Штраф за задержку", "Delay penalty")))):
            wg.addWidget(label(n, "muted"), i, 0); x = self.f[k] = num(0, 0, 3, 1, w=74); wg.addWidget(x, i, 1)
        g.addWidget(self.wbox)
        self.lo, self.hi = num(20, 5, 100, 0, hz), num(120, 40, 400, 0, hz); self.f["f_lo"], self.f["f_hi"] = self.lo, self.hi
        g.addWidget(label(t("Диапазон", "Range"), "h")); g.addLayout(row(self.lo, label("–"), self.hi)); g.addWidget(label(t("Границы можно тянуть на графике за ручки внизу.", "Drag the edges by the handles at the bottom of the chart."), "muted", True))
        g.addWidget(label(t("Что можно менять", "What may change"), "h")); gr = W.QGridLayout(); self.sw = {}
        for i, (a, n) in enumerate((("use_delay", t("Задержка", "Delay")), ("use_polarity", t("Полярность", "Polarity")), ("use_allpass", "All-pass"), ("use_peq", "PEQ"), ("use_gain", "Gain"))):
            q = self.sw[a] = check(n, fn=lambda _=0: self.edited()); gr.addWidget(q, i // 2, i % 2)
        g.addLayout(gr); self.cbox = W.QWidget(); x = self.f["n_common"] = num(6, 0, 10, 0, w=74); r = row(label(t("Общих полос PEQ", "Shared PEQ bands"), "muted"), None, x); r.setContentsMargins(0, 0, 0, 0); self.cbox.setLayout(r); self.cbox.setToolTip("<p>" + t("Сабы сводятся своими фильтрами, а общий PEQ потом выравнивает сумму. 0 — не использовать.", "The subs are aligned with their own filters, then the shared PEQ evens out the sum. 0 = not used.") + "</p>"); g.addWidget(self.cbox)
        self.zone = check(t("Оптимизировать зону", "Optimize the zone"), fn=lambda _=0: self.edited(), tip=t("Ровность и одинаковость считаются по всем точкам, включая дополнительные с карты зоны («Анализ»). Экспериментально.", "Flatness and evenness are scored over all positions, including the extra ones from the zone map (Analysis). Experimental.")); g.addWidget(self.zone); g.addWidget(label(t("Целевая кривая", "Target curve"), "h"))
        self.target = combo([t("Ровная", "Flat"), "House curve", t("Из файла…", "From a file…"), t("Своя, по точкам", "Own, by points")], fn=self.pick_target, tip=t("Если потом будет работать коррекция комнаты в ресивере, оставьте ровную, а подъём баса задайте там.", "If room correction on your AVR runs afterwards, keep it flat and set the bass boost there.")); g.addWidget(self.target); self.t_other = button(t("Выбрать другой файл", "Choose another file"), self.load_target); g.addWidget(self.t_other)
        self.hbox = W.QWidget(); x = self.f["house_db"] = num(8, 0, 15, 1, db); y = self.f["house_corner"] = num(60, 30, 150, 0, hz); hr = row(label(t("подъём", "boost"), "muted"), x, label(t("центр", "center"), "muted"), y); self.hbox.setLayout(hr); g.addWidget(self.hbox)
        self.b_own = button(t("Сделать своей", "Make it my own"), self.make_own, tip=t("Превратить эту кривую в точки, которые можно двигать. Исходная останется как была.", "Turn this curve into points you can move. The original stays as it was.")); g.addWidget(self.b_own); self.pbox = W.QWidget(); pv = W.QVBoxLayout(self.pbox); pv.setContentsMargins(0, 0, 0, 0); pv.setSpacing(6)
        self.pt = W.QTableWidget(0, 2); self.pt.setHorizontalHeaderLabels([t("Гц", "Hz"), t("дБ", "dB")]); self.pt.verticalHeader().hide(); self.pt.setFixedHeight(168); self.pt.horizontalHeader().setSectionResizeMode(W.QHeaderView.ResizeMode.Stretch); self.pt.setSelectionBehavior(W.QAbstractItemView.SelectionBehavior.SelectRows); self.pt.itemChanged.connect(self.cell_pt); QtGui.QShortcut(QtGui.QKeySequence(QtGui.QKeySequence.StandardKey.Delete), self.pt, lambda: self.del_pt(self.pt.currentRow()), context=Qt.ShortcutContext.WidgetShortcut); pv.addWidget(self.pt)
        pv.addLayout(row(button("+", lambda: self.add_pt(), tip=t("Добавить точку", "Add a point")), button("−", lambda: self.del_pt(self.pt.currentRow()), tip=t("Удалить выбранную точку", "Delete the selected point")), button(t("Отменить", "Undo"), self.undo_pt, tip="Ctrl+Z"), button(t("Сохранить", "Save"), self.save_pts, tip=t("В текстовый файл: его можно загрузить в другой проект или в REW", "To a text file you can load in another project or in REW")), None, spacing=5)); pv.addWidget(label(t("На графике: щелчок по линии добавляет точку, тянуть — двигать, правый щелчок — удалить. Shift — без шага 0,5 дБ.", "On the chart: click the line to add a point, drag to move, right-click to delete. Shift turns off the 0.5 dB step."), "muted", True)); g.addWidget(self.pbox)
        self.tol_on = check(t("Показывать допуск ±", "Show tolerance ±"), fn=lambda _=0: self.edited(), tip=t("Полоса вокруг целевой кривой: что считать нормой", "A band around the target curve: what counts as fine")); x = self.f["tol_db"] = num(3, 0.5, 12, 1, db, 0.5); g.addLayout(row(self.tol_on, None, x))
        self.tol_h = check(t("Удерживать в допуске", "Keep within tolerance"), fn=lambda _=0: self.edited(), tip=t("Главное — не выходить из полосы, а внутри неё ровность почти не важна. Фильтры получаются мягче, больше сил идёт на одинаковость мест.", "What matters is staying inside the band; flatness inside it hardly counts. Filters get gentler and more effort goes into making the seats alike.")); g.addWidget(self.tol_h)
        self.lvl_on = check(t("Целевой уровень на MLP", "Target level at MLP"), fn=lambda _=0: self.edited(), tip=t("Можно задать правым щелчком по графику", "Right-click the chart to set it")); x = self.f["level_db"] = num(75, -120, 130, 1, db, 0.5); g.addLayout(row(self.lvl_on, None, x))
        x = self.f["level_boost_max"] = num(0, 0, 6, 1, db, 0.5); self.lb = W.QWidget(); lr = row(label(t("Поднимать не больше", "Raise by at most"), "muted"), None, x); lr.setContentsMargins(0, 0, 0, 0); self.lb.setLayout(lr); g.addWidget(self.lb)
        g.addWidget(label(t("Поиск", "Search"), "h")); sg = W.QGridLayout()
        for i, (k, n, a, b_, st) in enumerate((("generations", t("Поколений", "Generations"), 50, 5000, 50), ("pop_factor", t("Популяция, × параметров", "Population, × parameters"), 4, 30, 1), ("restarts", t("Перезапусков", "Restarts"), 1, 10, 1), ("smoothing", t("Сглаживание, 1/N окт.", "Smoothing, 1/N oct."), 3, 48, 1))):
            sg.addWidget(label(n, "muted"), i, 0); x = self.f[k] = num(a, a, b_, 0, "", st); sg.addWidget(x, i, 1)
        g.addLayout(sg); g.addWidget(button(t("Сохранить без расчёта", "Save without running"), self.save_pending, tip=t("Сохранить настройки как сценарий: расчёт начнёт «Фидбэк EQ»", "Save the settings as a scenario; Feedback EQ will compute it"))); g.addStretch(1)
        for k, x in self.f.items():
            x.valueChanged.connect(lambda _v: self.edited())
        return s

    def bottom(self):
        self.sc = table([t("Сценарий", "Scenario"), t("Цель", "Goal"), t("Ровность, дБ", "Flatness, dB"), t("Разброс, дБ", "Spread, dB")]); self.sc.setSelectionMode(W.QAbstractItemView.SelectionMode.SingleSelection)
        st = W.QHeaderView.ResizeMode.Stretch; self.sc.horizontalHeader().setSectionResizeMode(st); self.sc.itemSelectionChanged.connect(self.pick); self.sc.cellDoubleClicked.connect(lambda _r, c: self.rename() if c == 0 else None); self.sc.itemChanged.connect(self.renamed); self.sc.setToolTip("<p>" + t("Двойной щелчок по имени или F2 — переименовать, Delete — удалить", "Double-click the name or press F2 to rename, Delete to delete") + "</p>")
        for q, fn in ((QtGui.QKeySequence.StandardKey.Delete, self.delete), (Qt.Key.Key_F2, self.rename)):
            QtGui.QShortcut(QtGui.QKeySequence(q), self.sc, fn, context=Qt.ShortcutContext.WidgetShortcut)
        w = W.QWidget(); l1 = W.QVBoxLayout(w); l1.setContentsMargins(10, 6, 10, 10); l1.addWidget(self.sc); l1.addLayout(row(button(t("Переименовать", "Rename"), self.rename), button(t("Удалить", "Delete"), self.delete), None))
        ar = Qt.DockWidgetArea.BottomDockWidgetArea; d1 = self.dock(t("Сценарии", "Scenarios"), w, ar)
        self.fview = Segments([("text", t("Таблица", "Table")), ("graph", t("График", "Chart"))], "text"); self.fview.changed.connect(lambda k: self.fst.setCurrentIndex(k == "graph"))
        self.fl = table([t("Саб", "Sub"), t("Фильтр", "Filter"), t("Частота", "Frequency"), "Gain", "Q"]); self.fl.horizontalHeader().setSectionResizeMode(st)
        self.fch = Chart(t("дБ", "dB"), t("дБ", "dB")); self.fst = W.QStackedWidget(); self.fst.addWidget(self.fl); self.fst.addWidget(self.fch)
        w2 = W.QWidget(); l2 = W.QVBoxLayout(w2); l2.setContentsMargins(10, 6, 10, 10); l2.addLayout(row(self.fview, None)); l2.addWidget(self.fst); d2 = self.dock(t("Фильтры", "Filters"), w2, ar)
        self.ct = W.QTableWidget(); self.ct.verticalHeader().hide(); self.ct.setShowGrid(False); self.ct.setAlternatingRowColors(True); self.ct.itemChanged.connect(self.cons_edit)
        w3 = W.QWidget(); l3 = W.QVBoxLayout(w3); l3.setContentsMargins(10, 6, 10, 10); l3.addWidget(self.ct); d3 = self.dock(t("Пределы сабов", "Sub limits"), w3, ar)
        self.setCorner(Qt.Corner.BottomLeftCorner, Qt.DockWidgetArea.LeftDockWidgetArea); self.splitDockWidget(d1, d2, Qt.Orientation.Horizontal); self.tabifyDockWidget(d2, d3); d2.raise_(); self.resizeDocks([d1, d2], [230, 230], Qt.Orientation.Vertical); self.d3 = d3

    def fill_form(self):
        s = self.p.settings; self.lock = True
        for k, x in self.f.items():
            x.setValue(float(getattr(s, k)))
        for k, x in self.sw.items():
            x.setChecked(bool(getattr(s, k)))
        self.mode.setCurrentIndex(max(0, self.mode.findData(s.mode))); self.target.setItemText(2, s.target_name if s.target_pts else t("Из файла…", "From a file…")); self.target.setCurrentIndex(TARGETS.index(s.target) if s.target in TARGETS else 0); self.lvl_on.setChecked(bool(s.use_level)); self.tol_on.setChecked(bool(s.tol_show)); self.tol_h.setChecked(bool(s.tol_hold)); self.zone.setChecked(bool(s.use_zone)); self.fill_pts(); self.lock = False; self.vis()

    def vis(self):
        s = self.p.settings; self.wbox.setVisible(s.mode in ("custom", "complex")); self.hbox.setVisible(s.target == "house"); self.t_other.setVisible(s.target == "file"); self.pbox.setVisible(s.target == "points"); self.b_own.setVisible(s.target in ("house", "file")); self.cbox.setVisible(bool(s.common)); self.zone.setVisible(any(q.get("extra") for q in self.p.positions) or s.use_zone); self.lb.setVisible(s.use_level); self.f["level_db"].setEnabled(s.use_level)
        for k in ("use_peq", "use_gain"):
            self.sw[k].setEnabled(s.mode != "phase")

    def edited(self):
        """Любая правка сразу попадает в проект."""
        if self.lock:
            return
        s = self.p.settings; s.mode = self.mode.currentData(); s.target = TARGETS[self.target.currentIndex()]; s.use_level = self.lvl_on.isChecked(); s.tol_show, s.tol_hold, s.use_zone = self.tol_on.isChecked(), self.tol_h.isChecked(), self.zone.isChecked()
        for k, x in self.f.items():
            setattr(s, k, int(x.value()) if k in ("generations", "pop_factor", "restarts", "smoothing", "n_common") else x.value())
        for k, x in self.sw.items():
            setattr(s, k, x.isChecked())
        self.app.touch(); self.vis(); self.mark_aim()
        if not self.busy():
            self.draw()

    def pick_target(self):
        if self.target.currentIndex() == 2 and not self.p.settings.target_pts:
            return self.load_target()
        if self.target.currentIndex() == 3 and not self.p.settings.target_own:
            return self.make_own()
        self.edited()

    def load_target(self):
        """Готовая кривая: Dirac (.targetcurve, .txt), REW, .frd, .csv."""
        from subopt import target
        s = self.p.settings; fn, _ = W.QFileDialog.getOpenFileName(self, t("Целевая кривая", "Target curve"), "", "(*.targetcurve *.txt *.frd *.csv);;(*)")
        if fn:
            try:
                s.target_name, s.target_pts = target.load(fn); s.target = "file"; self.app.touch()
            except (OSError, ValueError) as e:
                W.QMessageBox.warning(self, B.APP, tr(str(e)))
        self.fill_form(); self.draw()

    # ---- своя кривая по точкам
    def make_own(self):
        """Точки берутся с кривой, которая выбрана сейчас."""
        from subopt import target
        s = self.p.settings
        if s.target_own and s.target != "flat" and not self.app.yes(t("Прежние точки заменятся этой кривой. Продолжить?", "The previous points will be replaced by this curve. Continue?")):
            return self.fill_form()
        s.target_own = [[20.0, 0.0], [40.0, 0.0], [80.0, 0.0], [150.0, 0.0]] if s.target in ("flat", "points") else target.to_points(lambda f: O.target_curve(f, s), s.f_lo, max(s.f_hi, s.f_lo * 2)); s.target = "points"; self.undo = []; self.app.touch(); self.fill_form(); self.draw()

    def fill_pts(self):
        self.pt.blockSignals(True); q = self.p.settings.target_own or []; self.pt.setRowCount(len(q))
        for r, x in enumerate(q):
            for c, v in enumerate(x):
                self.pt.setItem(r, c, W.QTableWidgetItem(f"{v:g}"))
        self.pt.blockSignals(False)

    def set_pts(self, q, keep=True):
        """Новый набор точек; прежний — в отмену. Высота линии на экране при этом не прыгает."""
        s = self.p.settings
        if keep:
            self.undo = (self.undo + [[list(x) for x in s.target_own or []]])[-50:]
        s.target_own = sorted([round(min(500.0, max(8.0, float(f))), 1), round(min(40.0, max(-40.0, float(d))), 2)] for f, d in q); self.hold = getattr(self, "lv", None); self.app.touch(); self.fill_pts(); self.mark_aim(); self.draw()

    def add_pt(self, f=None):
        q = self.p.settings.target_own or []
        if self.p.settings.target != "points" or len(q) >= 24:
            return
        if f is None:                           # в середину самого широкого промежутка
            k = max(range(len(q) - 1), key=lambda i: q[i + 1][0] / q[i][0]); f = math.sqrt(q[k][0] * q[k + 1][0])
        if all(abs(f / x[0] - 1) > 0.03 for x in q):
            self.set_pts(q + [[f, float(O.target_curve(np.array([f]), self.p.settings)[0])]])

    def del_pt(self, i):
        q = self.p.settings.target_own or []
        if self.p.settings.target != "points" or not 0 <= i < len(q):
            return
        if len(q) <= 2:
            return self.app.say(t("Нужно хотя бы две точки.", "At least two points are needed."))
        self.set_pts(q[:i] + q[i + 1:])

    def undo_pt(self):
        if self.undo and self.p.settings.target == "points":
            self.set_pts(self.undo.pop(), False)

    def cell_pt(self, it):
        q = [list(x) for x in self.p.settings.target_own]; r, c = it.row(), it.column()
        try:
            v = float(it.text().replace(",", ".").replace("−", "-"))
            if not math.isfinite(v) or c == 0 and (not 8 <= v <= 500 or any(i != r and abs(v / x[0] - 1) < 0.01 for i, x in enumerate(q))) or c == 1 and abs(v) > 40:
                raise ValueError
            q[r][c] = v
        except ValueError:
            self.app.say(t("Такое значение не подходит, оставлено прежнее.", "That value does not fit; the previous one is kept.")); return self.fill_pts()
        QtCore.QTimer.singleShot(0, lambda: self.set_pts(q))

    def save_pts(self):
        from subopt import target
        fn, _ = W.QFileDialog.getSaveFileName(self, t("Сохранить кривую", "Save the curve"), "target.txt", "(*.txt)")
        if fn:
            try:
                target.save(fn if os.path.splitext(fn)[1] else fn + ".txt", self.p.settings.target_own); self.app.say(t("Кривая сохранена.", "Curve saved."))
            except OSError as e:
                W.QMessageBox.warning(self, B.APP, str(e))

    def drag_pt(self, i, it):
        """Точку тянут: линия и полоса меняются на ходу, сам график не перерисовывается."""
        if self.lock:
            return
        q = self.p.settings.target_own
        if not self.dragging:
            self.dragging = True; self.undo = (self.undo + [[list(x) for x in q]])[-50:]
        x, y = it.pos().x(), it.pos().y() - self.lv; free = W.QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier; lo = q[i - 1][0] * 1.03 if i else 8.0; hi = q[i + 1][0] / 1.03 if i + 1 < len(q) else 500.0
        f = min(hi, max(lo, 10 ** x)); d = min(40.0, max(-40.0, y if free else round(y * 2) / 2)); q[i] = [round(f, 1), round(d, 2)]; self.lock = True; it.setPos(math.log10(f), self.lv + d); self.lock = False; self.move_target(); self.pt.blockSignals(True); [self.pt.item(i, c).setText(f"{v:g}") for c, v in enumerate(q[i])]; self.pt.selectRow(i); self.pt.blockSignals(False)

    def drop_pt(self):
        if self.dragging:
            self.dragging = False; self.hold = self.lv; self.app.touch(); self.mark_aim(); QtCore.QTimer.singleShot(0, self.draw)

    def move_target(self):
        s = self.p.settings; T = O.target_curve(self.tf_, s) + self.lv; k = self.tk_; self.tl_.setData(np.log10(self.tf_), T); self.ch.lines = [(n, a, T if n == t("Цель", "Target") else y, c) for n, a, y, c in self.ch.lines]
        if self.tb_ is not None:
            a, b = self.tb_.ends; x = np.log10(self.tf_[k]); a.setData(x, (T - s.tol_db)[k]); b.setData(x, (T + s.tol_db)[k])

    def draw_target(self, f, y):
        """Целевая линия, полоса допуска и, если кривая своя, её точки."""
        s = self.p.settings; ch = self.ch; T = O.target_curve(f, s); k = (f >= self.lo.value() - 1e-6) & (f <= self.hi.value() + 1e-6); k = k if k.sum() > 2 else np.ones(len(f), bool); self.hnd = []
        self.lv = s.level_db if s.use_level else self.hold if self.hold is not None and s.target == "points" else float(np.mean((y - T)[k]))
        if not (s.use_level or s.target != "flat" or s.tol_show):
            return
        first = s.target_pts[0][0] if s.target == "file" and s.target_pts else 0.0; self.tf_, self.tk_ = f, k
        if first > f[0] * 1.02:                 # в файле кривой здесь нет: линия продолжена и поэтому бледная
            g = f <= first; ch.curve(f[g], (T + self.lv)[g], t("Цель, продолжена", "Target, extended"), B.WARN, 1.4, True, 0.35); g = f >= first; self.tl_ = ch.curve(f[g], (T + self.lv)[g], t("Цель", "Target"), B.WARN, 1.4, True)
        else:
            self.tl_ = ch.curve(f, T + self.lv, t("Цель", "Target"), B.WARN, 1.4 if s.target != "points" else 2.0, s.target != "points", z=6 if s.target == "points" else 0)
        self.tb_ = ch.band(f[k], (T + self.lv - s.tol_db)[k], (T + self.lv + s.tol_db)[k], B.WARN) if s.tol_show else None
        if s.target == "points":
            for i, (a, d) in enumerate(s.target_own or []):
                it = pg.TargetItem(pos=(math.log10(a), self.lv + d), size=11, symbol="o", pen=pg.mkPen(B.WARN, width=2), hoverPen=pg.mkPen(B.FG, width=2), brush=pg.mkBrush(B.PANEL), hoverBrush=pg.mkBrush(B.WARN), movable=not self.busy()); it.setZValue(30); it.sigPositionChanged.connect(lambda x, i=i: self.drag_pt(i, x)); it.sigPositionChangeFinished.connect(lambda _x: self.drop_pt()); ch.addItem(it, ignoreBounds=True); self.hnd.append(it)

    def near_pt(self, pos):
        """Номер точки под курсором."""
        vb = self.ch.getPlotItem().vb
        for i, it in enumerate(self.hnd):
            q = vb.mapViewToScene(it.pos())
            if (q - pos).manhattanLength() < 14:
                return i
        return None

    def range_moved(self):
        if self.lock:
            return
        a, b = (10 ** x for x in self.region.getRegion()); self.lock = True; self.lo.setValue(round(a)); self.hi.setValue(round(b)); self.lock = False
        self.p.settings.f_lo, self.p.settings.f_hi = self.lo.value(), self.hi.value(); self.app.touch()

    def move_edge(self, i, x):
        """Границу тянут за ручку: в пределах полей ввода и не ближе 20 % к другой границе."""
        lo, hi = self.lo.value(), self.hi.value(); f = 10 ** x; f = min(max(f, self.lo.minimum()), self.lo.maximum(), hi / 1.2) if i == 0 else max(min(f, self.hi.maximum()), self.hi.minimum(), lo * 1.2); self.region.lines[i].setPos(math.log10(max(1.0, f)))

    def range_done(self):
        """Границу отпустили: линия цели, допуск и цифры считаются по новому диапазону."""
        if not self.lock and not self.busy():
            QtCore.QTimer.singleShot(0, lambda: None if self.busy() else (self.mark_aim(), self.draw()))

    def phase_kind(self, k):
        self.app.cfg.flags["phase_view"] = k; self.app.cfg.save(); self.draw()

    def draw_phase(self, i, n, f, name, parts, h0, h1, prm, cons):
        """Фаза одной точки: сумма, каждый саб или разница между сабами. Пунктир — до фильтров."""
        ph = self.ph; k = self.phk.value; one = n == 1; sub = self.p.subs; tag = "" if one else f" · {name}"; before = t("До", "Before"); pair = [("", h0, h1)] if k == "sum" else []

        def line(nm, h, col, w=1.6, dash=False, alpha=1.0, ok=None):
            x, y = B.wrap_phase(f, h)
            if ok is None:
                return ph.curve(x, y, nm, col, w, dash, alpha)
            m = np.interp(x, f, ok.astype(float)) > 0.5; ph.curve(x, np.where(m, y, np.nan), nm, col, w, dash, alpha); ph.curve(x, np.where(m, np.nan, y), nm + t(" · не важно", " · minor"), col, 1.1, dash, alpha * 0.28)
        if k == "sum":
            if one and prm is not None:
                line(before, h0, B.MUTED, 1.1, True, 0.8)
            return line(t("Фаза", "Phase") + tag, h1, B.MAIN if one else B.CURVES[i % 8])
        raw = [dsp.interp_complex(m.freq, m.H, f) for m in parts]; now = [h * O.sub_filter(prm[j], cons[j], f) for j, h in enumerate(raw)] if prm is not None else raw
        if k == "sub":
            if i:                                  # по местам и сабам сразу вышла бы каша: главное место
                return
            for j, s in enumerate(sub):
                if prm is not None:
                    line(f"{s['name']} · {before.lower()}", raw[j], B.CURVES[j % 8], 1.0, True, 0.5)
                line(s["name"], now[j], B.CURVES[j % 8])
            return
        r = min(max(0, self.pref.currentIndex()), len(sub) - 1)
        for j, s in enumerate(sub):
            if j == r:
                continue
            col = B.CURVES[(j if one else i) % 8] if not one or len(sub) > 2 else B.MAIN; nm = f"{s['name']} − {sub[r]['name']}{tag}"
            if one and prm is not None:
                line(f"{nm} · {before.lower()}", raw[j] * np.conj(raw[r]), B.MUTED if len(sub) < 3 else col, 1.0, True, 0.6)
            q = 20 * np.log10((np.abs(now[j]) + 1e-12) / (np.abs(now[r]) + 1e-12)); line(nm, now[j] * np.conj(now[r]), col, 2.0, ok=np.abs(q) < 10)

    def phase_frame(self):
        """Подготовить нижний график под выбранный вид."""
        k = self.phk.value; two = len(self.p.subs) > 1; d = k == "diff" and two; self.pref.setVisible(d and len(self.p.subs) > 2); names = [s["name"] for s in self.p.subs]
        if [self.pref.itemText(i) for i in range(self.pref.count())] != names:
            c = max(0, self.pref.currentIndex()); self.pref.clear(); self.pref.addItems(names); self.pref.setCurrentIndex(min(c, len(names) - 1))
        self.ph.getPlotItem().getAxis("left").setTicks([[(v, f"{v}".replace("-", "−")) for v in ((-180, -90, 0, 90, 180) if d else (-180, 0, 180))]])
        if d:
            for a, b, c in ((-90, 90, B.GOOD), (120, 180, B.BAD), (-180, -120, B.BAD)):
                q = QtGui.QColor(c); q.setAlpha(24); z = pg.LinearRegionItem((a, b), orientation="horizontal", brush=pg.mkBrush(q), pen=pg.mkPen(None), movable=False); z.setZValue(-6); self.ph.addItem(z, ignoreBounds=True)
        self.phint.setText({"sum": t("Все сабы вместе. Пунктир — до фильтров.", "All subs together. Dashed: before the filters."), "sub": t("С задержкой и фильтрами, на главном месте. Пунктир — до фильтров.", "With delay and filters, at the main seat. Dashed: before the filters."), "diff": t("Зелёное: сабы помогают друг другу. Красное: гасят. Бледное: один намного тише, не важно.", "Green: the subs help each other. Red: they cancel. Pale: one is much quieter, minor.") if two else t("Нужны хотя бы два саба.", "At least two subs are needed.")}[k]); self.phint.setToolTip("<p>" + self.phint.text() + "</p>")

    def put_region(self):
        self.region.blockSignals(True); self.region.setRegion((math.log10(self.lo.value()), math.log10(self.hi.value()))); self.region.blockSignals(False)

    def clicked(self, e):
        """Правый щелчок — целевой уровень. У своей кривой: по линии — новая точка, правый по точке — удалить."""
        vb = self.ch.getPlotItem().vb
        if self.p.settings.target == "points" and self.hnd and not self.busy() and not e.double() and vb.sceneBoundingRect().contains(e.scenePos()):
            i = self.near_pt(e.scenePos()); q = vb.mapSceneToView(e.scenePos()); f = 10 ** q.x()
            if i is not None:
                return QtCore.QTimer.singleShot(0, lambda: self.del_pt(i)) if e.button() == Qt.MouseButton.RightButton else self.pt.selectRow(i)
            y = vb.mapViewToScene(QtCore.QPointF(q.x(), float(O.target_curve(np.array([f]), self.p.settings)[0]) + self.lv)).y()
            if e.button() == Qt.MouseButton.LeftButton and abs(y - e.scenePos().y()) < 12:
                return QtCore.QTimer.singleShot(0, lambda: self.add_pt(f))
        if e.button() == Qt.MouseButton.RightButton and vb.sceneBoundingRect().contains(e.scenePos()):
            y = vb.mapSceneToView(e.scenePos()).y(); self.lock = True; self.f["level_db"].setValue(round(y, 1)); self.lvl_on.setChecked(True); self.lock = False; self.edited()
            self.msg.setText(t(f"Целевой уровень {y:.1f} дБ. Запустите расчёт.", f"Target level {y:.1f} dB. Run the optimization."))

    def fill_cons(self):
        p = self.p; self.ct.blockSignals(True); self.ct.setColumnCount(1 + len(p.subs)); self.ct.setRowCount(len(CONS)); self.ct.setHorizontalHeaderLabels([t("Предел", "Limit")] + [s["name"] for s in p.subs])
        for r, (k, n) in enumerate(CONS):
            it = W.QTableWidgetItem(t(*n)); it.setFlags(Qt.ItemFlag.ItemIsEnabled); self.ct.setItem(r, 0, it)
            for c, s in enumerate(p.subs, 1):
                self.ct.setItem(r, c, W.QTableWidgetItem(f"{getattr(p.constraints[s['id']], k):g}"))
        h = self.ct.horizontalHeader(); h.setSectionResizeMode(0, W.QHeaderView.ResizeMode.ResizeToContents)
        for c in range(1, 1 + len(p.subs)):
            h.setSectionResizeMode(c, W.QHeaderView.ResizeMode.Stretch)
        self.ct.blockSignals(False)

    def cons_edit(self, it):
        k = CONS[it.row()][0]; c = self.p.constraints[self.p.subs[it.column() - 1]["id"]]; old = getattr(c, k)
        try:
            v = float(it.text().replace(",", ".").replace("−", "-"))
            if not math.isfinite(v) or abs(v) > 1000 or (v < 0 and k not in ("gain_min", "gain_max")):
                raise ValueError
            if k == "gain_min" and v > c.gain_max or k == "gain_max" and v < c.gain_min or k.endswith("q_min") and not 0 < v <= getattr(c, k[:-3] + "max") or k.endswith("q_max") and v < getattr(c, k[:-3] + "min"):
                raise ValueError
            if k in ("n_peq", "n_ap"):
                v = int(v)
                if v > 20:
                    raise ValueError
            setattr(c, k, v); self.app.touch(); self.draw()
        except ValueError:
            self.app.say(t("Такое значение не подходит, оставлено прежнее.", "That value does not fit; the previous one is kept.")); v = old
        self.ct.blockSignals(True); it.setText(f"{v:g}"); self.ct.blockSignals(False)

    # ---- расчёт
    def busy(self):
        return self.th is not None

    def new_name(self, base=None):
        n = base or self.name.text().strip()
        names = {x["name"] for x in self.p.scenarios}
        if not n:
            k = 1
            while f"{t('Сценарий', 'Scenario')} {k}" in names:
                k += 1
            return f"{t('Сценарий', 'Scenario')} {k}"
        b, k = n, 2
        while n in names:
            n = f"{b} ({k})"; k += 1
        return n

    def start(self):
        if self.busy():
            self.stop_ev.set(); self.go.setEnabled(False); return
        s = self.p.settings
        try:
            if s.f_hi < s.f_lo * 1.5:
                raise ValueError(t("диапазон слишком узкий", "the range is too narrow"))
            s.common = H.shared(self.app); pids, mp = self.p.opt_inputs()
            if not pids:
                raise ValueError(t("нет точки, где замерены все сабы. Проверьте разметку на странице «Замеры».", "no position has all subs measured. Check the labels on the Measurements page."))
            prob = O.Problem(mp, pids, [x["id"] for x in self.p.subs], self.p.mlp_id(), self.p.cons_list(), s)
        except Exception as e:                       # noqa: BLE001
            W.QMessageBox.warning(self, B.APP, t("Нельзя запустить: ", "Cannot run: ") + tr(str(e))); return
        self.hold = None; self.stop_ev.clear(); self.t0 = time.time(); self.base = prob.baseline(); self.cur = dict(name=self.new_name(), mode=s.mode, mode_title=self.mode.currentText(), settings=asdict(s), constraints={k: asdict(v) for k, v in self.p.constraints.items()})

        def work():
            try:
                self.done.emit(O.run(prob, progress=lambda g, n, v: self.prog.emit(g, n, v), stop=self.stop_ev.is_set, snapshot=lambda *a: self.snap.emit(a), every=5))
            except Exception as e:                   # noqa: BLE001
                self.fail.emit(str(e))
        self.th = threading.Thread(target=work, daemon=True); self.th.start(); self.go.setText(t("Остановить", "Stop")); self.app.spin()

    def progress(self, g, n, _v):
        if self.busy():
            self.bar.setRange(0, n); self.bar.setValue(g); left = (time.time() - self.t0) / max(g, 1) * (n - g)
            self.msg.setText(t(f"Поколение {g} из {n}. Осталось около {left:.0f} с.", f"Generation {g} of {n}. About {left:.0f} s left."))

    def live(self, a):
        if self.busy():
            self.preview = a; self.draw(); self.filters(a[0])

    def idle(self):
        self.th = None; self.preview = None; self.go.setEnabled(True); self.go.setText(t("Рассчитать", "Run")); self.app.spin()

    def failed(self, e):
        if self.leaving:
            return
        self.idle(); W.QMessageBox.warning(self, B.APP, tr(e))

    def finished(self, r):
        if self.leaving:                        # программу закрывают: вопросы уже ни к чему
            return
        self.idle(); m = r["metrics"]; d = t("дБ", "dB")
        if r.get("stopped") and not self.app.yes(t(f"Расчёт остановлен. Оставить найденные фильтры? Ровность {m['base_flat']:.1f} → {m['flat']:.1f} дБ.", f"The run was stopped. Keep the filters found so far? Flatness {m['base_flat']:.1f} → {m['flat']:.1f} dB.")):
            self.msg.setText(t("Остановлено, фильтры не сохранены.", "Stopped, filters not kept.")); return self.refresh()
        self.p.scenarios.append(dict(self.cur, params=r["params"], metrics=m, positions=r["positions"], created=H.stamp())); self.p.selected = self.cur["name"]; self.name.clear()
        x = t(f"Готово за {time.time() - self.t0:.0f} с.", f"Done in {time.time() - self.t0:.0f} s."); sh = m.get("level_short") or 0
        if m.get("level_target") is not None and sh > 0.05:
            x += t(f" До целевого уровня не хватает {sh:.1f} {d}: прибавьте громкость.", f" {sh:.1f} {d} short of the target level: turn it up.")
        self.msg.setText(x); self.app.changed(t("Оптимизация: ", "Optimization: ") + self.p.selected)
        if self.p.settings.tol_hold and getattr(self, "out", None):
            self.msg.setText(x + t(" Вне допуска: ", " Outside the tolerance: ") + self.off_band() + ".")

    def save_pending(self):
        n = self.new_name(); z = dict(base_flat=0, flat=0, base_stsv=0, stsv=0, base_eff=0, eff=0, levels=[])
        self.p.scenarios.append(dict(name=n, mode=self.p.settings.mode, mode_title=t("без расчёта", "not computed"), pending=True, params=O.identity_params(len(self.p.subs)), metrics=z, positions=[q["id"] for q in self.p.positions],
                                     settings=asdict(self.p.settings), constraints={k: asdict(v) for k, v in self.p.constraints.items()}, created=H.stamp()))
        self.p.selected = n; self.name.clear(); self.app.changed(t("Сценарий без расчёта: ", "Scenario not computed: ") + n)

    # ---- сценарии
    def scn(self):
        return next((x for x in self.p.scenarios if x["name"] == self.p.selected and not x.get("pending") and len(x["params"]) == len(self.p.subs)), None)

    def pick(self):
        i = self.sc.currentRow()
        if 0 <= i < len(self.p.scenarios) and self.p.scenarios[i]["name"] != self.p.selected:
            self.p.selected = self.p.scenarios[i]["name"]; self.app.picked()

    def may_edit(self):
        if self.busy() or self.app.job.busy():
            self.app.say(t("Сначала дождитесь конца текущей работы.", "Wait for the current job to finish.")); return False
        return True

    def rename(self):
        """Имя правится прямо в строке списка."""
        r = next((i for i, x in enumerate(self.p.scenarios) if x["name"] == self.p.selected), None)
        if r is not None and self.may_edit():
            it = self.sc.item(r, 0); self.sc.setFocus(); self.sc.setCurrentItem(it); self.sc.editItem(it)

    def renamed(self, it):
        r = it.row()
        if it.column() or not 0 <= r < len(self.p.scenarios):
            return
        s = self.p.scenarios[r]; old = s["name"]; n = " ".join(it.text().split())[:80]
        if n == old or not n:
            self.sc.blockSignals(True); it.setText(old); self.sc.blockSignals(False); return
        n = self.new_name(n); st = self.app.cfg.state.get(self.app.cfg.key())
        if st and st.get("scenario") == old:
            st["scenario"] = n; self.app.cfg.save()
        s["name"] = n
        if self.p.selected == old:
            self.p.selected = n
        QtCore.QTimer.singleShot(0, lambda: (self.app.changed(), self.sc.setFocus()))

    def delete(self):
        r = next((i for i, x in enumerate(self.p.scenarios) if x["name"] == self.p.selected), None)
        if r is None or not self.may_edit():
            return
        s = self.p.scenarios[r]; st = self.app.cfg.state.get(self.app.cfg.key()) or {}; q = t(f"Удалить сценарий «{s['name']}»?", f"Delete scenario “{s['name']}”?")
        if st.get("scenario") == s["name"] and H.auto_dsp(self.app):
            q += "\n\n" + t("Он сейчас загружен в ", "It is currently loaded in ") + H.dsp_name() + t(". Фильтры там останутся, убирает их кнопка «Вернуть».", ". The filters stay there; Roll back removes them.")
        if self.app.yes(q):
            self.p.snapshot(t("Перед удалением сценария", "Before deleting a scenario")); self.p.scenarios.remove(s); k = self.p.scenarios; self.p.selected = k[min(r, len(k) - 1)]["name"] if k else None; self.app.changed(); self.sc.setFocus()

    def off_band(self):
        """Где кривая осталась вне допуска: словами, для подсказки."""
        return ", ".join((f"{a:.0f}–{b:.0f}" if b > a * 1.03 else f"{a:.0f}") + " " + t("Гц", "Hz") + f" {d:+.0f} " + t("дБ", "dB") for a, b, d in self.out[:4]) + ("…" if len(self.out) > 4 else "")

    def aim_changed(self, x):
        """Сценарий посчитан по другой целевой кривой."""
        f = O.OptSettings.__dataclass_fields__; st = x.get("settings") or {}
        if not st or x.get("pending") or x.get("mains"):
            return False
        g = dsp.log_grid(self.p.settings.f_lo, self.p.settings.f_hi, 6); d = O.target_curve(g, O.OptSettings(**{a: b for a, b in st.items() if a in f})) - O.target_curve(g, self.p.settings); return bool(np.abs(d - d.mean()).max() > 0.4)

    def mark_aim(self):
        """Обновить пометки «другая цель», не трогая остальное."""
        for r, x in enumerate(self.p.scenarios):
            it = self.sc.item(r, 1)
            if it:
                it.setText(self.aim_text(x))

    def aim_text(self, x):
        return (t("С колонками", "With speakers") if x.get("mains") else tr(x.get("mode_title", ""))) + (t(" · другая цель", " · other target") if self.aim_changed(x) else "")

    def refresh(self):
        self.hold = None; self.fill_form(); self.fill_cons(); self.sc.blockSignals(True); rows = []
        for x in self.p.scenarios:
            m = x.get("metrics") or {}; f = lambda k: f"{m['base_' + k]:.1f} → {m[k]:.1f}" if k in m and "base_" + k in m and not x.get("pending") else "—"
            rows.append((x["name"], self.aim_text(x), f("flat"), f("stsv")))
        fill(self.sc, rows)
        for r, x in enumerate(self.p.scenarios):
            if x["name"] == self.p.selected:
                self.sc.selectRow(r)
        self.sc.blockSignals(False); s = self.scn(); self.filters(self.preview[0] if self.preview else s["params"] if s else None); self.draw(); self.dsp_state()

    # ---- miniDSP
    def dsp_state(self):
        app = self.app; own = H.own_eq(self.p); auto = H.auto_dsp(app); s = self.scn(); free = not app.job.busy()
        self.b_back.setVisible(auto); self.b_up.setEnabled(bool(s) and free); st = app.cfg.state.get(app.cfg.key()); pr = app.cfg.hw["preset"]
        self.b_back.setEnabled(free and auto)
        if own:
            self.b_up.setText(t("Настройки для ввода", "Settings to type in")); self.dsp_lbl.setText(t("Свой эквалайзер: ", "Own equalizer: ") + tr(device.describe(device.active(self.p.settings))))
        elif not auto:
            self.b_up.setText(t("Указать папку", "Set the folder") if H.APO else t("Файлы для miniDSP", "Files for miniDSP")); self.dsp_lbl.setText(t("Equalizer APO: включите доступ и укажите его папку config в «Оборудовании».", "Equalizer APO: allow access and set its config folder in Hardware.") if H.APO else t("miniDSP вручную: сохраните файлы и загрузите их в программе miniDSP.", "Manual miniDSP: save the files and load them in the miniDSP app."))
        else:
            self.b_up.setText(t("Загрузить в ", "Upload to ") + H.dsp_name()); x = "Equalizer APO: " if H.APO else t(f"Пресет {pr}: ", f"Preset {pr}: ")
            if not st:
                x += t("программа туда ещё не писала", "not written by the program yet")
            elif st.get("scenario"):
                x += t(f"загружен «{st['scenario']}», {st['time']}", f"“{st['scenario']}” uploaded {st['time']}")
            else:
                x += t(f"без фильтров, {st['time']}", f"no filters, {st['time']}")
            z = [f"{q['name']} {self.p.trim[q['id']]:+.1f}" for q in self.p.subs if self.p.trim.get(q["id"])]
            self.dsp_lbl.setText(x + (t("  ·  выровненный gain: ", "  ·  matched gain: ") + ", ".join(z) + t(" дБ", " dB") if z else ""))

    def has_zero(self):
        return self.app.cfg.key() in self.app.cfg.zero

    def upload(self):
        s = self.scn(); app = self.app
        if not s:
            return
        if H.own_eq(self.p):
            d = W.QDialog(self); d.setObjectName("page"); d.setWindowTitle(s["name"]); d.resize(560, 460); v = W.QVBoxLayout(d); x = B.LogBox(); x.setPlainText(tr(device.table(self.p.subs, self.p.with_trim(s["params"]), self.p.cons_list(), device.active(self.p.settings)))); v.addWidget(x)
            v.addLayout(row(None, button(t("Скопировать", "Copy"), lambda: W.QApplication.clipboard().setText(x.toPlainText())), button(t("Закрыть", "Close"), d.accept, "go"))); d.exec(); return
        if not H.auto_dsp(app):
            return app.show_page("hw" if H.APO else "export")
        if not app.need_hw():
            return
        if H.outputs_clash(self.p):
            return app.say(H.clash_text())
        pr = app.cfg.hw["preset"]; z = self.has_zero(); prm = self.p.with_trim(s["params"])
        g = ", ".join(f"{q['name']} {x['gain_db']:+.1f}" for q, x in zip(self.p.subs, prm))
        txt = t(f"Записать «{s['name']}» в {H.place(app)}?\n\nФильтры, задержки и полярность на выходах сабов будут заменены. Gain: {g} дБ.",
                f"Write “{s['name']}” to {H.place(app)}?\n\nFilters, delays and polarity on the sub outputs will be replaced. Gain: {g} dB.")
        if O.common_of(s["params"]):
            ins = H.shared_inputs(app); txt += t(f"\n\nОбщий PEQ запишется на вход {', '.join(str(i + 1) for i in ins)}, прежние фильтры там сотрутся.", f"\n\nThe shared PEQ goes to input {', '.join(str(i + 1) for i in ins)}; old filters there are erased.") if ins else "" if H.APO else t("\n\nОбщий PEQ сейчас выключен в «Оборудовании», поэтому он разложится по выходам.", "\n\nThe shared PEQ is off in Hardware, so it will be spread over the outputs.")
        if self.p.room():
            txt += t(f"\n\nВ gain вошёл запас {self.p.room():.1f} дБ под Linkwitz transform.", f"\n\nThe gain includes {self.p.room():.1f} dB of headroom for the Linkwitz transform.")
        if s.get("old_level"):
            txt += t("\n\nСценарий посчитан до выравнивания уровней, лучше пересчитать.", "\n\nThis scenario was computed before level matching; better run it again.")
        if not z:
            b = W.QMessageBox(self); b.setWindowTitle(B.APP); b.setText(txt + t("\n\nУровни сабов ещё не выравнивались через программу. Она не знает, какой gain стоит сейчас, и заменит его.", "\n\nThe sub levels have not been matched by the program. It does not know the current gain and will replace it."))
            r = W.QMessageBox.ButtonRole; b1 = b.addButton(t("Сначала выровнять", "Match levels first"), r.AcceptRole); b2 = b.addButton(t("Всё равно загрузить", "Upload anyway"), r.DestructiveRole); b.addButton(t("Отмена", "Cancel"), r.RejectRole); b.setDefaultButton(b1); b.exec()
            if b.clickedButton() is b1:
                return app.show_page("meas")
            if b.clickedButton() is not b2:
                return
        elif not app.yes(txt):
            return
        cons = self.p.cons_list(); params = s["params"]

        def work():
            rig = H.make_rig(app); rig.clear({q["id"]: self.p.trim.get(q["id"], 0.0) for q in self.p.subs}); rig.upload(params, cons); return True
        app.job.start(work, lambda _r: self.wrote(s["name"], t(f"«{s['name']}» загружен в {H.place(app)}. Теперь сделайте контрольный замер.", f"“{s['name']}” is now {H.in_place(app)}. Make a verification measurement.")), lambda _e: self.wrote_bad(), mic=False)

    def rollback(self):
        app = self.app; pr = app.cfg.hw["preset"]; st = app.cfg.state.get(app.cfg.key()) or {}; z = self.has_zero()
        if not app.need_hw():
            return
        gain = {q["id"]: self.p.trim.get(q["id"], 0.0) for q in self.p.subs} if z or st.get("scenario") else None
        txt = t(f"Убрать фильтры, задержки и инверсию с выходов сабов {H.in_place(app)}?\n\n", f"Remove filters, delays and inversion from the sub outputs {H.in_place(app)}?\n\n") + \
            (t("Выровненные уровни останутся.", "The matched levels stay.") if z else t("Gain станет 0 дБ: выравнивания через программу не было.", "Gain becomes 0 dB: the program has not matched the levels.") if gain else t("Gain останется как есть.", "Gain stays as it is.")) + \
            t(" Сабсоник, Linkwitz transform и общий PEQ тоже сотрутся: до новой загрузки не играйте громко.", " The subsonic, the Linkwitz transform and the shared PEQ are erased too: do not play loud until the next upload.")
        if app.yes(txt):
            app.job.start(lambda: H.make_rig(app).clear(gain) or True, lambda _r: self.wrote(None, t("Фильтры убраны, уровни на месте.", "Filters removed, levels kept.")), lambda _e: self.wrote_bad(), mic=False)

    def wrote(self, name, text):
        self.app.cfg.state[self.app.cfg.key()] = dict(clean=name is None, scenario=name, time=H.stamp()); self.app.cfg.save(); self.app.say(text); self.app.changed()

    def wrote_bad(self):
        self.app.cfg.state.pop(self.app.cfg.key(), None); self.app.cfg.save(); self.app.say(t("Запись прервалась: там может быть часть фильтров. Повторите загрузку или нажмите «Вернуть».", "Writing was interrupted: only part of the filters may be there. Upload again or press Roll back.")); self.dsp_state()

    # ---- вид
    def filters(self, prm):
        rows = []; hz, d = t("Гц", "Hz"), t("дБ", "dB"); cons = self.p.cons_list(); f = dsp.log_grid(10, 250, 48); self.fch.reset(); com = O.common_of(prm or [])
        eq = lambda n, q: [(n, "All-pass", f"{a:.1f} {hz}", "", f"{b:.2f}") for a, b in q["allpass"]] + [(n, "PEQ", f"{a:.1f} {hz}", f"{b:+.1f} {d}", f"{e:.2f}") for a, b, e in sorted(q["peq"]) if abs(b) > 0.05]
        if com:
            rows += eq(t("Общие", "Shared"), com); self.fch.curve(f, 20 * np.log10(np.abs(O.eq_resp(com, f)) + 1e-6), t("Общий PEQ", "Shared PEQ"), B.WARN, 1.6, True)
        for i, (s, q, c) in enumerate(zip(self.p.subs, prm or [], cons)):
            n = s["name"]; rows.append((n, t("Задержка", "Delay"), f"{q['delay_ms']:.2f} " + t("мс", "ms"), "", ""))
            if q["invert"]:
                rows.append((n, t("Полярность", "Polarity"), t("инверсия", "inverted"), "", ""))
            if abs(q.get("gain_db", 0)) > 0.04:
                rows.append((n, "Gain", "", f"{q['gain_db']:+.1f} {d}", ""))
            if c.subsonic_hz:
                rows.append((n, t("Сабсоник", "Subsonic"), f"{c.subsonic_hz:g} {hz}", c.subsonic_kind, ""))
            if c.lt:
                rows.append((n, "Linkwitz transform", f"{c.lt[0]:g} → {c.lt[2]:g} {hz}", "", f"{c.lt[1]:g} → {c.lt[3]:g}"))
            rows += eq(n, q)
            self.fch.curve(f, 20 * np.log10(np.abs(O.sub_filter(dict(q, delay_ms=0.0), c, f)) + 1e-6), n, B.CURVES[i % 8], 2.2)
        fill(self.fl, rows); self.fch.view(10, 250, -20, 12 if any(c.lt for c in cons) else 6)

    def draw(self):
        ch = self.ch; ch.reset(); self.ph.reset(); self.pbx.setVisible(self.vph.isChecked()); self.phase_frame(); [g.allow(not self.busy()) for g in self.grips]; self.region.setMovable(not self.busy()); p = self.p; pids, mp = p.opt_inputs(); mlp = p.mlp_id(); cons = p.cons_list(); s = self.scn(); prm = self.preview[0] if self.preview else (s["params"] if s else None)
        if mlp not in pids:
            self.title.setText(t("Нет замеров всех сабов на главном месте", "The main seat needs all subs measured")); [x.setText("—") for x in self.kpi.values()]; return
        self.title.setText(t("Идёт расчёт", "Running") if self.preview else (s["name"] if s else t("Пока без фильтров", "No filters yet"))); show = [mlp] + [x for x in pids if x != mlp] if self.where.value == "all" else [mlp]; ys = []; frac = int(p.settings.smoothing)
        for i, pid in enumerate(show):
            parts = [mp[(pid, x["id"])] for x in p.subs]; f = dsp.log_grid(max(10, max(m.freq[0] for m in parts)), min(250, min(m.freq[-1] for m in parts)), 48); name = p.pos(pid)["name"]; one = len(show) == 1; col = B.CURVES[i % 8]
            h0 = O.predict(parts, None, cons, f, with_hp=False); y0 = dsp.smooth_db(f, h0, frac); ys.append(y0)
            if one or prm is None:
                ch.curve(f, y0, t("До", "Before") + ("" if one else f" · {name}"), B.MUTED if one else col, 1.8, dash=one)
            h1 = h0
            if prm is not None:
                h1 = O.predict(parts, prm, cons, f); y = dsp.smooth_db(f, h1, frac); ys.append(y); ch.curve(f, y, t("После", "After") + ("" if one else f" · {name}"), B.MAIN if one else col, 3.0, z=5)
            if self.vph.isChecked():
                self.draw_phase(i, len(show), f, name, parts, h0, h1, prm, cons)
            if i == 0:
                f0_ = f; raw = [dsp.interp_complex(m.freq, m.H, f) for m in parts]; sep = [h * (O.sub_filter(prm[j], cons[j], f) if prm is not None else 1) for j, h in enumerate(raw)]
                if self.vsubs.isChecked():
                    for j, h in enumerate(sep):
                        ch.curve(f, dsp.smooth_db(f, h, frac), p.subs[j]["name"], B.CURVES[j % 8], 1.4, alpha=0.8)
                k = (f >= self.lo.value()) & (f <= self.hi.value()); k = k if k.any() else slice(None)
                loss = lambda q: float(np.max((dsp.smooth_db(f, sum(np.abs(h) for h in q), 12) - dsp.smooth_db(f, sum(q), 12))[k])); l0, l1 = loss(raw), loss(sep)
        a = np.concatenate(ys); st = p.settings
        self.draw_target(f0_, ys[min(1, len(ys) - 1)] if prm is not None else ys[0]); p0, _o = O.in_band(f0_, ys[0], st); p1, self.out = O.in_band(f0_, ys[min(1, len(ys) - 1)], st) if prm is not None else (p0, _o)
        self.kpi["band"].setText(f"{100 * p0:.0f} <span style='color:{B.MUTED}'>→</span> <span style='color:{B.GOOD if p1 >= p0 - 0.005 else B.BAD}'>{100 * p1:.0f}</span> %" if prm is not None else f"{100 * p0:.0f} %"); self.kpi["band"].setToolTip((t("Вне допуска: ", "Outside the tolerance: ") + self.off_band()) if self.out else t("Вся кривая в допуске.", "The whole curve is within the tolerance."))
        ch.addItem(self.region); self.put_region(); f_hi = min(200, f0_[-1]) if self.hi.value() <= 180 else f0_[-1]; ch.view(max(10, 0.8 * self.lo.value()), f_hi, max(np.percentile(a, 2) - 6, a.max() - 45), a.max() + 4)
        self.ph.home = (*ch.home[:2], -200, 200); self.ph.setYRange(-200, 200, padding=0); d = t(" дБ", " dB"); m = s["metrics"] if s and not self.preview else {}
        arrow = lambda x, y: f"{x:.1f} <span style='color:{B.MUTED}'>→</span> <span style='color:{B.GOOD if y <= x + 0.05 else B.BAD}'>{y:.1f}</span>{d}"
        single = len(pids) == 1
        if self.preview or m:
            b0 = (self.base["flat"], self.base["stsv"]) if self.preview and self.base else (m.get("base_flat"), m.get("base_stsv")); now = (self.preview[2], self.preview[3]) if self.preview else (m["flat"], m["stsv"])
            for key, x, y in zip(("flat", "stsv"), b0, now):
                self.kpi[key].setText(arrow(x, y) if x is not None else f"{y:.1f}{d}")
            self.kpi["loss"].setText(arrow(l0, l1))
        else:
            try:
                b = O.Problem(mp, pids, [x["id"] for x in p.subs], mlp, cons, p.settings).baseline(); self.kpi["flat"].setText(f"{b['flat']:.1f}{d}"); self.kpi["stsv"].setText(f"{b['stsv']:.1f}{d}")
            except Exception:                        # noqa: BLE001 — показатели не должны мешать графику
                self.kpi["flat"].setText("—"); self.kpi["stsv"].setText("—")
            self.kpi["loss"].setText(f"{l0:.1f}{d}")
        if single:
            self.kpi["stsv"].setText("—")
