"""The run: settings in words, scenarios, charts, upload to the miniDSP and rollback."""
from __future__ import annotations

import copy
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
from subopt.pool import cores
from subopt.i18n import tr
from . import base as B, hw as H, trouble
from . import chart as C
from .chart import FINE, Chart, param
from .manual import ManualEdit
from .base import t, label, button, row, check, num, combo, frame, toggle, many, Elided, Segments, DockPage, table, fill
from .icons import icon
from .parts import Chips, DockTitle, Figure, Groups, Popover, Sentence, figure
from .physics import ask

TARGETS = ("flat", "house", "file", "points")
# key, name, lowest, highest, decimals, step, word for zero, what it belongs to
CONS = [("max_boost", ("Подъём не больше, дБ", "Max boost, dB"), 0, 24, 1, 0.5, None, "level"), ("max_cut", ("Срез не больше, дБ", "Max cut, dB"), 0, 40, 1, 1, None, "use_peq"), ("noboost_below", ("Без подъёмов ниже, Гц", "No boost below, Hz"), 0, 200, 1, 1, ("нет", "off"), "level"),
        ("subsonic_hz", ("Сабсоник, Гц", "Subsonic, Hz"), 0, 80, 1, 1, ("нет", "off"), None), ("delay_max", ("Задержка до, мс", "Max delay, ms"), 0, 80, 2, 1, None, "use_delay"), ("gain_min", ("Gain от, дБ", "Gain from, dB"), -40, 0, 1, 0.5, None, "use_gain"), ("gain_max", ("Gain до, дБ", "Gain to, dB"), -40, 12, 1, 0.5, None, "use_gain"),
        ("n_peq", ("Фильтров PEQ", "PEQ filters"), 0, 20, 0, 1, None, "use_peq"), ("peq_f_min", ("PEQ от, Гц", "PEQ from, Hz"), 0, 400, 1, 1, ("авто", "auto"), "use_peq"), ("peq_f_max", ("PEQ до, Гц", "PEQ to, Hz"), 0, 400, 1, 1, ("авто", "auto"), "use_peq"), ("peq_q_min", ("PEQ: Q от", "PEQ: Q from"), 0.1, 50, 2, 0.1, None, "use_peq"), ("peq_q_max", ("PEQ: Q до", "PEQ: Q to"), 0.1, 50, 2, 0.5, None, "use_peq"),
        ("n_ap", ("Фильтров all-pass", "All-pass filters"), 0, 4, 0, 1, None, "use_allpass"), ("ap_f_min", ("All-pass от, Гц", "All-pass from, Hz"), 0, 400, 1, 1, ("авто", "auto"), "use_allpass"), ("ap_f_max", ("All-pass до, Гц", "All-pass to, Hz"), 0, 400, 1, 1, ("авто", "auto"), "use_allpass"), ("ap_q_min", ("All-pass: Q от", "All-pass: Q from"), 0.1, 50, 2, 0.1, None, "use_allpass"), ("ap_q_max", ("All-pass: Q до", "All-pass: Q to"), 0.1, 50, 2, 0.5, None, "use_allpass")]


def modes():
    return [("complex", t("Комплексный", "Balanced")), ("mlp", t("Только главное место", "Main seat only")), ("stsv", t("Одинаково на всех местах", "Same at every seat")),
            ("phase", t("Только фаза и задержки", "Phase and delays only")), ("spl", t("Максимум громкости", "Maximum output")), ("custom", t("Свои веса", "Own weights"))]


class OptPage(DockPage):
    done = QtCore.Signal(object); prog = QtCore.Signal(int, int, float); snap = QtCore.Signal(object); fail = QtCore.Signal(object); stg = QtCore.Signal(str)

    def __init__(self, app):
        super().__init__(app); self.th = None; self.leaving = False; self.stop_ev = threading.Event(); self.preview = None; self.base = None; self.hold = None; self.hnd = []; self.undo = []; self.dragging = False; self.lock = True        # until it is filled for the first time the form is empty and does not write to the project
        c = W.QWidget(); c.setObjectName("page"); v = W.QVBoxLayout(c); v.setContentsMargins(24, 14, 24, 0); v.setSpacing(8); self.chips = Chips(); self.chips.picked.connect(self.pick_name); self.chips.menu.connect(self.scn_menu)
        self.b_new = button(t("Новый", "New"), self.new_scn, "chip", t("Ещё один сценарий: дать ему имя и посчитать или сохранить настройки без расчёта", "One more scenario: name it and run, or save the settings without a run")); self.b_new.setIcon(icon("plus", B.MUTED)); self.b_list = button("", lambda: self.show_dock(self.d_sc), "chip", t("Все сценарии списком: сравнить, переименовать, удалить", "All scenarios as a list: compare, rename, delete")); self.b_list.setIcon(icon("list", B.MUTED)); self.b_list.setAccessibleName(t("Список сценариев", "List of scenarios"))
        self.hw_ = W.QWidget(); h = W.QHBoxLayout(self.hw_); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(8); h.addWidget(label(t("Расчёт", "Run"), "h1")); h.addSpacing(8); h.addWidget(self.chips, 1); h.addWidget(self.b_new); h.addWidget(self.b_list); self.b_set = button("", lambda: self.show_dock(self.d_set), "chip", t("Все настройки расчёта сразу, панелью слева", "All settings of the run at once, in a panel on the left")); self.b_set.setIcon(icon("wrench", B.MUTED)); self.b_set.setAccessibleName(t("Все настройки", "All settings")); h.addWidget(self.b_set); v.addWidget(self.hw_)
        self.words = Sentence(); self.words.picked.connect(self.open_group); v.addWidget(self.words); self.kpi = {}; self.figs = W.QWidget(); k = W.QGridLayout(self.figs); k.setContentsMargins(0, 0, 0, 0); k.setHorizontalSpacing(16); self.kg = k
        for i, (key, name) in enumerate((("flat", t("Ровность на главном месте", "Flatness at the main seat")), ("stsv", t("Разброс между местами", "Seat-to-seat spread")), ("loss", t("Самое сильное гашение", "Strongest cancellation")), ("band", t("В допуске на главном месте", "Within tolerance at the main seat")))):
            f = Figure(name); self.kpi[key] = f.v; k.addWidget(f, 0, i); k.setColumnStretch(i, 1)
        v.addWidget(self.figs); box, b = frame(None, (0, 0, 0, 0), True); b.setSpacing(6); self.left = b
        self.where = Segments([("mlp", t("Главное место", "Main seat")), ("all", t("Все места", "All positions"))], "mlp"); self.where.changed.connect(lambda _k: self.draw())
        self.vsubs = toggle(t("Каждый саб", "Each sub"), fn=lambda _=0: self.draw()); self.vph = toggle(t("Фаза", "Phase"), fn=self.with_phase, tip=t("Второй график под откликом. В невысоком окне график фильтров на это время уступает ему место.", "A second chart under the response. In a low window the filters chart makes room for it.")); self.title = Elided("", "h")
        r = row(self.title, self.vsubs, self.vph, self.where, ask(app, "aim")); r.setStretch(0, 1); b.addLayout(r); sp = self.vsp = W.QSplitter(Qt.Orientation.Vertical); sp.setHandleWidth(6); b.addWidget(sp, 1)
        self.ch = Chart(t("дБ", "dB"), t("дБ", "dB"), key="opt", smooth=12); self.ph = Chart("°", "°", 0, master=self.ch); self.ch.on_change = self.draw; self.ch.params = self.offers; self.ch.explain = self.explain; self.ph.setXLink(self.ch); self.ch.links, self.ph.links = [self.ph], [self.ch]
        self.ph.getPlotItem().getAxis("left").setTicks([[(-180, "−180"), (0, "0"), (180, "180")]]); self.ph.setMouseEnabled(y=False)
        self.pbx = W.QWidget(); pv = W.QVBoxLayout(self.pbx); pv.setContentsMargins(0, 0, 0, 0); pv.setSpacing(4); k0 = app.cfg.flags.get("phase_view", "sum")
        self.phk = Segments([("sum", t("Общая", "Sum")), ("sub", t("Каждый саб", "Each sub")), ("diff", t("Разница", "Difference"))], k0 if k0 in ("sum", "sub", "diff") else "sum"); self.phk.changed.connect(self.phase_kind); self.pref = B.Combo(); self.pref.setMinimumWidth(110); self.pref.setToolTip("<p>" + t("С каким сабом сравнивать остальные", "Which sub to compare the others with") + "</p>"); self.pref.activated.connect(lambda _i: self.draw()); self.phint = label("", "muted"); self.phint.setSizePolicy(W.QSizePolicy.Policy.Ignored, W.QSizePolicy.Policy.Preferred)
        r = row(self.phk, self.pref, self.phint, ask(app, "sum")); r.setStretch(2, 1); pv.addLayout(r); pv.addWidget(self.ph, 1); sp.addWidget(self.ch); sp.addWidget(self.pbx); sp.setSizes([460, 190]); sp.setStretchFactor(0, 5)
        self.ch.setToolTip(""); self.ch.scene().sigMouseClicked.connect(self.clicked)
        a1, a2 = QtGui.QColor(B.FG), QtGui.QColor(B.FG); a1.setAlpha(7); a2.setAlpha(16)
        self.region = pg.LinearRegionItem(brush=pg.mkBrush(a1), hoverBrush=pg.mkBrush(a2), pen=pg.mkPen(B.HOVER, width=1.3), hoverPen=pg.mkPen(B.ACC, width=3)); self.region.setZValue(-5); self.region.sigRegionChanged.connect(self.range_moved); self.region.sigRegionChangeFinished.connect(self.range_done); self.grips = []
        for i, ln in enumerate(self.region.lines):
            g = C.Grip(self.ch, ln, lambda x, i=i: self.move_edge(i, x), self.range_done, lambda pos: self.near_pt(pos) is not None); g.keep = True; self.grips.append(g)
        # --- the bottom line: how the run goes and what comes out of it, then the buttons
        self.msg = label(t("График обновляется прямо во время расчёта.", "The chart updates during the run."), "muted", True); self.near = label("", "muted", True); self.near.hide(); self.bar = W.QProgressBar(); self.bar.setTextVisible(False); self.bar.setFixedHeight(6); self.bar.setMaximumWidth(420); self.bar.hide(); fw = W.QWidget(); fv = W.QVBoxLayout(fw); fv.setContentsMargins(0, 0, 0, 0); fv.setSpacing(3); fv.addStretch(1); [fv.addWidget(x) for x in (self.msg, self.near, self.bar)]; fv.addStretch(1)
        self.go = button(t("Рассчитать", "Run"), self.start); self.b_up = button(t("Загрузить в miniDSP", "Upload to miniDSP"), self.upload); self.b_next = button(t("Дальше: проверка", "Next: verification"), lambda: app.show_page("fb") if self.p.mlp_id() in self.p.opt_inputs()[0] else app.show_step("mic"))
        self.b_back = button(t("Вернуть", "Roll back"), self.rollback, tip=t("Убрать фильтры, задержки и инверсию. Выровненные уровни сабов останутся.", "Remove filters, delays and inversion. The matched sub levels stay.")); self.foot(self.b_back, self.go, self.b_up, self.b_next, hint=fw)
        self.hs = W.QSplitter(); self.hs.setHandleWidth(8); self.hs.setChildrenCollapsible(False); self.hs.addWidget(box); self.mid = W.QHBoxLayout(); self.mid.setSpacing(20); self.mid.addWidget(self.hs, 1); v.addLayout(self.mid, 1); self.ed = ManualEdit(self); self.ed.hide(); self.hs.addWidget(self.ed); self.hs.setStretchFactor(0, 1); self.hs.setStretchFactor(1, 1); self.filling = None; self.seen = None; self.setCentralWidget(c)
        self.d_set = self.dock(t("Все настройки", "All settings"), self.form(), Qt.DockWidgetArea.LeftDockWidgetArea, scroll=True, shown=False); self.bottom()
        QtGui.QShortcut(QtGui.QKeySequence(QtGui.QKeySequence.StandardKey.Undo), self, lambda: self.undo_pt() if self.ed.isHidden() else self.ed.undo(), context=Qt.ShortcutContext.WidgetWithChildrenShortcut); QtGui.QShortcut(QtGui.QKeySequence("Ctrl+Shift+Z"), self, lambda: self.ed.isHidden() or self.ed.redo(), context=Qt.ShortcutContext.WidgetWithChildrenShortcut); self.done.connect(self.finished); self.prog.connect(self.progress); self.snap.connect(self.live); self.fail.connect(self.failed); self.stg.connect(self.staged)

    # ---- form
    def form(self):
        """Every setting has one field. The fields stand in groups: all of them in the panel, one at a time under the words of the sentence."""
        self.g = Groups(self); self.f = {}; hz, db = t(" Гц", " Hz"), t(" дБ", " dB")

        def group(key, title):
            w = W.QWidget(); v = W.QVBoxLayout(w); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(8); self.g.add(key, title, w); return v
        g = group("goal", t("Цель расчёта", "Goal")); self.mode = B.Combo(); [self.mode.addItem(n, k) for k, n in modes()]; self.mode.activated.connect(lambda _i: self.edited()); g.addWidget(self.mode)
        self.wbox = W.QWidget(); wg = W.QGridLayout(self.wbox); wg.setContentsMargins(0, 0, 0, 0)
        for i, (k, n) in enumerate((("w_flat", t("Ровность на главном месте", "Flatness at the main seat")), ("w_stsv", t("Разброс между местами", "Seat-to-seat spread")), ("w_eff", t("Гашение сабов", "Sub cancellation")), ("w_delay", t("Штраф за задержку", "Delay penalty")))):
            wg.addWidget(label(n, "muted"), i, 0); x = self.f[k] = num(0, 0, 3, 1, w=74); wg.addWidget(x, i, 1)
        g.addWidget(self.wbox)
        self.zone = check(t("Оптимизировать зону", "Optimize the zone"), fn=lambda _=0: self.edited(), tip=t("Ровность и одинаковость считаются по всем точкам, включая дополнительные с карты зоны («Анализ»). Экспериментально.", "Flatness and evenness are scored over all positions, including the extra ones from the zone map (Analysis). Experimental.")); g.addWidget(self.zone)
        g = group("range", t("Диапазон", "Range")); self.lo, self.hi = num(20, 5, 100, 0, hz), num(120, 40, 400, 0, hz); self.f["f_lo"], self.f["f_hi"] = self.lo, self.hi; g.addLayout(row(self.lo, label("–"), self.hi, None)); g.addWidget(label(t("Границы можно тянуть на графике за ручки внизу.", "Drag the edges by the handles at the bottom of the chart."), "muted", True))
        g = group("aim", t("Целевая кривая", "Target curve"))
        self.target = combo([t("Ровная", "Flat"), "House curve", t("Из файла…", "From a file…"), t("Своя, по точкам", "Own, by points")], fn=self.pick_target, tip=t("Если потом будет работать коррекция комнаты в ресивере, оставьте ровную, а подъём баса задайте там.", "If room correction on your AVR runs afterwards, keep it flat and set the bass boost there.")); g.addWidget(self.target); self.t_other = button(t("Выбрать другой файл", "Choose another file"), self.load_target); g.addWidget(self.t_other)
        self.hbox = W.QWidget(); x = self.f["house_db"] = num(8, 0, 15, 1, db); y = self.f["house_corner"] = num(60, 30, 150, 0, hz); hr = row(label(t("подъём", "boost"), "muted"), x, label(t("центр", "center"), "muted"), y); self.hbox.setLayout(hr); g.addWidget(self.hbox)
        self.b_own = button(t("Сделать своей", "Make it my own"), self.make_own, tip=t("Превратить эту кривую в точки, которые можно двигать. Исходная останется как была.", "Turn this curve into points you can move. The original stays as it was.")); g.addWidget(self.b_own); self.pbox = W.QWidget(); pv = W.QVBoxLayout(self.pbox); pv.setContentsMargins(0, 0, 0, 0); pv.setSpacing(6)
        self.pt = W.QTableWidget(0, 2); self.pt.setHorizontalHeaderLabels([t("Гц", "Hz"), t("дБ", "dB")]); self.pt.verticalHeader().hide(); self.pt.setFixedHeight(168); self.pt.horizontalHeader().setSectionResizeMode(W.QHeaderView.ResizeMode.Stretch); self.pt.setSelectionBehavior(W.QAbstractItemView.SelectionBehavior.SelectRows); self.pt.itemChanged.connect(self.cell_pt); QtGui.QShortcut(QtGui.QKeySequence(QtGui.QKeySequence.StandardKey.Delete), self.pt, lambda: self.del_pt(self.pt.currentRow()), context=Qt.ShortcutContext.WidgetShortcut); pv.addWidget(self.pt)
        pv.addLayout(row(button("+", lambda: self.add_pt(), tip=t("Добавить точку", "Add a point")), button("−", lambda: self.del_pt(self.pt.currentRow()), tip=t("Удалить выбранную точку", "Delete the selected point")), button(t("Отменить", "Undo"), self.undo_pt, tip="Ctrl+Z"), button(t("Сохранить", "Save"), self.save_pts, tip=t("В текстовый файл: его можно загрузить в другой проект или в REW", "To a text file you can load in another project or in REW")), None, spacing=5)); pv.addWidget(label(t("На графике: щелчок по линии добавляет точку, тянуть — двигать, удалить — через правый щелчок. Shift — без шага 0,5 дБ.", "On the chart: click the line to add a point, drag to move, right-click for a menu to delete. Shift turns off the 0.5 dB step."), "muted", True)); g.addWidget(self.pbox)
        self.tol_on = check(t("Показывать допуск ±", "Show tolerance ±"), fn=lambda _=0: self.edited(), tip=t("Полоса вокруг целевой кривой: что считать нормой", "A band around the target curve: what counts as fine")); x = self.f["tol_db"] = num(3, 0.5, 12, 1, db, 0.5); g.addLayout(row(self.tol_on, None, x))
        self.tol_h = check(t("Удерживать в допуске", "Keep within tolerance"), fn=lambda _=0: self.edited(), tip=t("Главное — не выходить из полосы, а внутри неё ровность почти не важна. Фильтры получаются мягче, больше сил идёт на одинаковость мест.", "What matters is staying inside the band; flatness inside it hardly counts. Filters get gentler and more effort goes into making the seats alike.")); g.addWidget(self.tol_h)
        self.lvl_on = check(t("Целевой уровень на MLP", "Target level at MLP"), fn=lambda _=0: self.edited(), tip=t("Можно задать на графике: правый щелчок на нужной высоте или ручка на линии цели", "Can be set on the chart: right-click at the height you want or drag the handle on the target line")); x = self.f["level_db"] = num(75, -120, 130, 1, db, 0.5); g.addLayout(row(self.lvl_on, None, x))
        x = self.f["level_boost_max"] = num(0, 0, 6, 1, db, 0.5); self.lb = W.QWidget(); lr = row(label(t("Поднимать не больше", "Raise by at most"), "muted"), None, x); lr.setContentsMargins(0, 0, 0, 0); self.lb.setLayout(lr); g.addWidget(self.lb)
        g = group("what", t("Что можно менять", "What may change")); gr = W.QGridLayout(); self.sw = {}
        for i, (a, n) in enumerate((("use_delay", t("Задержка", "Delay")), ("use_polarity", t("Полярность", "Polarity")), ("use_allpass", "All-pass"), ("use_peq", "PEQ"), ("use_gain", "Gain"))):
            q = self.sw[a] = check(n, fn=lambda _=0: self.edited()); gr.addWidget(q, i // 2, i % 2)
        g.addLayout(gr); self.cbox = W.QWidget(); x = self.f["n_common"] = num(6, 0, 10, 0, w=74); r = row(label(t("Общих полос PEQ", "Shared PEQ bands"), "muted"), None, x); r.setContentsMargins(0, 0, 0, 0); self.cbox.setLayout(r); self.cbox.setToolTip("<p>" + t("Сабы сводятся своими фильтрами, а общий PEQ потом выравнивает сумму. 0 — не использовать.", "The subs are aligned with their own filters, then the shared PEQ evens out the sum. 0 = not used.") + "</p>"); g.addWidget(self.cbox)
        self.tm = check(t("Не растягивать во времени", "Do not smear in time"), fn=lambda _=0: self.edited(), tip=t("Следить, чтобы бас на главном месте не становился длиннее, и оставлять all-pass, только когда он даёт заметную пользу. Места убранных all-pass достаются PEQ, и поиск проходит ещё раз: расчёт идёт примерно вдвое дольше. Ровность может стать чуть хуже.", "Keep the bass at the main seat from getting longer and use an all-pass only when it clearly helps. The places of the all-pass filters taken out go to the PEQ, and the search runs once more: the run takes about twice as long. Flatness may get slightly worse.")); g.addWidget(self.tm); self.limits(group("limits", t("Пределы сабов", "Sub limits")))
        g = group("search", t("Поиск", "Search")); sg = W.QGridLayout()
        for i, (k, n, a, b_, st, tip) in enumerate((
                ("generations", t("Поколений", "Generations"), 50, 5000, 50, t("Сколько раз варианты смешиваются и отбираются. После поиска идёт точная доводка, поэтому обычно хватает 100–200. Больше — дольше, а лучше почти не становится.", "How many times the candidates are mixed and selected. Fine tuning follows the search, so 100–200 is usually enough. More takes longer and hardly gets better.")),
                ("pop_factor", t("Вариантов на параметр", "Candidates per parameter"), 4, 30, 1, t("Сколько вариантов программа сравнивает одновременно на каждое число, которое подбирает. Больше — поиск шире и дольше. Обычно хватает 8, при большом числе сабов попробуйте 12.", "How many candidates are compared at once for every number being searched. More makes the search wider and slower. 8 is usually enough; with many subs try 12.")),
                ("restarts", t("Перезапусков", "Restarts"), 1, 64, 1, t(f"Сколько раз искать заново с другого начала; остаётся лучший результат. Хотите выжать больше — прибавляйте здесь, а не поколения. Перезапуски считаются одновременно на разных ядрах. У этого компьютера ядер: {cores()}.", f"How many times to search again from a different start; the best result is kept. To squeeze out more, raise this rather than the generations. The restarts run side by side on different cores. Cores in this computer: {cores()}.")),
                ("smoothing", t("Сглаживание, 1/N окт.", "Smoothing, 1/N oct."), 3, 48, 1, t("Насколько подробно видеть кривую. 12 — разумно для баса. Больше: программа гонится за узкими зубцами, которые меняются от сдвига головы. Меньше: пропускает настоящие горбы.", "How finely the curve is seen. 12 is sensible for bass. More makes the program chase narrow ripples that change when you move your head. Less hides real peaks.")))):
            q = label(n, "muted"); q.setToolTip(f"<p>{tip}</p>"); sg.addWidget(q, i, 0); x = self.f[k] = num(a, a, b_, 0, "", st, tip); sg.addWidget(x, i, 1)
        self.ncand = label("", "muted", True); g.addLayout(sg); g.addWidget(self.ncand); self.g.end()
        for k, x in self.f.items():
            x.valueChanged.connect(lambda _v: self.edited())
        self.newp = Popover(self); self.neww = w = W.QWidget(); w.hide(); w.setParent(self); v = W.QVBoxLayout(w); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(9); v.addWidget(label(t("Новый сценарий", "New scenario"), "h")); self.name = W.QLineEdit(); self.name.setPlaceholderText(t("Имя сценария (необязательно)", "Scenario name (optional)")); self.name.returnPressed.connect(lambda: (self.newp.close(), self.start())); v.addWidget(self.name)
        v.addWidget(label(t("Настройки берутся со страницы, прежние сценарии остаются. Без расчёта сохраняются только настройки: посчитает «Проверка».", "The settings come from the page, the other scenarios stay. Without a run only the settings are saved: Verification will compute them."), "muted", True)); v.addLayout(row(button(t("Рассчитать", "Run"), lambda: (self.newp.close(), self.start()), "go"), button(t("Сохранить без расчёта", "Save without running"), lambda: (self.newp.close(), self.save_pending()), tip=t("Сохранить настройки как сценарий: расчёт начнёт «Проверка»", "Save the settings as a scenario; Verification will compute it")), None))
        return self.g

    def resizeEvent(self, e):
        super().resizeEvent(e); self.low(self.height() < 540)

    is_low = 0; tight = False

    def low(self, on):
        """Where the figures stand: 0 above everything; in a low window 1 beside the chart, 2 above the chart only, so that the editor gets the height."""
        k = 0 if not on else 1 if self.ed.isHidden() else 2; v = self.centralWidget().layout()
        if k != self.is_low:
            w = [self.kg.itemAt(i).widget() for i in range(self.kg.count())]; [self.kg.removeWidget(x) for x in w]; (v, self.mid, self.left)[self.is_low].removeWidget(self.figs); self.is_low = k
            for i, x in enumerate(w):
                self.kg.addWidget(x, *(divmod(i, 2) if k == 1 else (0, i))); self.kg.setColumnStretch(i, int(k != 1 or i < 2))
            self.kg.setHorizontalSpacing(6 if k == 2 else 16); self.figs.setMinimumWidth(250 if k == 1 else 0); self.figs.setMaximumWidth(250 if k == 1 else 16777215)
            self.mid.addWidget(self.figs, 0, Qt.AlignmentFlag.AlignTop) if k == 1 else self.left.insertWidget(0, self.figs) if k else v.insertWidget(2, self.figs)
        self.make_room()

    def make_room(self):
        """With the phase chart open a low window has no room for a third one: the filters step aside and come back."""
        x = self.vph.isChecked() and self.height() < 680
        if x != self.tight and self.ed.isHidden():
            self.tight = x; self.d_fl.setVisible(not x and bool(self.app.cfg.flags.get("docks", {}).get(self.name_of(self.d_fl), self.d_fl.usual)))

    def with_phase(self, on):
        """The phase chart takes its share of the height and gives it back."""
        self.draw(); self.make_room()
        if on:
            QtCore.QTimer.singleShot(0, lambda: self.vsp.setSizes([580, 420]))        # after the filters have stepped aside

    def new_scn(self):
        if self.may_edit():
            self.newp.open(self.neww, self.b_new, lambda: (self.neww.setParent(self), self.neww.hide()), 320); self.name.setFocus()

    def open_group(self, key, under):
        """The fields behind a word of the sentence."""
        self.g.open(key, under)

    def say_words(self):
        """The settings of the run as a sentence."""
        s = self.p.settings; many_ = lambda x, a: (", ".join(x[:-1]) + a + x[-1]) if len(x) > 1 else "".join(x)
        goal = {"complex": t("ровным на главном месте и похожим на соседних", "flat at the main seat and alike at the others"), "mlp": t("ровным только на главном месте", "flat at the main seat only"), "stsv": t("одинаковым на всех местах", "the same at every seat"), "phase": t("ровным одной фазой и задержками", "flat with phase and delays only"), "spl": t("как можно громче", "as loud as possible"), "custom": t("по своим весам", "by my own weights")}.get(s.mode, s.mode)
        if s.use_zone:
            goal += t(", во всей зоне", ", over the whole zone")
        aim = {"flat": t("ровная", "flat"), "house": f"house curve +{s.house_db:g}", "file": s.target_name or t("из файла", "from a file"), "points": t("своя", "my own")}.get(s.target, s.target) + (f", ±{s.tol_db:g} " + t("дБ", "dB") if s.tol_show or s.tol_hold else "") + (t(f", уровень {s.level_db:g}", f", level {s.level_db:g}") if s.use_level else "")
        free = s.mode != "phase"; w = [n for k, n in (("use_delay", t("задержку", "delay")), ("use_polarity", t("полярность", "polarity")), ("use_allpass", "all-pass"), ("use_peq", "PEQ"), ("use_gain", "gain")) if getattr(s, k) and (free or k not in ("use_peq", "use_gain"))]; what = many_(w, t(" и ", " and ")) or t("ничего", "nothing"); cons = self.p.cons_list(); up = {c.max_boost for c in cons}; low = {c.subsonic_hz for c in cons}
        lim = (t(f"до {max(up):g} дБ", f"up to {max(up):g} dB") if len(up) == 1 else t("свой у каждого саба", "different for each sub")) + ("" if low == {0} or not low else t(f", сабсоник {max(low):g} Гц", f", subsonic {max(low):g} Hz") if len(low) == 1 else t(", сабсоник", ", subsonic")); g = many(int(s.generations), "поколение", "поколения", "поколений") if B.LANG != "en" else many(int(s.generations), "generation", "generations"); r = int(s.restarts)
        self.words.put(t("Сделать бас", "Make the bass"), ("goal", goal), t("от", "from"), ("range", t(f"{s.f_lo:g} до {s.f_hi:g} Гц", f"{s.f_lo:g} to {s.f_hi:g} Hz")), t(", цель", ", target"), ("aim", aim), t(". Менять", ". Change"), ("what", what), t(", подъём", ", boost"), ("limits", lim), t(". Поиск:", ". Search:"), ("search", g + (f" × {r}" if r > 1 else "")), ".")

    def limits(self, g):
        """Limits of one sub at a time: the panel is too narrow for a table."""
        self.lim = W.QWidget(); v = W.QVBoxLayout(self.lim); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(6); self.lsub = combo([], fn=self.fill_cons); self.lsub.setAccessibleName(t("Саб", "Sub")); v.addWidget(self.lsub); q = W.QGridLayout(); q.setVerticalSpacing(5); v.addLayout(q); self.cf = {}; self.cl = {}
        for i, (k, n, a, b, dec, st, zero, _sw) in enumerate(CONS):
            x = self.cf[k] = num(max(a, 0), a, b, dec, "", st, w=84); x.setSpecialValueText(t(*zero) if zero else ""); x.valueChanged.connect(lambda val, k=k: self.cons_edit(k, val)); self.cl[k] = label(t(*n), "muted"); q.addWidget(self.cl[k], i, 0); q.addWidget(x, i, 1)
        self.lall = button(t("Применить ко всем сабам", "Apply to all subs"), self.cons_all, tip=t("Поставить всем сабам такие же пределы. Linkwitz transform остаётся у каждого свой.", "Give all subs the same limits. Each keeps its own Linkwitz transform.")); v.addWidget(self.lall); g.addWidget(self.lim)

    def bottom(self):
        self.sc = table([t("Сценарий", "Scenario"), t("Цель", "Goal"), t("Ровность, дБ", "Flatness, dB"), t("Разброс, дБ", "Spread, dB")]); self.sc.setSelectionMode(W.QAbstractItemView.SelectionMode.SingleSelection)
        st = W.QHeaderView.ResizeMode.Stretch; self.sc.horizontalHeader().setSectionResizeMode(st); self.sc.itemSelectionChanged.connect(self.pick); self.sc.cellDoubleClicked.connect(lambda _r, c: self.rename() if c == 0 else None); self.sc.itemChanged.connect(self.renamed); self.sc.setToolTip("<p>" + t("Двойной щелчок по имени или F2 — переименовать, Delete — удалить", "Double-click the name or press F2 to rename, Delete to delete") + "</p>")
        for q, fn in ((QtGui.QKeySequence.StandardKey.Delete, self.delete), (Qt.Key.Key_F2, self.rename)):
            QtGui.QShortcut(QtGui.QKeySequence(q), self.sc, fn, context=Qt.ShortcutContext.WidgetShortcut)
        w = W.QWidget(); l1 = W.QVBoxLayout(w); l1.setContentsMargins(10, 6, 10, 10); l1.addWidget(self.sc); l1.addLayout(row(button(t("Переименовать", "Rename"), self.rename), button(t("Удалить", "Delete"), self.delete), None))
        ar = Qt.DockWidgetArea.BottomDockWidgetArea; d1 = self.d_sc = self.dock(t("Сценарии", "Scenarios"), w, ar, shown=False)
        self.fl = table([t("Саб", "Sub"), t("Фильтр", "Filter"), t("Частота", "Frequency"), "Gain", "Q"]); self.fl.horizontalHeader().setSectionResizeMode(st)
        self.fch = Chart(t("дБ", "dB"), t("дБ", "dB"), key="filters"); self.fch.on_change = lambda: self.filters(self.now_params()); self.fch.params = lambda _f, _y: self.filter_offers(); self.fst = W.QStackedWidget(); self.fst.setMinimumWidth(330); self.fst.setMinimumHeight(96); self.fst.addWidget(self.fl); self.fst.addWidget(self.fch); self.fst.setCurrentIndex(0 if self.app.cfg.flags.get("filters_table") else 1); self.fl.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu); self.fl.customContextMenuRequested.connect(self.table_menu); self.fl.setToolTip("<p>" + t("Правый щелчок — график, цвета и правка вручную", "Right-click for the chart, colours and editing by hand") + "</p>")
        w2 = W.QWidget(); l2 = W.QVBoxLayout(w2); l2.setContentsMargins(24, 0, 24, 2); l2.addWidget(self.fst); d2 = self.d_fl = self.dock(t("Фильтры", "Filters"), w2, ar); w2.setObjectName("page"); self.fseg = Segments([("chart", t("График", "Chart")), ("table", t("Таблица", "Table"))], "table" if self.app.cfg.flags.get("filters_table") else "chart"); self.fseg.changed.connect(lambda k: self.show_filters(k == "table")); self.b_hand = button(t("Править вручную", "Edit by hand"), lambda: self.manual(True)); d2.setTitleBarWidget(DockTitle(d2, self.fseg, self.b_hand))
        self.fch.getPlotItem().getAxis("left").setWidth(52); self.fch.setXLink(self.ch); self.ch.beside, self.fch.beside = [self.fch], [self.ch]
        self.setCorner(Qt.Corner.BottomLeftCorner, Qt.DockWidgetArea.LeftDockWidgetArea); self.splitDockWidget(d1, d2, Qt.Orientation.Horizontal); self.resizeDocks([d1, d2], [190, 190], Qt.Orientation.Vertical); self.resizeDocks([d1, d2], [380, 700], Qt.Orientation.Horizontal)

    def fill_form(self):
        s = self.p.settings; self.lock = True
        for k, x in self.f.items():
            x.setValue(float(getattr(s, k)))
        for k, x in self.sw.items():
            x.setChecked(bool(getattr(s, k)))
        self.mode.setCurrentIndex(max(0, self.mode.findData(s.mode))); self.target.setItemText(2, s.target_name if s.target_pts else t("Из файла…", "From a file…")); self.target.setCurrentIndex(TARGETS.index(s.target) if s.target in TARGETS else 0); self.lvl_on.setChecked(bool(s.use_level)); self.tol_on.setChecked(bool(s.tol_show)); self.tol_h.setChecked(bool(s.tol_hold)); self.zone.setChecked(bool(s.use_zone)); self.tm.setChecked(bool(s.use_time)); self.fill_pts(); self.lock = False; self.vis()

    def vis(self):
        s = self.p.settings; self.wbox.setVisible(s.mode in ("custom", "complex")); self.hbox.setVisible(s.target == "house"); self.t_other.setVisible(s.target == "file"); self.pbox.setVisible(s.target == "points"); self.b_own.setVisible(s.target in ("house", "file")); self.cbox.setVisible(bool(s.common)); self.zone.setVisible(any(q.get("extra") for q in self.p.positions) or s.use_zone); self.lb.setVisible(s.use_level); self.f["level_db"].setEnabled(s.use_level)
        for k in ("use_peq", "use_gain"):
            self.sw[k].setEnabled(s.mode != "phase")
        self.vis_cons(); self.count_text(); self.say_words(); self.g.pop.refit()

    def edited(self):
        """Every edit goes to the project at once."""
        if self.lock:
            return
        s = self.p.settings; s.mode = self.mode.currentData(); s.target = TARGETS[self.target.currentIndex()]; s.use_level = self.lvl_on.isChecked(); s.tol_show, s.tol_hold, s.use_zone = self.tol_on.isChecked(), self.tol_h.isChecked(), self.zone.isChecked(); s.use_time = self.tm.isChecked()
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
        """A ready curve: Dirac (.targetcurve, .txt), REW, .frd, .csv."""
        from subopt import target
        B.close_popups(); s = self.p.settings; fn, _ = W.QFileDialog.getOpenFileName(self, t("Целевая кривая", "Target curve"), "", "(*.targetcurve *.txt *.frd *.csv);;(*)")
        if fn:
            try:
                s.target_name, s.target_pts = target.load(fn); s.target = "file"; self.app.touch()
            except (OSError, ValueError) as e:
                trouble.show(self.app, e, "target", fn)
        self.fill_form(); self.draw()

    # ---- own curve by points
    def make_own(self):
        """The points are taken from the curve chosen now."""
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
        """A new set of points; the previous one goes to undo. The height of the line on the screen does not jump."""
        s = self.p.settings
        if keep:
            self.undo = (self.undo + [[list(x) for x in s.target_own or []]])[-50:]
        s.target_own = sorted([round(min(500.0, max(8.0, float(f))), 1), round(min(40.0, max(-40.0, float(d))), 2)] for f, d in q); self.hold = getattr(self, "lv", None); self.app.touch(); self.fill_pts(); self.mark_aim(); self.draw()

    def add_pt(self, f=None):
        q = self.p.settings.target_own or []
        if self.p.settings.target != "points" or len(q) >= 24:
            return
        if f is None:                           # into the middle of the widest gap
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
        B.close_popups(); fn, _ = W.QFileDialog.getSaveFileName(self, t("Сохранить кривую", "Save the curve"), "target.txt", "(*.txt)")
        if fn:
            try:
                target.save(fn if os.path.splitext(fn)[1] else fn + ".txt", self.p.settings.target_own); self.app.say(t("Кривая сохранена.", "Curve saved."))
            except OSError as e:
                trouble.show(self.app, e, "save", fn)

    def drag_pt(self, i, it):
        """A point is being dragged: the line and the band change on the fly, the chart itself is not redrawn."""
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
        """Target line, tolerance band and, for an own curve, its points."""
        s = self.p.settings; ch = self.ch; T = O.target_curve(f, s); k = (f >= self.lo.value() - 1e-6) & (f <= self.hi.value() + 1e-6); k = k if k.sum() > 2 else np.ones(len(f), bool); self.hnd = []
        self.lv = s.level_db if s.use_level else self.hold if self.hold is not None and s.target == "points" else float(np.mean((y - T)[k]))
        if not (s.use_level or s.target != "flat" or s.tol_show):
            return
        first = s.target_pts[0][0] if s.target == "file" and s.target_pts else 0.0; self.tf_, self.tk_ = f, k
        if first > f[0] * 1.02:                 # the curve in the file does not reach here: the line is extended and therefore pale
            g = f <= first; ch.curve(f[g], (T + self.lv)[g], t("Цель, продолжена", "Target, extended"), B.WARN, 1.4, True, 0.35, key="target", legend=False); g = f >= first; self.tl_ = ch.curve(f[g], (T + self.lv)[g], t("Цель", "Target"), B.WARN, 1.4, True, key="target")
        else:
            self.tl_ = ch.curve(f, T + self.lv, t("Цель", "Target"), B.WARN, 1.4 if s.target != "points" else 2.0, s.target != "points", z=6 if s.target == "points" else 0, key="target")
        self.tb_ = ch.band(f[k], (T + self.lv - s.tol_db)[k], (T + self.lv + s.tol_db)[k], B.WARN) if s.tol_show else None
        if s.target == "points":
            for i, (a, d) in enumerate(s.target_own or []):
                it = pg.TargetItem(pos=(math.log10(a), self.lv + d), size=11, symbol="o", pen=pg.mkPen(B.WARN, width=2), hoverPen=pg.mkPen(B.FG, width=2), brush=pg.mkBrush(B.PANEL), hoverBrush=pg.mkBrush(B.WARN), movable=not self.busy()); it.setZValue(30); it.sigPositionChanged.connect(lambda x, i=i: self.drag_pt(i, x)); it.sigPositionChangeFinished.connect(lambda _x: self.drop_pt()); ch.addItem(it, ignoreBounds=True); self.hnd.append(it)
        if s.use_level:                         # handle of the target level: up and down only
            x = self.hi.value() / 1.06; it = self.lh = pg.TargetItem(pos=(math.log10(x), self.lv + float(np.interp(x, f, T))), size=13, symbol="d", pen=pg.mkPen(B.WARN, width=2), hoverPen=pg.mkPen(B.FG, width=2), brush=pg.mkBrush(B.WARN), hoverBrush=pg.mkBrush(B.WARN), movable=not self.busy()); it.setZValue(31); it.setCursor(Qt.CursorShape.SizeVerCursor); it.home = it.pos(); it.sigPositionChanged.connect(self.drag_level); it.sigPositionChangeFinished.connect(self.drop_level); ch.addItem(it, ignoreBounds=True)

    def drag_level(self, it):
        """The target line goes up and down with its handle; nothing is computed until it is released."""
        d = it.pos().y() - it.home.y(); it.blockSignals(True); it.setPos(it.home.x(), it.pos().y()); it.blockSignals(False); self.tl_.setPos(0, d)
        if self.tb_ is not None:
            [e.setPos(0, d) for e in self.tb_.ends]; self.tb_.setPos(0, d)

    def drop_level(self, it):
        v = round(self.p.settings.level_db + it.pos().y() - it.home.y(), 1); QtCore.QTimer.singleShot(0, lambda: self.set_level(v))

    def set_level(self, v):
        """The target level: one setting, whether it is typed in the field or set on the chart."""
        if self.busy():
            return
        v = round(min(max(float(v), self.f["level_db"].minimum()), self.f["level_db"].maximum()), 1); self.lock = True; self.f["level_db"].setValue(v); self.lvl_on.setChecked(True); self.lock = False; self.ch.keep = True; self.edited(); self.ch.keep = False
        self.msg.setText(t(f"Целевой уровень {v:.1f} дБ. Запустите расчёт.", f"Target level {v:.1f} dB. Run the optimization."))

    def near_pt(self, pos):
        """Number of the point under the cursor."""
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
        """The edge is dragged by its handle: within the limits of the fields and no closer than 20 % to the other edge."""
        lo, hi = self.lo.value(), self.hi.value(); f = 10 ** x; f = min(max(f, self.lo.minimum()), self.lo.maximum(), hi / 1.2) if i == 0 else max(min(f, self.hi.maximum()), self.hi.minimum(), lo * 1.2); self.region.lines[i].setPos(math.log10(max(1.0, f)))

    def range_done(self):
        """The edge was released: target line, tolerance and figures are computed for the new range."""
        if not self.lock and not self.busy():
            QtCore.QTimer.singleShot(0, lambda: None if self.busy() else (self.mark_aim(), self.draw()))

    def phase_kind(self, k):
        self.app.cfg.flags["phase_view"] = k; self.app.cfg.save(); self.draw()

    def draw_phase(self, i, n, f, pid, name, parts, h0, h1, prm, cons):
        """Phase at one position: the sum, each sub or the difference between subs. Dashed: before the filters."""
        ph = self.ph; k = self.phk.value; one = n == 1; sub = self.p.subs; tag = "" if one else f" · {name}"; before = t("До", "Before"); pair = [("", h0, h1)] if k == "sum" else []

        def line(nm, h, col, w=1.6, dash=False, alpha=1.0, ok=None, key=None):
            x, y = B.wrap_phase(f, h)
            if ok is None:
                return ph.curve(x, y, nm, col, w, dash, alpha, key=key)
            m = np.interp(x, f, ok.astype(float)) > 0.5; ph.curve(x, np.where(m, y, np.nan), nm, col, w, dash, alpha, key=key); ph.curve(x, np.where(m, np.nan, y), nm + t(" · не важно", " · minor"), col, 1.1, dash, alpha * 0.28, key=key)
        if k == "sum":
            if one and prm is not None:
                line(before, h0, B.MUTED, 1.1, True, 0.8, key="before")
            return line(t("Фаза", "Phase") + tag, h1, B.MAIN if one else B.seat_color(i), key="after" if one else f"pos:{pid}")
        raw = [dsp.interp_fine(m.freq, m.H, f) for m in parts]; now = [h * O.sub_filter(prm[j], cons[j], f) for j, h in enumerate(raw)] if prm is not None else raw
        if k == "sub":
            if i:                                  # seats and subs at once would be a mess: the main seat only
                return
            for j, s in enumerate(sub):
                if prm is not None:
                    line(f"{s['name']} · {before.lower()}", raw[j], B.sub_color(self.p, j), 1.0, True, 0.5, key=f"sub:{s['id']}")
                line(s["name"], now[j], B.sub_color(self.p, j), key=f"sub:{s['id']}")
            return
        r = min(max(0, self.pref.currentIndex()), len(sub) - 1)
        for j, s in enumerate(sub):
            if j == r:
                continue
            col = B.seat_color(i) if not one else B.sub_color(self.p, j) if len(sub) > 2 else B.MAIN; key = f"diff:{j}" if one else f"pos:{pid}"; nm = f"{s['name']} − {sub[r]['name']}{tag}"
            if one and prm is not None:
                line(f"{nm} · {before.lower()}", raw[j] * np.conj(raw[r]), B.MUTED if len(sub) < 3 else col, 1.0, True, 0.6, key=key)
            q = 20 * np.log10((np.abs(now[j]) + 1e-12) / (np.abs(now[r]) + 1e-12)); line(nm, now[j] * np.conj(now[r]), col, 2.0, ok=np.abs(q) < 10, key=key)

    def phase_frame(self):
        """Prepare the lower chart for the chosen view."""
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
        """With an own curve: a click on the line adds a point, a click on a point selects it. The rest is in the menu."""
        vb = self.ch.getPlotItem().vb
        if self.p.settings.target == "points" and self.hnd and not self.busy() and not e.double() and e.button() == Qt.MouseButton.LeftButton and not e.modifiers() & Qt.KeyboardModifier.ShiftModifier and vb.sceneBoundingRect().contains(e.scenePos()):
            i = self.near_pt(e.scenePos()); q = vb.mapSceneToView(e.scenePos()); f = 10 ** q.x()
            if i is not None:
                return self.pt.selectRow(i)
            y = vb.mapViewToScene(QtCore.QPointF(q.x(), float(O.target_curve(np.array([f]), self.p.settings)[0]) + self.lv)).y()
            if abs(y - e.scenePos().y()) < 12:
                return QtCore.QTimer.singleShot(0, lambda: self.add_pt(f))

    def offers(self, f, y):
        """The page's own part of the menu. Everything here goes to the same settings as the fields on the left."""
        s = self.p.settings; free = not self.busy(); d = t(" дБ", " dB"); st = self.ch.st; out = []; hz = t("Гц", "Hz")
        if f is not None and y is not None:
            i = self.near_pt(self.ch.getPlotItem().vb.mapViewToScene(QtCore.QPointF(math.log10(f), y))) if s.target == "points" else None
            if i is not None:
                out.append(param("del_pt", t(f"Удалить точку цели {s.target_own[i][0]:g} {hz}", f"Delete the target point at {s.target_own[i][0]:g} {hz}"), "do", set=lambda: self.del_pt(i), group="here", enabled=free))
            elif s.target == "points":
                out.append(param("add_pt", t(f"Точка цели на {f:.0f} {hz}", f"Target point at {f:.0f} {hz}"), "do", set=lambda: self.add_pt(f), group="here", enabled=free))
            out.append(param("level_here", t(f"Целевой уровень здесь: {y:.1f} дБ", f"Target level here: {y:.1f} dB"), "do", set=lambda: self.set_level(y), group="here", enabled=free))
            if not self.ed.isHidden() and self.ed.may():
                n = self.ed.seg.btn[str(self.ed.k)].text(); out.append(param("peq_here", t(f"Добавить PEQ на {f:.0f} {hz}: {n}", f"Add a PEQ at {f:.0f} {hz}: {n}"), "do", set=lambda: self.ed.add("peq", f), group="here"))

        def look(k, v):
            st[k] = v; self.ch.again()
        out += [param("where", t("Места", "Positions"), "pick", self.where.value, self.where.set, options=[("mlp", "MLP"), ("all", t("Все места", "All positions"))]), param("subs", t("Сабы отдельно", "Each sub"), "check", self.vsubs.isChecked(), self.vsubs.setChecked), param("phase", t("Фаза", "Phase"), "check", self.vph.isChecked(), self.vph.setChecked)]
        if self.where.value == "all":
            out.append(param("spread", t("Полоса разброса и среднее", "Spread band and mean"), "check", bool(st.get("spread")), lambda v: look("spread", v)))
        else:
            out.append(param("why", t("Причины пиков и провалов", "Causes of peaks and dips"), "check", st.get("why", True), lambda v: look("why", v)))
        out.append(param("tol", t(f"Показывать допуск ±{s.tol_db:g}", f"Show tolerance ±{s.tol_db:g}") + d, "check", bool(s.tol_show), self.tol_on.setChecked))
        return out + [param("use_level", t("Держать целевой уровень", "Keep a target level"), "check", bool(s.use_level), lambda v: self.lvl_on.setChecked(v), group="run", enabled=free), param("level", t("Целевой уровень", "Target level"), "num", s.level_db, self.set_level, group="run", enabled=free, lo=-120, hi=130, dec=1, step=0.5, unit=d),
                      param("hold", t("Удерживать в допуске", "Keep within tolerance"), "check", bool(s.tol_hold), self.tol_h.setChecked, group="run", enabled=free)]

    def explain(self, f):
        """What the subs do to each other at this frequency, at the main seat."""
        x = getattr(self, "at_mlp", None)
        if not x or len(x[1]) < 2 or not x[0][0] <= f <= x[0][-1]:
            return []
        g, H_ = x; v = [complex(np.interp(f, g, h.real), np.interp(f, g, h.imag)) for h in H_]; L = [20 * math.log10(abs(z) + 1e-12) for z in v]; k = int(np.argmax(L)); n = [q["name"] for q in self.p.subs]; d = t("дБ", "dB"); S = 20 * math.log10(abs(sum(v)) + 1e-12); out = []
        if not self.vsubs.isChecked():
            out.append(" · ".join(f"{a} <b>{b:.0f}</b>" for a, b in zip(n, L)) + f" {d}")
        if len(v) == 2:
            a = math.degrees(np.angle(v[1] / v[0])); out.append(t("между сабами ", "between the subs ") + f"<b>{abs(a):.0f}°</b> ({abs(a) / 360 / f * 1000:.1f} " + t("мс", "ms") + ")")
        c = B.GOOD if S > L[k] + 0.5 else B.BAD if S < L[k] - 0.5 else B.MUTED
        out.append(f"<span style='color:{c}'>" + (t(f"вместе громче на {S - L[k]:.1f} дБ, чем один {n[k]}", f"together {S - L[k]:.1f} dB louder than {n[k]} alone") if S > L[k] + 0.5 else t(f"вместе тише на {L[k] - S:.1f} дБ, чем один {n[k]}", f"together {L[k] - S:.1f} dB quieter than {n[k]} alone") if S < L[k] - 0.5 else t(f"вместе так же громко, как один {n[k]}", f"together as loud as {n[k]} alone")) + "</span>"); return out

    def causes(self, f, y, sep):
        """Name the largest peaks and dips at the main seat: do the subs cancel each other there, or is it the room."""
        s = self.p.settings; T = O.target_curve(f, s); k = np.flatnonzero((f >= self.lo.value()) & (f <= self.hi.value()))
        if len(k) < 12:
            return
        d = y - T; d = d - np.median(d[k]); frac = int(s.smoothing); lost = dsp.smooth_db(f, sum(np.abs(h) for h in sep), frac) - dsp.smooth_db(f, sum(sep), frac); found = []
        for i in k[1:-1]:
            near = k[np.abs(np.log2(f[k] / f[i])) < 0.25]; sign = 1 if d[i] >= d[near].max() - 1e-9 else -1 if d[i] <= d[near].min() + 1e-9 else 0
            if not sign:
                continue
            a, b = (d[k[0]:i + 1] * sign, d[i:k[-1] + 1] * sign); high = d[i] * sign; stand = high - max(a.min(), b.min())
            if stand >= 5 and high >= 4 and all(abs(math.log2(f[i] / f[j])) > 0.2 for _v, j, _s in found):
                found.append((high, i, sign))
        for high, i, sign in sorted(found, reverse=True)[:4]:
            cut = len(sep) > 1 and lost[i] > 3; txt = f"{f[i]:.0f} " + t("Гц", "Hz") + " · " + (t(f"сабы гасят друг друга, −{lost[i]:.0f} дБ", f"the subs cancel, −{lost[i]:.0f} dB") if cut and sign < 0 else t("усиливает комната", "the room boosts") if sign > 0 else t("гасит комната", "the room cancels"))
            x = pg.TextItem(("▴ " if sign > 0 else "▾ ") + txt, color=B.BAD if cut and sign < 0 else B.MUTED, anchor=(0.5, 1.15 if sign > 0 else -0.15)); g = QtGui.QFont(self.font().family()); g.setPointSizeF(B.pts(8)); x.setFont(g); x.setPos(math.log10(f[i]), y[i]); x.setZValue(7); self.ch.addItem(x, ignoreBounds=True)

    def lim_sub(self):
        i = self.lsub.currentIndex(); return self.p.subs[i] if 0 <= i < len(self.p.subs) else None

    def fill_cons(self):
        n = [x["name"] for x in self.p.subs]
        if [self.lsub.itemText(i) for i in range(self.lsub.count())] != n:
            i = max(0, self.lsub.currentIndex()); self.lsub.clear(); self.lsub.addItems(n); self.lsub.setCurrentIndex(min(i, len(n) - 1))
        q = self.lim_sub(); old, self.lock = self.lock, True
        if q:
            c = self.p.constraints[q["id"]]
            for k, x in self.cf.items():
                x.setValue(float(getattr(c, k)))
        self.lock = old; self.lsub.setVisible(len(n) > 1); self.lall.setVisible(len(n) > 1); self.vis_cons()

    def vis_cons(self):
        """A limit is dimmed when the setting it belongs to is off."""
        s = self.p.settings; on = lambda sw: s.use_peq or s.use_gain if sw == "level" else sw is None or bool(getattr(s, sw))
        for k, *_n, sw in CONS:
            self.cf[k].setEnabled(on(sw)); self.cl[k].setEnabled(on(sw))

    def cons_edit(self, k, v):
        q = self.lim_sub()
        if self.lock or not q:
            return
        c = self.p.constraints[q["id"]]
        if k in ("gain_min", "gain_max") and not (v <= c.gain_max if k == "gain_min" else v >= c.gain_min) or k.endswith("q_min") and v > getattr(c, k[:-3] + "max") or k.endswith("q_max") and v < getattr(c, k[:-3] + "min"):
            self.app.say(t("«От» не может быть больше «до», оставлено прежнее.", "“From” cannot be above “to”; the previous value is kept.")); return QtCore.QTimer.singleShot(0, self.fill_cons)
        setattr(c, k, int(v) if k in ("n_peq", "n_ap") else round(float(v), 3)); self.app.touch(); self.count_text(); self.say_words(); self.draw()

    def cons_all(self):
        q = self.lim_sub()
        if q:
            c = self.p.constraints[q["id"]]
            for x in self.p.subs:
                [setattr(self.p.constraints[x["id"]], k, getattr(c, k)) for k in self.cf]
            self.app.touch(); self.count_text(); self.say_words(); self.draw(); self.app.say(t(f"Пределы «{q['name']}» теперь у всех сабов.", f"All subs now have the limits of “{q['name']}”."))

    def count_text(self):
        """How many candidates the search will really hold."""
        s = self.p.settings
        try:
            n = O.free_params(self.p.cons_list(), s)
        except (KeyError, ValueError):
            return self.ncand.setText("")
        k = O.candidates(s.pop_factor, n); x = t(f"Параметров: {n}, вариантов в поколении: {k}.", f"Parameters: {n}, candidates in a generation: {k}.")
        if s.pop_factor * n > k:
            x += t(" Это потолок: увеличивать «Вариантов на параметр» бесполезно.", " That is the ceiling: raising “Candidates per parameter” does nothing.")
        self.ncand.setText(x)

    # ---- run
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
        B.close_popups()
        s = self.p.settings
        try:
            if s.f_hi < s.f_lo * 1.5:
                raise ValueError(t("диапазон слишком узкий", "the range is too narrow"))
            H.places(self.app, s); pids, mp = self.p.opt_inputs()
            if not pids:
                raise ValueError(t("нет точки, где замерены все сабы. Проверьте разметку: «Замеры» → «Файлы и кривые».", "no position has all subs measured. Check the labels: Measurements → Files and curves."))
            prob = O.Problem(mp, pids, [x["id"] for x in self.p.subs], self.p.mlp_id(), self.p.cons_list(), s, self.p.pos_weights())
        except Exception as e:                       # noqa: BLE001
            trouble.show(self.app, e, "run"); return
        self.hold = None; self.stop_ev.clear(); self.t0 = self.t1 = time.time(); self.base = prob.baseline(); self.cur = dict(name=self.new_name(), mode=s.mode, mode_title=self.mode.currentText(), settings=asdict(s), constraints={k: asdict(v) for k, v in self.p.constraints.items()})

        def work():
            try:
                self.done.emit(O.run(prob, progress=lambda g, n, v: self.prog.emit(g, n, v), stop=self.stop_ev.is_set, snapshot=lambda *a: self.snap.emit(a), every=5, stage=self.stg.emit))
            except Exception as e:                   # noqa: BLE001
                self.fail.emit(e)
        self.th = threading.Thread(target=work, daemon=True); self.th.start(); self.running()

    def running(self):
        """The run has started or ended."""
        on = self.busy(); self.bar.setVisible(on); self.bar.setValue(0); self.near.setVisible(not on and bool(self.near.text())); self.app.spin(); self.buttons()

    def buttons(self):
        """What can be pressed now and which button is the next step."""
        on = self.busy(); s = self.scn(); auto = H.auto_dsp(self.app); st = self.app.cfg.state.get(self.app.cfg.key()) or {}; there = bool(auto and s and st.get("scenario") == s["name"] and not st.get("edited")); ok = self.p.mlp_id() in self.p.opt_inputs()[0]
        self.go.setText(t("Остановить", "Stop") if on else t("Пересчитать", "Run again") if s else t("Рассчитать", "Run")); self.b_up.setVisible(bool(s) and not on and not there); self.b_next.setVisible(not on and (there or not ok or bool(s) and not auto)); self.b_next.setText(t("Дальше: проверка", "Next: verification") if ok or there else t("Сначала замеры", "Measure first")); self.b_back.setVisible(auto and not on and bool(st.get("scenario"))); self.b_new.setEnabled(not on); self.b_hand.setEnabled(not on)
        self.prime(None if on or not self.ed.isHidden() else self.b_next if not ok and not there else self.go if not s else self.b_next if there else self.b_up)

    def fill_rest(self, fn):
        """Search for what is not locked in the manual editor. The same thread and the same live view as an ordinary run."""
        if self.busy():
            return
        self.hold = None; self.stop_ev.clear(); self.t0 = self.t1 = time.time(); self.base = self.ed.prob.baseline(); self.filling = True

        def work():
            try:
                self.done.emit(fn(progress=lambda g, n, v: self.prog.emit(g, n, v), stop=self.stop_ev.is_set, snapshot=lambda *a: self.snap.emit(a), every=5, stage=self.stg.emit))
            except Exception as e:                   # noqa: BLE001
                self.fail.emit(e)
        self.th = threading.Thread(target=work, daemon=True); self.th.start(); self.running()

    def progress(self, g, n, _v):
        if self.busy():
            self.bar.setRange(0, n); self.bar.setValue(g); left = (time.time() - self.t1) / max(g, 1) * (n - g)
            x = (t("Второй проход: места all-pass отданы PEQ. ", "Second pass: the PEQ has the places of the all-pass filters. ") if self.t1 > self.t0 else "") + t(f"Поколение {g} из {n}.", f"Generation {g} of {n}.")          # the first moments go into starting the copies: no forecast yet
            self.msg.setText(x + t(f" Осталось около {left:.0f} с.", f" About {left:.0f} s left.") if g > n * 0.08 else x)
            self.ed.note.setText(self.msg.text()); self.ed.note.setStyleSheet("")

    def staged(self, k):
        if self.busy() and k == "again":             # the search starts over: so does the forecast
            self.t1 = time.time()
        elif self.busy():
            self.msg.setText(t("Точная доводка…", "Fine tuning…"))

    def live(self, a):
        if self.busy():
            self.preview = a; self.ch.keep = True; self.draw(); self.ch.keep = False; self.filters(a[0])

    def idle(self):
        self.th = None; self.preview = None; self.filling, self.was_filling = None, self.filling; self.go.setEnabled(True); self.running()

    def failed(self, e):
        if self.leaving:
            return
        self.idle(); self.ed.show_all() if not self.ed.isHidden() else None; trouble.show(self.app, e, "run")

    def finished(self, r):
        if self.leaving:                        # the program is being closed: questions are pointless now
            return
        self.idle(); m = r["metrics"]; d = t("дБ", "dB")
        if self.was_filling:
            if r.get("stopped"):
                self.msg.setText(t("Остановлено, фильтры остались прежними.", "Stopped, the filters are as before.")); self.ed.show_all(); return self.refresh()
            self.msg.setText(t(f"Готово за {time.time() - self.t0:.0f} с.", f"Done in {time.time() - self.t0:.0f} s.")); return self.ed.filled(r["params"])
        if r.get("stopped") and not self.app.yes(t(f"Расчёт остановлен. Оставить найденные фильтры? Ровность {m['base_flat']:.1f} → {m['flat']:.1f} дБ.", f"The run was stopped. Keep the filters found so far? Flatness {m['base_flat']:.1f} → {m['flat']:.1f} dB.")):
            self.msg.setText(t("Остановлено, фильтры не сохранены.", "Stopped, filters not kept.")); return self.refresh()
        self.p.scenarios.append(dict(self.cur, params=r["params"], metrics=m, positions=r["positions"], created=H.stamp())); self.p.selected = self.cur["name"]; self.name.clear()
        x = t(f"Готово за {time.time() - self.t0:.0f} с.", f"Done in {time.time() - self.t0:.0f} s."); more = sum(r.get("moved") or ()); sh = m.get("level_short") or 0
        if more:
            x += t(f" Полос PEQ вместо лишних all-pass: {more}.", f" PEQ bands in place of needless all-pass filters: {more}.")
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

    # ---- by hand
    def manual(self, on=True):
        """The editor takes half of the page: the panels step aside and come back afterwards."""
        if on == (not self.ed.isHidden()):
            return
        if on:
            if not self.may_edit():
                return
            if self.p.mlp_id() not in self.p.opt_inputs()[0]:
                return self.app.say(t("Нужны замеры всех сабов на главном месте.", "The main seat needs all subs measured."))
            self.seen = self.saveState(); [x.hide() for x in self.docks]; self.ed.show(); w = max(400, self.width()); self.hs.setSizes([w // 2, w // 2]); self.ed.load()
        else:
            if self.busy():
                self.stop_ev.set()
            self.ed.hide(); self.put_back(self.seen) if self.seen is not None else None
        self.words.setVisible(not on); self.low(self.height() < 540); self.centralWidget().layout().setContentsMargins(24, 14, 24, 12 if on else 0); self.ch.zoomed = False; self.buttons(); self.refresh() if not self.busy() else None

    def by_hand(self, params, model, prob, live):
        """Settings from the editor. The first change makes a copy of the scenario: what the program found stays as it was."""
        s = self.scn(); p = self.p; app = self.app
        if s is None or not s.get("manual"):
            q = copy.deepcopy(s) if s else {}; [q.pop(k, None) for k in ("feedback", "old_level", "near")]; pids = p.opt_inputs()[0]; tail = t(" · вручную", " · by hand")
            s = dict(q, name=self.new_name(s["name"] + tail if s else t("Вручную", "By hand")), mode="manual", mode_title=t("Вручную", "By hand"), positions=pids, created=H.stamp()); p.scenarios.append(s); p.selected = s["name"]; app.say(t(f"Правка идёт в копии: «{s['name']}».", f"The changes go to a copy: “{s['name']}”."))
        s.update(params=params, manual=model, settings=asdict(p.settings), constraints={k: asdict(v) for k, v in p.constraints.items()})
        if prob is not None:
            s["metrics"] = O.evaluate(prob, params, near=not live)
        else:
            s.setdefault("metrics", dict(base_flat=0, flat=0, base_stsv=0, stsv=0, base_eff=0, eff=0, levels=[]))
        st = app.cfg.state.get(app.cfg.key())
        if st and st.get("scenario") == s["name"] and not st.get("edited"):
            st["edited"] = True; app.cfg.save()
        self.ch.keep = True; self.draw(); self.ch.keep = False
        if not live:
            app.touch(); app.stale_all("opt"); self.scenarios(); self.filters(params); self.dsp_state()

    # ---- scenarios
    def scn(self):
        return next((x for x in self.p.scenarios if x["name"] == self.p.selected and not x.get("pending") and len(x["params"]) == len(self.p.subs)), None)

    def pick(self):
        i = self.sc.currentRow()
        if 0 <= i < len(self.p.scenarios) and self.p.scenarios[i]["name"] != self.p.selected:
            self.p.selected = self.p.scenarios[i]["name"]; self.app.picked()

    def pick_name(self, n):
        if n != self.p.selected:
            self.p.selected = n; self.app.picked()

    def scn_menu(self, n, pos):
        """Right click on a scenario: the same as in the list."""
        self.pick_name(n); m = W.QMenu(self); free = not self.busy(); [m.addAction(a, f).setEnabled(free) for a, f in ((t("Переименовать…", "Rename…"), self.rename), (t("Удалить…", "Delete…"), self.delete), (t("Править вручную…", "Edit by hand…"), lambda: self.manual(True)))]; m.addSeparator(); m.addAction(t("Все сценарии списком", "All scenarios as a list"), lambda: self.show_dock(self.d_sc, True)); m.popup(pos)

    def may_edit(self):
        if self.busy() or self.app.job.busy():
            self.app.say(t("Сначала дождитесь конца текущей работы.", "Wait for the current job to finish.")); return False
        return True

    def rename(self):
        """The name is edited right in the list."""
        r = next((i for i, x in enumerate(self.p.scenarios) if x["name"] == self.p.selected), None)
        if r is not None and self.may_edit():
            if self.d_sc.isHidden():
                self.show_dock(self.d_sc, True)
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
        """Where the curve is still outside the tolerance, in words, for the hint."""
        return ", ".join((f"{a:.0f}–{b:.0f}" if b > a * 1.03 else f"{a:.0f}") + " " + t("Гц", "Hz") + f" {d:+.0f} " + t("дБ", "dB") for a, b, d in self.out[:4]) + ("…" if len(self.out) > 4 else "")

    def aim_changed(self, x):
        """The scenario was computed for a different target curve."""
        f = O.OptSettings.__dataclass_fields__; st = x.get("settings") or {}
        if not st or x.get("pending") or x.get("mains"):
            return False
        g = dsp.log_grid(self.p.settings.f_lo, self.p.settings.f_hi, 6); d = O.target_curve(g, O.OptSettings(**{a: b for a, b in st.items() if a in f})) - O.target_curve(g, self.p.settings); return bool(np.abs(d - d.mean()).max() > 0.4)

    def mark_aim(self):
        """Update the "other target" marks without touching the rest."""
        for r, x in enumerate(self.p.scenarios):
            it = self.sc.item(r, 1)
            if it:
                it.setText(self.aim_text(x))

    def aim_text(self, x):
        return (t("С колонками", "With speakers") if x.get("mains") else tr(x.get("mode_title", ""))) + (t(" · другая цель", " · other target") if self.aim_changed(x) else "")

    def refresh(self):
        self.hold = None; self.fill_form(); self.fill_cons(); self.scenarios()
        if not self.ed.isHidden() and not self.busy():
            if self.p.mlp_id() in self.p.opt_inputs()[0]:
                self.ed.load()
            else:
                self.ed.hide(); self.put_back(self.seen)
        self.filters(self.now_params()); self.draw(); self.dsp_state()

    def now_params(self):
        """What is on the charts now: a step of the running search or the chosen scenario."""
        s = self.scn(); return self.preview[0] if self.preview else s["params"] if s else None

    def scenarios(self):
        """The list of scenarios."""
        self.sc.blockSignals(True); rows = []
        for x in self.p.scenarios:
            m = x.get("metrics") or {}; f = lambda k: f"{m['base_' + k]:.1f} → {m[k]:.1f}" if k in m and "base_" + k in m and not x.get("pending") else "—"
            rows.append((x["name"], self.aim_text(x), f("flat"), f("stsv")))
        fill(self.sc, rows)
        for r, x in enumerate(self.p.scenarios):
            if x["name"] == self.p.selected:
                self.sc.selectRow(r)
        self.sc.blockSignals(False); d = t("дБ", "dB"); self.chips.put([(x["name"], f"{x['metrics']['flat']:.1f} {d}" if "flat" in (x.get("metrics") or {}) and not x.get("pending") else "", f"{x['name']} · {self.aim_text(x)} · {r[2]}") for x, r in zip(self.p.scenarios, rows)], self.p.selected)

    # ---- miniDSP
    def dsp_words(self):
        """The equalizer: (True under control, None by hand, False not ready), its name, what is in it in short, the same in full."""
        app = self.app; pr = app.cfg.hw["preset"]; name = H.dsp_name()
        if H.own_eq(self.p):
            d = device.active(self.p.settings); return None, d["name"], t("вводится вручную", "typed in by hand"), t("Свой эквалайзер: ", "Own equalizer: ") + tr(device.describe(d))
        if not H.auto_dsp(app):
            return False, name, t("нет доступа", "no access") if H.APO or not app.cfg.hw["enabled"] else t("вручную, файлами", "by hand, with files"), t("Equalizer APO: включите доступ и укажите его папку config в «Настройках».", "Equalizer APO: allow access and set its config folder in Settings.") if H.APO else t("miniDSP вручную: сохраните файлы и загрузите их в программе miniDSP.", "Manual miniDSP: save the files and load them in the miniDSP app.")
        st = app.cfg.state.get(app.cfg.key()); x = "Equalizer APO: " if H.APO else t(f"Пресет {pr}: ", f"Preset {pr}: "); sh = "" if H.APO else t(f"пресет {pr}, ", f"preset {pr}, ")
        if not st:
            x += t("программа туда ещё не писала", "not written by the program yet"); sh += t("ещё не записан", "not written yet")
        elif st.get("scenario"):
            ed = t(", с тех пор изменён", ", changed since then") if st.get("edited") else ""; x += t(f"загружен «{st['scenario']}», {st['time']}", f"“{st['scenario']}” uploaded {st['time']}") + ed; sh += st["scenario"] + (" *" if ed else "")
        else:
            x += t(f"без фильтров, {st['time']}", f"no filters, {st['time']}"); sh += t("без фильтров", "no filters")
        z = [f"{q['name']} {self.p.trim[q['id']]:+.1f}" for q in self.p.subs if self.p.trim.get(q["id"])]; return True if st else None, name, sh, x + (t("  ·  выровненный gain: ", "  ·  matched gain: ") + ", ".join(z) + t(" дБ", " dB") if z else "")

    def dsp_state(self):
        app = self.app; own = H.own_eq(self.p); auto = H.auto_dsp(app); s = self.scn(); free = not app.job.busy(); self.b_up.setEnabled(bool(s) and free); self.b_back.setEnabled(free and auto)
        self.b_up.setText(t("Настройки для ввода", "Settings to type in") if own else t("Загрузить в ", "Upload to ") + H.dsp_name() if auto else t("Указать папку", "Set the folder") if H.APO else t("Файлы для miniDSP", "Files for miniDSP")); self.buttons(); app.chip_state()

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
            ins = H.shared_inputs(app); txt += t(f"\n\nОбщий PEQ запишется на вход {', '.join(str(i + 1) for i in ins)}, прежние фильтры там сотрутся.", f"\n\nThe shared PEQ goes to input {', '.join(str(i + 1) for i in ins)}; old filters there are erased.") if ins else "" if H.APO else t("\n\nОбщий PEQ сейчас выключен в «Настройках», поэтому он разложится по выходам.", "\n\nThe shared PEQ is off in Settings, so it will be spread over the outputs.")
        if s.get("manual"):
            x = self.ed.over(s["params"]); txt += "\n\n" + "\n".join(a for _b, a in x) if x else ""
        if self.p.room():
            txt += t(f"\n\nВ gain вошёл запас {self.p.room():.1f} дБ под Linkwitz transform.", f"\n\nThe gain includes {self.p.room():.1f} dB of headroom for the Linkwitz transform.")
        if s.get("old_level"):
            txt += t("\n\nСценарий посчитан до выравнивания уровней, лучше пересчитать.", "\n\nThis scenario was computed before level matching; better run it again.")
        if not z:
            b = B.front(W.QMessageBox(self)); b.setWindowTitle(B.APP); b.setText(txt + t("\n\nУровни сабов ещё не выравнивались через программу. Она не знает, какой gain стоит сейчас, и заменит его.", "\n\nThe sub levels have not been matched by the program. It does not know the current gain and will replace it."))
            r = W.QMessageBox.ButtonRole; b1 = b.addButton(t("Сначала выровнять", "Match levels first"), r.AcceptRole); b2 = b.addButton(t("Всё равно загрузить", "Upload anyway"), r.DestructiveRole); b.addButton(t("Отмена", "Cancel"), r.RejectRole); b.setDefaultButton(b1); b.exec()
            if b.clickedButton() is b1:
                return app.show_page("levels")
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

    # ---- view
    def filter_offers(self):
        """Menu of the filters, the same on the chart and on the table."""
        tab = self.fst.currentIndex() == 0; return [param("hand", t("Править вручную…", "Edit by hand…"), "do", set=lambda: self.manual(True), group="here", enabled=not self.busy()), param("table", t("Показать графиком", "Show as a chart") if tab else t("Показать таблицей", "Show as a table"), "do", set=lambda: self.show_filters(not tab), group="here")]

    def show_filters(self, tab):
        k = "table" if tab else "chart"; self.fst.setCurrentIndex(0 if tab else 1)
        if self.fseg.value != k:
            self.fseg.set(k)            # comes back here through the signal
        self.app.cfg.flags["filters_table"] = bool(tab); self.app.cfg.save()

    def table_menu(self, pos):
        m = W.QMenu(self.fl); [self.fch.add_param(m, q) for q in self.filter_offers()]; names = self.fch.names()
        if names:
            m.addSeparator(); self.fch.colour_menu(m, names)
        self.fl.last_menu = m; m.popup(self.fl.viewport().mapToGlobal(pos))

    def filters(self, prm):
        rows = []; hz, d = t("Гц", "Hz"), t("дБ", "dB"); cons = self.p.cons_list(); f = dsp.log_grid(10, 250, 48); self.fch.reset(); com = O.common_of(prm or [])
        eq = lambda n, q: [(n, "All-pass", f"{a:.1f} {hz}", "", f"{b:.2f}") for a, b in q["allpass"]] + [(n, "PEQ", f"{a:.1f} {hz}", f"{b:+.1f} {d}", f"{e:.2f}") for a, b, e in sorted(q["peq"]) if abs(b) > 0.05]
        if com:
            rows += eq(t("Общие", "Shared"), com); self.fch.curve(f, 20 * np.log10(np.abs(O.eq_resp(com, f)) + 1e-6), t("Общий PEQ", "Shared PEQ"), B.WARN, 1.6, True, key="common")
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
            self.fch.curve(f, 20 * np.log10(np.abs(O.sub_filter(dict(q, delay_ms=0.0), c, f)) + 1e-6), n, B.sub_color(self.p, i), 2.2, key=f"sub:{s['id']}")
        fill(self.fl, rows); low = min([0.0] + [float(np.min(y[(ff >= self.span()[0]) & (ff <= self.span()[1])])) for _n, ff, y, _c in self.fch.lines if len(y) == len(ff)]); low = max(-40.0, min(-12.0, low - 2)); look = {x["name"]: B.sub_color(self.p, j) for j, x in enumerate(self.p.subs)}
        for k, x in enumerate(rows):
            self.fl.item(k, 0).setIcon(Chart.icon(look.get(x[0], self.fch.colour("common", B.WARN))))
        a, b = self.span(); z = [10 ** x for x in self.ch.getPlotItem().vb.viewRange()[0]] if self.ch.zoomed else (a, b); top = 12 if any(c.lt for c in cons) else 6
        vb = self.ch.getPlotItem().vb; vb.blockLink(True); self.fch.view(*z, low, top); vb.blockLink(False); self.fch.home = (math.log10(a), math.log10(b), *self.fch.home[2:])      # the filters follow the main chart, not the other way round: while hidden they keep an old width, and the main chart would be cut to it

    def span(self):
        """Frequencies on both charts: the range of the run with some space around it."""
        ms = [m for m in self.p.measurements if m.pos == self.p.mlp_id() and str(m.source).startswith("sub:") and not m.excluded]; end = min([250.0] + [float(m.freq[-1]) for m in ms]); return max(10, 0.8 * self.lo.value()), min(200, end) if self.hi.value() <= 180 else end

    def near_text(self, m):
        """Does the result survive a small move of the microphone or of the head."""
        q = m.get("near"); self.near.setVisible(bool(q) and not self.busy()); self.near.setText("") if not q else None
        if q:
            bad = q[0] - m["flat"] > 0.6 or q[1] - m["flat"] > 1.0; self.near.setText(t(f"Если микрофон сдвинется на 5–10 см: ровность {m['flat']:.1f} → {q[0]:.1f} дБ, в худшем случае {q[1]:.1f}.", f"If the microphone moves by 5–10 cm: flatness {m['flat']:.1f} → {q[0]:.1f} dB, {q[1]:.1f} at worst.") + (t(" Результат держится на мелочах, лучше ограничить фильтры.", " The result hangs on small details; better limit the filters.") if bad else "")); self.near.setStyleSheet(f"color: {B.WARN};" if bad else "")

    def draw(self):
        ch = self.ch; ch.reset(); self.ph.reset(); self.pbx.setVisible(self.vph.isChecked()); self.phase_frame(); [g.allow(not self.busy()) for g in self.grips]; self.region.setMovable(not self.busy()); p = self.p; pids, mp = p.opt_inputs(); mlp = p.mlp_id(); cons = p.cons_list(); s = self.scn(); prm = self.preview[0] if self.preview else (s["params"] if s else None)
        if mlp not in pids:
            self.title.setText(t("Нет замеров всех сабов на главном месте", "The main seat needs all subs measured")); [x.setText("—") for x in self.kpi.values()]; return
        self.title.setText(t("Идёт расчёт", "Running") if self.preview else (s["name"] if s else t("Пока без фильтров", "No filters yet"))); show = [mlp] + [x for x in pids if x != mlp] if self.where.value == "all" else [mlp]; ys = []; see = []; frac = ch.smooth = int(p.settings.smoothing); seats = []
        for i, pid in enumerate(show):              # f, ys: the points and the smoothing of the run, for the figures; g, see: what the chart shows, with more points
            parts = [mp[(pid, x["id"])] for x in p.subs]; f = dsp.log_grid(max(10, max(m.freq[0] for m in parts)), min(250, min(m.freq[-1] for m in parts)), 48); name = p.pos(pid)["name"]; one = len(show) == 1; col = B.seat_color(i); key = f"pos:{pid}"; lev = lambda h: dsp.smooth_db(f, h, frac)
            h0 = O.predict(parts, None, cons, f, with_hp=False); y0 = lev(h0); ys.append(y0); g = dsp.log_grid(f[0], f[-1], FINE); fine = [dsp.interp_fine(m.freq, m.H, g) for m in parts]; h0 = sum(fine)
            if one or prm is None:
                v = ch.level(g, h0); see.append(v); ch.curve(g, v, t("До", "Before") + ("" if one else f" · {name}"), B.MUTED if one else col, 1.8, dash=one, key="before" if one else key)
            h1 = h0
            if prm is not None:
                h1 = O.predict(parts, prm, cons, f); ys.append(lev(h1)); fine = [h * O.sub_filter(prm[j], cons[j], g) for j, h in enumerate(fine)]; h1 = sum(fine); v = ch.level(g, h1); see.append(v); ch.curve(g, v, t("После", "After") + ("" if one else f" · {name}"), B.MAIN if one else col, 3.0 if i == 0 else 2.2, z=5 if i == 0 else 3, key="after" if one else key)
            seats.append((g, see[-1]))
            if self.vph.isChecked():
                self.draw_phase(i, len(show), g, pid, name, parts, h0, h1, prm, cons)
            if i == 0:
                f0_, g0_ = f, g; raw = [dsp.interp_complex(m.freq, m.H, f) for m in parts]; sep = [h * (O.sub_filter(prm[j], cons[j], f) if prm is not None else 1) for j, h in enumerate(raw)]; self.at_mlp = (f, sep)
                if self.vsubs.isChecked():
                    for j, h in enumerate(fine):    # beside the seats the subs get another line and say where they were measured
                        ch.curve(g, ch.level(g, h), p.subs[j]["name"] + ("" if one else f" · {name}"), B.sub_color(p, j), 1.4 if one else 1.3, False if one else "dot", 0.8, key=f"sub:{p.subs[j]['id']}")
                k = (f >= self.lo.value()) & (f <= self.hi.value()); k = k if k.any() else slice(None)
                loss = lambda q: float(np.max((dsp.smooth_db(f, sum(np.abs(h) for h in q), 12) - dsp.smooth_db(f, sum(q), 12))[k])); l0, l1 = loss(raw), loss(sep)
        if len(seats) > 1 and ch.st.get("spread"):
            g = g0_[(g0_ >= max(x[0] for x, _y in seats)) & (g0_ <= min(x[-1] for x, _y in seats))]; A = np.array([np.interp(g, x, v) for x, v in seats]); ch.band(g, A.min(0), A.max(0), B.ACC, 0.16); ch.curve(g, 10 * np.log10(np.mean(10 ** (A / 10), 0)), t("Среднее по местам", "Mean of the seats"), B.ACC, 2.0, True, z=6, key="mean")
        if len(show) == 1 and ch.st.get("why", True):
            self.causes(f0_, np.interp(f0_, g0_, see[-1]), sep)
        a = np.concatenate(see); st = p.settings
        self.draw_target(f0_, ys[min(1, len(ys) - 1)] if prm is not None else ys[0]); p0, _o = O.in_band(f0_, ys[0], st); p1, self.out = O.in_band(f0_, ys[min(1, len(ys) - 1)], st) if prm is not None else (p0, _o)
        self.kpi["band"].setText(figure(f"{100 * p1:.0f}", "%", f"{100 * p0:.0f}", None if p1 >= p0 - 0.005 else B.BAD) if prm is not None else figure(f"{100 * p0:.0f}", "%")); self.kpi["band"].setToolTip((t("Вне допуска: ", "Outside the tolerance: ") + self.off_band()) if self.out else t("Вся кривая в допуске.", "The whole curve is within the tolerance."))
        ch.addItem(self.region); self.put_region(); ch.view(*self.span(), max(np.percentile(a, 2) - 6, a.max() - 45), a.max() + 4)
        self.ph.home = (*ch.home[:2], -200, 200); self.ph.setYRange(-200, 200, padding=0); d = t(" дБ", " dB"); m = s["metrics"] if s and not self.preview else {}
        self.near_text(m)
        arrow = lambda x, y: figure(f"{y:.1f}", d, f"{x:.1f}", None if y <= x + 0.05 else B.BAD); one = lambda y: figure(f"{y:.1f}", d)
        single = len(pids) == 1
        if self.preview or m:
            b0 = (self.base["flat"], self.base["stsv"]) if self.preview and self.base else (m.get("base_flat"), m.get("base_stsv")); now = (self.preview[2], self.preview[3]) if self.preview else (m["flat"], m["stsv"])
            for key, x, y in zip(("flat", "stsv"), b0, now):
                self.kpi[key].setText(arrow(x, y) if x is not None else one(y))
            self.kpi["loss"].setText(arrow(l0, l1))
        else:
            try:
                b = O.Problem(mp, pids, [x["id"] for x in p.subs], mlp, cons, p.settings, p.pos_weights()).baseline(); self.kpi["flat"].setText(one(b["flat"])); self.kpi["stsv"].setText(one(b["stsv"]))
            except Exception:                        # noqa: BLE001 — the figures must not get in the way of the chart
                self.kpi["flat"].setText("—"); self.kpi["stsv"].setText("—")
            self.kpi["loss"].setText(one(l0))
        if single:
            self.kpi["stsv"].setText("—")
