"""Window “Where to put the subs”: measure one sub at several places and let the program compare the combinations."""
from __future__ import annotations

import copy
import threading
import zlib

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets as W
from PySide6.QtCore import Qt

from subopt import places as Q
from subopt.i18n import tr
from . import base as B, hw as H
from .base import t, label, button, row, num, check, combo, frame, fill


def made_up(m, place, pid):
    """The simulator has no room: every place gets its own invented response, always the same one."""
    r = np.random.default_rng(zlib.crc32(f"{place}/{pid}".encode())); c = np.random.default_rng(zlib.crc32(place.encode())); f = m.freq; k = np.arange(0, 9, 0.3); x = np.log2(np.maximum(f, 1.0))
    m.H = m.H * 10 ** ((np.interp(x, k, c.normal(0, 3.5, 30)) + np.interp(x, k, r.normal(0, 1.5, 30))) / 20) * np.exp(-2j * np.pi * f * (c.uniform(0, 0.006) + r.uniform(0, 0.001))); return m


class PlacesWindow(W.QDialog):
    done = QtCore.Signal(object); prog = QtCore.Signal(int, int, bool); fail = QtCore.Signal(str)

    def __init__(self, app):
        super().__init__(app); self.app = app; self.th = None; self.ev = threading.Event(); self.res = []; self.lock = False; self.shown = None; self.setObjectName("page"); self.setWindowTitle(t("Куда поставить сабы", "Where to put the subs")); self.resize(940, 720); v = W.QVBoxLayout(self); v.setContentsMargins(14, 12, 14, 12); v.setSpacing(8)
        v.addWidget(label(t("Поставьте саб на первое возможное место и замерьте, потом переставьте на следующее. Программа сложит замеры во всех сочетаниях и покажет, где сабам лучше стоять. Микрофон каждый раз возвращайте точно в ту же точку, громкость не меняйте.",
                            "Put a sub at the first possible place and measure, then move it to the next one. The program adds the measurements up in every combination and shows where the subs work best. Return the microphone to exactly the same spot each time and do not change the volume."), "muted", True))
        f, a = frame(t("1. Замеры", "1. Measurements")); v.addWidget(f, 3)
        self.same = check(t("Сабы одинаковые: хватит замерить один", "The subs are identical: measuring one is enough"), True, self.edit); self.n = num(2, 1, 4, 0, w=64); self.n.valueChanged.connect(lambda _v: self.edit()); self.nl = label(t("Сколько сабов поставить", "How many subs to place"), "muted"); self.sub = combo([], fn=self.edit); self.sl = label(t("Мерим сабом", "Measuring with"), "muted")
        a.addLayout(row(self.same, None, self.nl, self.n)); self.tab = W.QTableWidget(); self.tab.verticalHeader().hide(); self.tab.setAlternatingRowColors(True); self.tab.setShowGrid(False); self.tab.setSelectionBehavior(W.QAbstractItemView.SelectionBehavior.SelectRows); self.tab.setSelectionMode(W.QAbstractItemView.SelectionMode.SingleSelection); self.tab.itemChanged.connect(self.renamed); self.tab.itemSelectionChanged.connect(self.buttons); a.addWidget(self.tab, 1)
        self.b_go = button(t("Замерить на этом месте", "Measure at this place"), self.measure, "go"); self.b_del = button(t("Убрать место", "Remove the place"), self.remove); self.b_add = button(t("Добавить место", "Add a place"), self.add); self.b_file = button(t("Из файлов REW…", "From REW files…"), self.files, tip=t("Имена вида PLACE1-POS1.txt: номер места и номер точки прослушивания. Для разных сабов PLACE1-POS1-SUB2.txt.", "Names like PLACE1-POS1.txt: the number of the place and of the seat. For different subs PLACE1-POS1-SUB2.txt."))
        a.addLayout(row(self.b_go, self.sl, self.sub, None, self.b_add, self.b_del, self.b_file)); self.hint = label("", "muted", True); a.addWidget(self.hint)
        f, a = frame(t("2. Лучшие сочетания", "2. The best combinations")); v.addWidget(f, 4); self.b_run = button(t("Найти лучшие", "Find the best"), self.run, "go"); self.bar = W.QProgressBar(); self.bar.setTextVisible(False); self.bar.setFixedHeight(6); self.msg = label("", "muted", True); a.addLayout(row(self.b_run, self.msg)); a.itemAt(a.count() - 1).layout().setStretch(1, 1); a.addWidget(self.bar)
        d = t("дБ", "dB"); self.out = B.table([t("Где стоят сабы", "Where the subs stand"), t("Ровность, ", "Flatness, ") + d, t("Разброс, ", "Spread, ") + d, t("Гашение, ", "Cancellation, ") + d, t("Запас внизу, ", "Output at the bottom, ") + d]); self.out.setSelectionMode(W.QAbstractItemView.SelectionMode.SingleSelection); h = self.out.horizontalHeader(); h.setSectionResizeMode(W.QHeaderView.ResizeMode.ResizeToContents); h.setSectionResizeMode(0, W.QHeaderView.ResizeMode.Stretch); self.out.itemSelectionChanged.connect(self.buttons); a.addWidget(self.out, 1)
        self.b_take = button(t("Взять это сочетание", "Take this combination"), self.take, "go"); a.addLayout(row(label(t("Ровность, разброс и гашение — после фильтров, меньше лучше. Запас внизу — насколько тише самого громкого варианта. Это прогноз: поставив сабы, замерьте их заново.", "Flatness, spread and cancellation are after the filters, lower is better. Output at the bottom is relative to the loudest option. This is a prediction: once the subs are in place, measure them again."), "muted", True), self.b_take)); a.itemAt(a.count() - 1).layout().setStretch(0, 1)
        v.addLayout(row(None, button(t("Закрыть", "Close"), self.close))); self.done.connect(self.finished_); self.prog.connect(self.progress); self.fail.connect(self.failed); app.job.busy_changed.connect(lambda _b: self.buttons()); self.refresh()
        for x in self.findChildren(W.QPushButton):      # Enter in the table must not press a button
            x.setAutoDefault(False)

    # ---- data
    @property
    def p(self):
        return self.app.project

    @property
    def q(self):
        p = self.p
        if p.places is None:
            p.places = Q.empty(2)
        if not p.places["items"]:
            for _ in range(3):
                Q.add_place(p.places, self.word())
        if not p.mlp_id():
            p.ensure_pos(1)
        return p.places

    def word(self):
        w = t("Место {}", "Place {}")
        if self.p.places is not None:
            self.p.places["word"] = w
        return w

    def busy(self):
        return self.th is not None

    def keys(self):
        """Columns: (sub key, seat, title)."""
        q = self.q; subs = [(Q.ANY, "")] if q["same"] else [(s["id"], s["name"] + " · ") for s in self.p.subs]; return [(k, x, n + self.p.pos(x)["name"] + (" · MLP" if x == self.p.mlp_id() else "")) for k, n in subs for x in Q.seats(self.p)]

    def refresh(self):
        q = self.q; p = self.p; self.lock = True; r = max(0, self.tab.currentRow()); K = self.keys()
        if self.shown is not p:                  # another project was opened
            self.shown = p; self.res = []; self.out.setRowCount(0); self.msg.setText("")
        self.same.setChecked(q["same"]); self.n.setValue(q["n"]); [x.setVisible(q["same"]) for x in (self.n, self.nl)]; ids = [s["id"] for s in p.subs]; self.sub.clear(); self.sub.addItems([s["name"] for s in p.subs]); self.sub.setCurrentIndex(ids.index(q["sid"]) if q["sid"] in ids else 0); self.sl.setText(t("Мерим сабом", "Measuring with") if q["same"] else t("Там стоит", "Standing there")); [x.setVisible(len(ids) > 1) for x in (self.sl, self.sub)]
        self.tab.setColumnCount(1 + len(K)); self.tab.setHorizontalHeaderLabels([t("Место саба", "Place of the sub")] + [n for _k, _x, n in K]); self.tab.setRowCount(len(q["items"]))
        for i, x in enumerate(q["items"]):
            self.tab.setItem(i, 0, W.QTableWidgetItem(x["name"]))
            for c, (k, pid, _n) in enumerate(K, 1):
                ok = Q.get(q, x["id"], k, pid) is not None; it = W.QTableWidgetItem("✓" if ok else "—"); it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable); it.setTextAlignment(Qt.AlignmentFlag.AlignCenter); it.setForeground(QtGui.QColor(B.GOOD if ok else B.MUTED)); self.tab.setItem(i, c, it)
        h = self.tab.horizontalHeader(); h.setSectionResizeMode(W.QHeaderView.ResizeMode.ResizeToContents); h.setSectionResizeMode(0, W.QHeaderView.ResizeMode.Stretch); self.tab.selectRow(min(r, len(q["items"]) - 1)); self.lock = False; self.buttons()

    def buttons(self):
        if self.lock:
            return
        free = not self.app.job.busy() and not self.busy(); pids, L = Q.usable(self.p); n = len(Q.seats(self.p)); self.b_go.setEnabled(free and self.tab.currentRow() >= 0); [x.setEnabled(free) for x in (self.b_del, self.b_file, self.same, self.n)]; self.b_add.setEnabled(free and len(self.q["items"]) < 12); self.b_run.setEnabled(bool(L) and not self.app.job.busy()); self.b_run.setText(t("Остановить", "Stop") if self.busy() else t("Найти лучшие", "Find the best")); self.b_take.setEnabled(free and 0 <= self.out.currentRow() < len(self.res))
        need = int(self.q["n"]) if self.q["same"] else len(self.p.subs); x = t(f"Сочетаний: {len(L)}, учитывается точек: {len(pids)} из {n}.", f"Combinations: {len(L)}, seats taken into account: {len(pids)} of {n}.") if L else t(f"Нужны замеры на главном месте хотя бы для {need + 1 if need < 12 else need} мест.", f"Measurements at the main seat are needed for at least {need + 1 if need < 12 else need} places.")
        if L and len(pids) < n:
            x += t(" Точка учитывается, если замерена для всех мест.", " A seat counts when it is measured for every place.")
        self.hint.setText(x)

    def edit(self, *_a):
        if self.lock:
            return
        q = self.q; i = self.sub.currentIndex(); q.update(same=self.same.isChecked(), n=int(self.n.value()), sid=self.p.subs[i]["id"] if 0 <= i < len(self.p.subs) else None); self.drop(); self.refresh()

    def drop(self):
        """Results no longer match the data."""
        self.res = []; self.out.setRowCount(0); self.msg.setText(""); self.app.touch()

    def renamed(self, it):
        if not self.lock and it.column() == 0 and it.row() < len(self.q["items"]):
            n = " ".join(it.text().split())[:40]; x = self.q["items"][it.row()]; x["name"] = n or x["name"]; self.app.touch(); QtCore.QTimer.singleShot(0, lambda: (self.refresh(), self.show_results()))

    def add(self):
        Q.add_place(self.q, self.word()); self.app.touch(); self.refresh(); self.tab.selectRow(len(self.q["items"]) - 1)

    def remove(self):
        i = self.tab.currentRow(); q = self.q
        if 0 <= i < len(q["items"]) and len(q["items"]) > 1:
            x = q["items"][i]; mine = [m for m in q["meas"] if m.source.startswith(f"place:{x['id']}:")]
            if mine and not self.app.yes(t(f"Убрать «{x['name']}» вместе с замерами?", f"Remove “{x['name']}” with its measurements?")):
                return
            q["items"].remove(x); q["meas"] = [m for m in q["meas"] if m not in mine]; self.drop(); self.refresh()

    def files(self):
        fs, _ = W.QFileDialog.getOpenFileNames(self, t("Замеры REW", "REW measurements"), "", "REW (*.txt *.frd *.wav)")
        if fs:
            self.q; self.word(); n, bad = Q.read_files(self.p, fs); self.drop(); self.refresh(); self.app.changed()
            if bad:
                W.QMessageBox.warning(self, B.APP, t(f"Добавлено: {n}. Не подошли (нужны фаза и имена вида PLACE1-POS1.txt):\n\n", f"Added: {n}. Not accepted (phase and names like PLACE1-POS1.txt are needed):\n\n") + "\n".join(tr(x) for x in bad[:12]))

    # ---- measuring
    def measure(self):
        app = self.app; q = self.q; i = self.tab.currentRow(); j = max(0, self.sub.currentIndex())
        if not 0 <= i < len(q["items"]) or not app.need_hw():
            return
        if H.auto_dsp(app) and H.outputs_clash(self.p):
            return app.say(H.clash_text())
        x = q["items"][i]; s = self.p.subs[j]; key = Q.ANY if q["same"] else s["id"]; pids = Q.seats(self.p); pids = pids[1:] + pids[:1]; auto = H.auto_dsp(app); st = app.cfg.state.get(app.cfg.key()) or {}; wipe = auto and not st.get("clean"); sim = app.cfg.hw["backend"] == "sim"
        txt = t(f"Саб «{s['name']}» стоит на месте «{x['name']}», остальные сабы и колонки молчат, громкость та же, что и на прошлых местах?", f"Is “{s['name']}” at “{x['name']}”, are the other subs and the speakers silent, and is the volume the same as at the previous places?")
        if wipe:
            txt += t(f"\n\nФильтры сабов {H.in_place(app)} сотрутся вместе с сабсоником: места сравниваются без фильтров. Выровненные уровни останутся. Не играйте громко, пока не загрузите сценарий.", f"\n\nThe sub filters {H.in_place(app)} will be erased together with the subsonic: places are compared without filters. The matched levels stay. Do not play loud until you upload a scenario.")
        if not app.yes(txt):
            return

        def work():
            rig = H.make_rig(app); out = []; rig.cur_pos = None
            if wipe:
                rig.clear()
            for pid in pids:
                if len(pids) > 1 and not rig.move_to(pid):
                    break
                rig.cur_pos = pid; rig.cur_solo = rig.cur_solo if rig.dsp is not None else "?"; rig.solo(s["id"]); f, Hh = rig.measure(pid, s["id"]); out.append((pid, f, Hh, rig.st, rig.last))
            return out, rig.has_spl

        def ok(r):
            from subopt import measure as M
            out, spl = r; p = self.p
            for pid, f, Hh, st_, rr in out:
                p._n += 1; m = M.to_measurement(f"m{p._n}", f"{x['name']}-{p.pos(pid)['name']}", f, Hh, st_, rr.ref_time_s, dict(snr=rr.snr_db, units="dB SPL" if spl else "dBFS")); Q.put(p.places, made_up(m, x["id"], pid) if sim else m, x["id"], key, pid)
            if wipe:
                app.cfg.state[app.cfg.key()] = dict(clean=True, scenario=None, time=H.stamp()); app.cfg.save()
            self.drop(); self.refresh(); low = min((o[4].snr_db for o in out), default=99)
            if low < 25:
                self.hint.setText(t(f"Запас над шумом всего {low:.0f} дБ: прибавьте громкость и повторите все места.", f"Only {low:.0f} dB above the noise: turn it up and repeat all places."))
            elif self.tab.currentRow() + 1 < len(self.q["items"]):
                self.tab.selectRow(self.tab.currentRow() + 1)
        app.job.start(work, ok)

    # ---- comparing
    def run(self):
        if self.busy():
            self.ev.set(); self.b_run.setEnabled(False); return
        self.asked = self.p; p = copy.copy(self.p); p.places = copy.copy(self.q); p.settings = copy.deepcopy(p.settings); p.settings.common = H.shared(self.app); self.ev.clear(); self.bar.setRange(0, 0)

        def work():
            try:
                self.done.emit(Q.search(p, lambda *a: self.prog.emit(*a), self.ev.is_set))
            except Exception as e:                   # noqa: BLE001
                self.fail.emit(str(e))
        self.th = threading.Thread(target=work, daemon=True); self.th.start(); self.buttons()

    def progress(self, k, n, full):
        self.bar.setRange(0, n); self.bar.setValue(k); self.msg.setText(t(f"Подробный расчёт лучших: {k} из {n}", f"Full run of the best: {k} of {n}") if full else t(f"Быстрый просмотр: {k} из {n}", f"Quick look: {k} of {n}"))

    def idle(self):
        self.th = None; self.bar.setRange(0, 1); self.bar.setValue(0); self.buttons()

    def failed(self, e):
        self.idle(); W.QMessageBox.warning(self, B.APP, tr(e))

    def finished_(self, res):
        self.idle()
        if self.asked is not self.p:             # another project was opened meanwhile
            return
        self.res = res; self.show_results()
        if res:
            self.out.selectRow(0); near = sum(1 for z in res if z["score"] - res[0]["score"] < 0.25); self.msg.setText(t("Остановлено: показано то, что успели сравнить.", "Stopped: only what was compared in time is shown.") if self.ev.is_set() else t("Первые варианты почти равны: смотрите на запас внизу и на то, как удобнее поставить.", "The first options are almost equal: look at the output at the bottom and at what is handier.") if near > 1 else t("Первый вариант заметно лучше остальных.", "The first option is clearly better than the rest."))

    def show_results(self):
        n = {x["id"]: x["name"] for x in self.q["items"]}; s = {x["id"]: x["name"] for x in self.p.subs}; f = lambda v: f"{v:.1f}"
        fill(self.out, [(" + ".join(n.get(x, "?") if k == Q.ANY else f"{s.get(k, '?')}: {n.get(x, '?')}" for x, k in z["combo"]), f(z["metrics"]["flat"]), f(z["metrics"]["stsv"]), f(z["metrics"]["eff"]), f"{z['low']:+.1f}" if z["low"] < -0.05 else "0") for z in self.res]); self.buttons()

    def take(self):
        i = self.out.currentRow(); app = self.app
        if 0 <= i < len(self.res) and app.idle() and app.keep():
            m = dict(O_modes()); p = Q.build(self.p, self.res[i], t("Сценарий 1", "Scenario 1"), m.get(self.p.settings.mode, ""), H.stamp()); app.set_project(p); app.dirty = True; app.title(); self.refresh(); app.show_page("opt"); app.say(t("Открыт новый проект с этими местами. Поставьте сабы и замерьте их заново.", "A new project with these places is open. Put the subs there and measure them again.")); self.close()

    def closeEvent(self, e):
        self.ev.set(); super().closeEvent(e)


def O_modes():
    from .opt import modes
    return modes()
