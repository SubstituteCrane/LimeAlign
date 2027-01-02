"""Measuring with the microphone: the plan of the room, a cell for every sub at every seat, and the near-field profile of the subs."""
from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets as W
from PySide6.QtCore import Qt

from subopt import dsp, measure as M, profile as PF
from subopt.i18n import tr
from . import base as B, hw as H
from .chart import FINE, Chart
from .live import MicStrip
from .base import t, label, button, row, check, combo, frame, Segments, DockPage, clear_layout, LogBox
from .icons import pix
from .physics import ask
from .room import RoomPlan


class Cell(W.QFrame):
    """One sub at one seat: a small curve, when it was measured and a button to measure it. A click shows the large chart."""
    measure = QtCore.Signal(); opened = QtCore.Signal()

    def __init__(self, name, f, y, span, color, note, can, here):
        super().__init__(); self.f, self.y, self.span, self.color, self.note, self.here = f, y, span, color, note, here; self.setMinimumSize(118, 84); self.setMaximumHeight(210); self.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Expanding); self.setCursor(Qt.CursorShape.PointingHandCursor); self.setToolTip(name + (f" · {note}" if note else "")); self.b = None
        if can is not None:
            self.b = button(t("Замерить", "Measure") if y is None else "↻", self.measure.emit, tip=t("Замерить: ", "Measure: ") + name if y is None else t("Замерить ещё раз: ", "Measure again: ") + name); self.b.setAccessibleName(t("Замерить: ", "Measure: ") + name); self.b.setParent(self); self.b.setEnabled(can)
            if y is not None:
                self.b.setObjectName("quiet"); self.b.setFixedWidth(34)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.b is not None:
            s = self.b.sizeHint(); w = min(s.width() if self.y is None else 34, self.width() - 8); self.b.setGeometry((self.width() - w) // 2 if self.y is None else self.width() - w - 3, (self.height() - s.height()) // 2 if self.y is None else self.height() - s.height() - 1, w, s.height())

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.opened.emit()

    def paintEvent(self, _e):
        p = QtGui.QPainter(self); p.setRenderHint(p.RenderHint.Antialiasing); C = QtGui.QColor; w, h = self.width(), self.height(); pen = QtGui.QPen(C(B.HOVER if self.here else B.LINE), 1)
        if self.y is None:
            pen.setStyle(Qt.PenStyle.DashLine)
        p.setPen(pen); p.setBrush(Qt.BrushStyle.NoBrush if self.y is None else C(B.PANEL)); p.drawRoundedRect(QtCore.QRectF(0.5, 0.5, w - 1, h - 1), 7, 7)
        if self.y is None:
            return
        r = QtCore.QRectF(8, 10, w - 16, h - 40); p.setPen(QtGui.QPen(C(B.LINE), 1)); lo, hi = self.span; a, b = np.log10(10), np.log10(200)
        for i in range(4):
            y = r.top() + r.height() * i / 3; p.drawLine(QtCore.QPointF(r.left(), y), QtCore.QPointF(r.right(), y))
        x = r.left() + (np.log10(self.f) - a) / (b - a) * r.width(); y = r.bottom() - (np.clip(self.y, lo, hi) - lo) / (hi - lo) * r.height(); path = QtGui.QPolygonF([QtCore.QPointF(float(u), float(v)) for u, v in zip(x, y)]); p.setPen(QtGui.QPen(C(self.color), 1.8)); p.drawPolyline(path)
        p.drawPixmap(QtCore.QPointF(9, h - 20), pix("check", B.GOOD, 12, 1.8)); f = self.font(); f.setPointSizeF(B.pts(8.5)); p.setFont(f); p.setPen(C(B.MUTED)); p.drawText(QtCore.QRectF(26, h - 24, w - 64, 20), Qt.AlignmentFlag.AlignVCenter, p.fontMetrics().elidedText(self.note, Qt.TextElideMode.ElideRight, w - 64)); p.end()


class MicPage(DockPage):
    def __init__(self, app):
        super().__init__(app); self.last = None; self.kept = {}
        c = W.QWidget(); c.setObjectName("page"); v = W.QVBoxLayout(c); v.setContentsMargins(24, 16, 24, 8); v.setSpacing(10)
        self.kind = Segments([("meas", t("С мест", "At the seats")), ("near", t("Профиль сабов", "Sub profile")), ("files", t("Файлы и кривые", "Files and curves"))], "meas"); self.kind.changed.connect(self.elsewhere); v.addLayout(self.head(t("Замеры", "Measurements"), self.kind, ask(app, "measure")))
        self.off, o = frame(); o.addLayout(row(label(t("Доступ к микрофону и miniDSP выключен.", "Microphone and miniDSP access is off.")), None, button(t("Открыть «Настройки»", "Open Settings"), lambda: app.show_page("hw")))); v.addWidget(self.off)
        self.near, n = frame(None, (0, 0, 0, 0), True); v.addWidget(self.near); self.nf = W.QGridLayout(); self.nf.setHorizontalSpacing(8); n.addLayout(self.nf); body = W.QHBoxLayout(); body.setSpacing(24); v.addLayout(body, 1)
        # --- on the left: where the microphone stands and what it hears
        self.meas = W.QWidget(); m = W.QVBoxLayout(self.meas); m.setContentsMargins(0, 0, 0, 0); m.setSpacing(8); body.addWidget(self.meas, 2); self.plan = RoomPlan(); self.plan.setMinimumHeight(130); self.plan.picked.connect(self.seat); m.addWidget(self.plan, 1); self.pos = combo([]); self.pos.setMinimumWidth(110); self.pos.currentIndexChanged.connect(lambda _i: self.moved())
        m.addLayout(row(label(t("Микрофон стоит:", "Microphone at:"), "muted"), self.pos, None, button(t("Новая точка", "New position"), self.new_pos))); self.strip = MicStrip(app); self.strip.setMaximumHeight(130); m.addWidget(self.strip)
        self.b_lev = button(t("Проверить уровень", "Check level"), self.level, tip=t("Короткий шум на уровне свипа: хватает ли громкости и нет ли перегруза", "A short noise at sweep level: is it loud enough, is there overload")); self.b_noise = button(t("Замер шума", "Measure noise"), self.noise, tip=t("Замер тишины: насколько сабы громче фона", "Records silence: how far the subs are above the background")); m.addLayout(row(self.b_lev, self.b_noise, None))
        # --- on the right: a cell for every measurement, or the large chart
        right = W.QVBoxLayout(); right.setSpacing(6); body.addLayout(right, 3); self.res = label("", None, True); self.look_ = Segments([("grid", t("Все замеры", "All measurements")), ("chart", t("Кривые места", "Curves of the seat"))], "chart" if app.cfg.flags.get("mic_chart") else "grid"); self.look_.changed.connect(self.show_as); r = row(self.res, self.look_); r.setStretch(0, 1); right.addLayout(r)
        self.sc = W.QScrollArea(); self.sc.setWidgetResizable(True); self.sc.setFrameShape(W.QFrame.Shape.NoFrame); self.sc.setStyleSheet(f"QScrollArea {{ background: {B.BG}; }}"); gw = W.QWidget(); gw.setObjectName("page"); self.grid = W.QGridLayout(gw); self.grid.setContentsMargins(0, 0, 4, 0); self.grid.setSpacing(8); self.sc.setWidget(gw); right.addWidget(self.sc, 1)
        self.ch = Chart(t("дБ", "dB"), t("дБ", "dB"), key="mic", smooth=12); self.ch.on_change = self.draw; right.addWidget(self.ch, 1); self.setCentralWidget(c)
        w = W.QWidget(); l1 = W.QVBoxLayout(w); l1.setContentsMargins(10, 6, 10, 10); self.log = LogBox(); l1.addWidget(self.log); self.d_log = self.dock(t("Журнал", "Log"), w, Qt.DockWidgetArea.BottomDockWidgetArea, shown=False)
        self.resizeDocks([self.d_log], [130], Qt.Orientation.Vertical); app.job.logged.connect(self.log.add)
        self.b_log = button(t("Журнал", "Log"), lambda: self.show_dock(self.d_log)); self.b_add = button(t("Добавить файлы", "Add files"), lambda: app.pages["meas"].add(), tip=t("Готовые замеры из REW: Measurement as text, с фазой и без сглаживания", "Ready measurements from REW: Measurement as text, with phase and no smoothing")); self.b_tour = button(t("Обойти все точки", "Go through all positions"), self.tour, tip=t("Программа ведёт по точкам: сначала побочные, главное место последним", "The program guides you: side positions first, the main seat last"))
        self.b_go = button("", self.go_on); self.b_next = button(t("Дальше: расчёт", "Next: the run"), lambda: app.show_page("opt")); self.foot(self.b_log, self.b_add, self.b_tour, self.b_go, self.b_next)

    def elsewhere(self, k):
        """Files and their curves are a page of their own."""
        if k == "files":
            k = "near" if not self.near.isHidden() else "meas"; self.kind.set(k); return self.app.show_page("meas")
        self.refresh()

    def show_as(self, k):
        self.app.cfg.flags["mic_chart"] = k == "chart"; self.app.cfg.save(); self.shown()

    def shown(self):
        """The cells or the large chart. The profile has the chart only."""
        near = self.kind.value == "near"; g = not near and self.look_.value == "grid"; self.sc.setVisible(g); self.ch.setVisible(not g); self.look_.setVisible(not near)

    def seat(self, _kind, i):
        ids = [q["id"] for q in self.p.positions]
        if i in ids:
            self.pos.setCurrentIndex(ids.index(i))

    def done_at(self, a, b):
        return self.p.find(a, f"sub:{b}") is not None

    def left_at(self, pid):
        """Subs not measured at this seat yet."""
        return [s for s in self.p.subs if not self.done_at(pid, s["id"])]

    def next_seat(self):
        """The next seat to go to: the side ones first, the main one last."""
        p = self.p; mlp = p.mlp_id(); q = [x["id"] for x in p.positions if x["id"] != mlp] + [mlp]; return next((i for i in q if i and self.left_at(i)), None)

    def go_on(self):
        """The main button: measure here, or point to the next seat."""
        k, x = self.todo
        if k == "seat":
            self.seat("seat", x)
        elif k == "all":
            self.sequence([x])
        elif k == "one":
            self.one(f"sub:{x}", x)

    def buttons(self):
        p = self.p
        if not p.positions or not self.pos.count():
            return
        free = not self.app.job.busy(); on = bool(self.app.cfg.hw["enabled"]); auto = H.auto_dsp(self.app); near = self.kind.value == "near"; q = p.positions[max(0, min(self.pos.currentIndex(), len(p.positions) - 1))]; left = self.left_at(q["id"]); nx = self.next_seat(); n, full = p.done_of(); ready = bool(full) and n == full; name = lambda i: p.pos(i)["name"]
        if left or nx is None or nx == q["id"]:
            self.todo = ("all", q["id"]) if auto else ("one", (left or p.subs)[0]["id"]) if p.subs else ("", None); self.b_go.setText((t("Замерить ", "Measure ") if left else t("Перемерить ", "Measure again: ")) + (q["name"] if auto or not p.subs else (left or p.subs)[0]["name"]))
        else:
            self.todo = ("seat", nx); self.b_go.setText(t("Перейти: ", "Go to: ") + name(nx))
        self.b_go.setVisible(on and not near); self.b_tour.setVisible(auto and len(p.positions) > 1 and not near); [x.setEnabled(free) for x in (self.b_go, self.b_tour, self.b_next, self.b_lev, self.b_noise)]; self.b_add.setVisible(not near); self.b_lev.setVisible(on); self.b_noise.setVisible(on)
        self.prime(self.b_next if ready or near and full and p.mlp_id() in p.opt_inputs()[0] else self.b_go if on and not near else self.b_add if not near else None)
        k = len(p.subs); one = p.subs[0]["name"] if p.subs else ""; sec = float(self.app.cfg.hw["sweep"]["length_s"]) + float(self.app.cfg.hw["sweep"]["lead_s"]) + float(self.app.cfg.hw["sweep"]["tail_s"]) + 4
        self.foot_hint.setText(t("Из ближнего поля программа узнаёт настройку порта и ставит безопасные пределы.", "The near field shows the port tuning, and safe limits are set from it.") if near else t(f"Замерено {n} из {full}. Можно считать.", f"{n} of {full} measured. Ready to run.") if ready else t("Нет доступа к микрофону: можно открыть готовые замеры REW.", "No access to the microphone: open ready REW measurements.") if not on else
                          (t(f"Сабы по очереди и потом все вместе, около {(k + 1) * sec:.0f} секунд. Лишние программа выключит сама.", f"The subs in turn, then all together, about {(k + 1) * sec:.0f} seconds. The program mutes the rest.") if k > 1 else t(f"{one}, около {sec:.0f} секунд.", f"{one}, about {sec:.0f} seconds.")) if auto else t("Перед каждым замером программа попросит оставить включённым один саб.", "Before every measurement the program asks you to leave one sub on."))

    # ---- cells
    def curve_of(self, m):
        k = id(m); n = self.ch.st.get("smooth", 12); x = self.kept.get(k)
        if x is None or x[0] is not m or x[1] != n:
            f = dsp.log_grid(max(10, m.freq[0]), min(200, m.freq[-1]), 96); x = self.kept[k] = (m, n, f, self.ch.level(f, dsp.interp_fine(m.freq, m.H, f)))
        return x[2], x[3]

    def cells(self):
        """A table: seats down, subs across."""
        clear_layout(self.grid); p = self.p; on = bool(self.app.cfg.hw["enabled"]); free = not self.app.job.busy(); cur = p.positions[max(0, self.pos.currentIndex())]["id"] if p.positions else None; src = [(f"sub:{s['id']}", s["id"], s["name"], self.ch.colour(f"sub:{s['id']}", B.sub_color(p, i))) for i, s in enumerate(p.subs)] + ([("sum", None, t("Все вместе", "All together"), B.MUTED)] if len(p.subs) > 1 else []); have = {(q["id"], a): p.find(q["id"], a) for q in p.positions for a, *_x in src}
        ys = [self.curve_of(m)[1] for m in have.values() if m is not None]; alive = {id(m) for m in have.values() if m is not None}; self.kept = {k: x for k, x in self.kept.items() if k in alive}; z = np.concatenate(ys) if ys else np.array([50.0, 100.0]); span = (max(np.percentile(z, 2) - 3, z.max() - 60), z.max() + 3)
        for c, (_a, _i, n, col) in enumerate(src, 1):
            x = label(f"<span style='color:{col}'>●</span> {n}"); x.setMinimumWidth(20); self.grid.addWidget(x, 0, c); self.grid.setColumnStretch(c, 1)
        for c in range(len(src) + 1, self.grid.columnCount()):
            self.grid.setColumnStretch(c, 0)
        side = [q for q in p.positions if q["id"] != p.mlp_id()]
        for r, q in enumerate(side + [q for q in p.positions if q["id"] == p.mlp_id()], 1):
            left = len(self.left_at(q["id"])); s = ", ".join(x for x in (t("главное", "main seat") if q["id"] == p.mlp_id() else t("дополнительная", "extra") if q.get("extra") else "", t("микрофон здесь", "microphone here") if q["id"] == cur else "", t("готово", "done") if not left else "") if x); h = label(f"<b>{q['name']}</b><br><span style='color:{B.MUTED}'>{s}</span>", None, True); h.setFixedWidth(84); h.setAlignment(Qt.AlignmentFlag.AlignTop); h.setCursor(Qt.CursorShape.PointingHandCursor); h.mousePressEvent = lambda _e, i=q["id"]: self.seat("seat", i); self.grid.addWidget(h, r, 0)
            for c, (a, i, n, col) in enumerate(src, 1):
                m = have[(q["id"], a)]; f, y = self.curve_of(m) if m is not None else (None, None); w = Cell(f"{n}, {q['name']}", f, y, span, col, (m.meta.get("time") or t("из файла", "from a file")) if m is not None else "", free if on else None, q["id"] == cur); w.measure.connect(lambda a=a, i=i, k=q["id"]: self.at(k, a, i)); w.opened.connect(lambda k=q["id"]: (self.seat("seat", k), self.look_.set("chart"), self.show_as("chart"))); self.grid.addWidget(w, r, c)
        [self.grid.setRowStretch(r, 100 if 0 < r <= len(p.positions) else 0) for r in range(max(self.grid.rowCount(), len(p.positions) + 1) + 1)]; self.grid.setRowStretch(len(p.positions) + 1, 1)

    def at(self, pid, source, sid):
        """Measure one cell. Another seat than the microphone stands at: ask first."""
        cur = self.pid(); n = self.p.pos(pid)["name"]
        if pid != cur and (not self.app.need_hw() or not self.app.yes(t(f"Микрофон уже на месте «{n}»?", f"Is the microphone already at “{n}”?"))):
            return
        self.seat("seat", pid); self.one(source, sid)

    def pid(self):
        if not self.p.positions:
            self.p.add_position(); self.app.changed()
        i = self.pos.currentIndex(); return self.p.positions[max(0, min(i, len(self.p.positions) - 1))]["id"]

    def moved(self):
        """Another position is chosen: its curves, and whether it takes part in the run."""
        self.draw(); self.state(); self.look(); self.buttons()

    def look(self):
        """The plan and the cells follow the chosen seat."""
        p = self.p; cur = p.positions[max(0, min(self.pos.currentIndex(), len(p.positions) - 1))]["id"] if p.positions else None; self.plan.put(p, cur, self.done_at); self.cells(); side = [i for i in (self.next_seat(),) if i and i != p.mlp_id()]; many_ = len(p.positions) > 1
        self.say_sub(t("Микрофон в 2 см от центра диффузора, потом у края порта. По провалу у диффузора программа найдёт настройку порта и поставит безопасные пределы.", "Microphone 2 cm from the cone center, then at the port edge. The program finds the port tuning from the cone dip and sets safe limits.") if self.kind.value == "near" else "" if not many_ else t("Главное место меряйте последним и больше не трогайте микрофон: там же пройдёт проверка.", "Measure the main seat last and leave the microphone there: the verification needs the same place.") if side or cur != p.mlp_id() else t("Поставьте микрофон на главное место и больше не трогайте: там же пройдёт проверка.", "Put the microphone at the main seat and leave it there: the verification needs the same place."))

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
        p = self.p; on = self.app.cfg.hw["enabled"]; near = self.kind.value == "near"
        self.off.setVisible(not on); self.meas.setVisible(not near); self.near.setVisible(near); self.strip.setVisible(bool(on)); i = self.pos.currentIndex(); self.pos.blockSignals(True); self.pos.clear(); self.pos.addItems([self.app.pos_title(q["id"]) for q in p.positions])
        ids = [q["id"] for q in p.positions]; self.pos.setCurrentIndex(i if 0 <= i < len(ids) else (ids.index(p.mlp_id()) if p.mlp_id() in ids else 0)); self.pos.blockSignals(False)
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
            self.nf.addWidget(label(x, "muted"), r, 4); b = button(t("В пределы", "Apply to limits"), lambda s=s: self.apply(s)); b.setEnabled(bool(pr.get("fb")) and not sealed); self.nf.addWidget(b, r, 5); b.setVisible(not sealed); b = button("Linkwitz transform", lambda s=s: self.linkwitz(s), tip=t("Продлить бас закрытого саба вниз", "Extend a sealed sub lower") if sealed else t("Только для закрытого саба. Отметьте «Закрытый» у саба на шаге «Подготовка».", "Only for a sealed sub. Tick Sealed at the sub on Preparation.")); b.setEnabled(sealed); self.nf.addWidget(b, r, 6); self.nf.setColumnStretch(4, 1)
        self.shown(); self.draw(); self.look(); self.buttons(); self.state()          # the verdict of a new measurement is written over this line later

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
            f = dsp.log_grid(max(10, m.freq[0]), min(300, m.freq[-1]), FINE); ys.append(ch.response(f, dsp.interp_fine(m.freq, m.H, f), name, col, 1.3 if d and self.kind.value != "near" else 2.2, d, 0.7 if d and self.kind.value != "near" else 1.0, key=key))
        if ys:
            a = np.concatenate(ys); ch.view(10, 200, max(np.percentile(a, 2) - 4, a.max() - 70), a.max() + 4)
