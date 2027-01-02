"""Export page: filters and charts to files, settings template, version history."""
from __future__ import annotations

import json
import os

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets as W
from PySide6.QtCore import Qt

from subopt import dsp, export as E, optimizer as O
from subopt.i18n import tr
from . import base as B, hw as H, trouble
from .chart import FINE, Chart
from .base import t, label, button, row, check, combo, frame, DockPage

FS = ["44100", "48000", "88200", "96000", "176400", "192000"]


class ExportPage(DockPage):
    def __init__(self, app):
        super().__init__(app); c = W.QWidget(); c.setObjectName("page"); sc = W.QScrollArea(); sc.setWidgetResizable(True); sc.setFrameShape(W.QFrame.Shape.NoFrame); sc.setWidget(c); sc.setStyleSheet(f"QScrollArea {{ background: {B.BG}; }}"); self.setCentralWidget(sc); o = W.QVBoxLayout(c); o.setContentsMargins(24, 16, 24, 16); o.setSpacing(12); o.addLayout(self.head(t("Экспорт", "Export"))); g = W.QGridLayout(); g.setSpacing(8); o.addLayout(g, 1)
        self.scn = combo([]); self.scn.setMinimumWidth(200); self.fs = combo(FS, tip=t("Внутренняя частота вашего DSP, под неё считаются биквады. miniDSP 2x4 HD — 96000", "The internal rate of your DSP; biquads are computed for it. miniDSP 2x4 HD is 96000")); self.seen = None
        g.addLayout(row(label(t("Сценарий", "Scenario"), "muted"), self.scn, label(t("Частота DSP, Гц", "DSP rate, Hz"), "muted"), self.fs, None), 0, 0, 1, 2)
        f, a = frame(t("Фильтры в файлы", "Filters to files")); g.addWidget(f, 1, 0); self.fv = {}
        for k, n in (("minidsp", t("Биквады miniDSP, файл на каждый выход", "miniDSP biquads, a file per output")), ("summary", t("Сводка для ручного ввода", "Summary for typing in")), ("csv", t("Параметры фильтров, CSV", "Filter parameters, CSV")), ("rew", t("Список фильтров для REW", "Filter list for REW")), ("apo", "Equalizer APO")):
            self.fv[k] = check(n, k in ("minidsp", "summary")); a.addWidget(self.fv[k])
        a.addStretch(1); a.addLayout(row(button(t("Сохранить фильтры", "Save filters"), self.filters, "go"), None))
        f, a = frame(t("Графики и данные", "Charts and data")); g.addWidget(f, 1, 1); self.gv = {}
        for k, n in (("points", t("АЧХ до и после по точкам", "Responses before and after, per position")), ("filters", t("АЧХ фильтров", "Filter responses")), ("data", t("Расчётные АЧХ, CSV", "Computed responses, CSV"))):
            self.gv[k] = check(n, k != "data"); a.addWidget(self.gv[k])
        self.fmt = combo(["png", "svg"]); a.addLayout(row(label(t("Формат", "Format"), "muted"), self.fmt, None)); a.addStretch(1); a.addLayout(row(button(t("Сохранить графики", "Save charts"), self.charts), None))
        f, a = frame(t("Шаблон настроек", "Settings template")); g.addWidget(f, 2, 0); a.addWidget(label(t("Всё, кроме замеров: сабы и выходы, точки, пределы, настройки расчёта и оборудования. Можно применить к новому проекту.", "Everything except measurements: subs and outputs, positions, limits, run and hardware settings. Can be applied to a new project."), "muted", True)); a.addStretch(1)
        a.addLayout(row(button(t("Сохранить шаблон", "Save template"), self.tpl_save), button(t("Загрузить шаблон", "Load template"), self.tpl_load), None))
        f, a = frame(t("История версий", "Version history")); g.addWidget(f, 2, 1); self.hist = W.QListWidget(); self.hist.setStyleSheet(f"background: {B.FIELD}; border: 1px solid {B.LINE}; border-radius: 6px;"); a.addWidget(self.hist); a.addLayout(row(button(t("Вернуть эту версию", "Restore this version"), self.restore_), None)); g.setRowStretch(2, 1); g.setColumnStretch(0, 1); g.setColumnStretch(1, 1)

    def refresh(self):
        n = [x["name"] for x in self.p.scenarios if not x.get("pending")]; self.scn.clear(); self.scn.addItems(n); self.scn.setCurrentIndex(n.index(self.p.selected) if self.p.selected in n else len(n) - 1); r = str(self.app.cfg.hw["dsp_fs"])
        if r != self.seen and r in FS:
            self.seen = r; self.fs.setCurrentIndex(FS.index(r))
        self.fv["minidsp"].setEnabled(not H.own_eq(self.p)); self.hist.clear(); self.hist.addItems([f"{h['time']}  ·  {tr(h['label'])}" for h in reversed(self.p.history)])

    def pick(self):
        s = next((x for x in self.p.scenarios if x["name"] == self.scn.currentText()), None)
        if not s or len(s["params"]) != len(self.p.subs):
            self.app.say(t("Сначала рассчитайте сценарий.", "Compute a scenario first.")); return None
        return s

    def folder(self):
        return W.QFileDialog.getExistingDirectory(self, t("Куда сохранить", "Where to save"))

    def saved(self, files, d):
        W.QMessageBox.information(self, B.APP, t("Сохранено:", "Saved:") + "\n" + "\n".join(os.path.basename(x) for x in files)); self.app.say(t(f"Сохранено файлов: {len(files)} в {d}", f"Saved {len(files)} files to {d}"))

    def filters(self):
        s = self.pick(); what = {k for k, w in self.fv.items() if w.isChecked() and w.isEnabled()}; d = s and what and self.folder()
        if d:
            try:
                self.saved(E.export_filters(d, dict(s, params=self.p.with_trim(s["params"])), self.p.subs, self.p.cons_list(), float(self.fs.currentText()), what), d)
            except OSError as e:
                trouble.show(self.app, e, "save", d)

    def shot(self, path, title, curves, x0, x1):
        """A chart to a file: the same picture as in the program."""
        w = W.QWidget(); w.setObjectName("page"); w.resize(1100, 520); l1 = W.QVBoxLayout(w); l1.addWidget(label(title, "h")); ch = Chart(t("дБ", "dB"), t("дБ", "dB"), menu=False, legend=False); l1.addWidget(ch, 1); ys = []; leg = []
        for f, y, n, col, wd, ds in curves:
            ch.curve(f, y, n, col, wd, ds); ys.append(y); leg.append(f"{B.mark(col, ds)} {n}")
        l1.addWidget(label(" &nbsp; ".join(leg))); y = np.concatenate(ys); ch.view(x0, x1, max(y.min() - 3, y.max() - 50), y.max() + 4); w.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen); w.show(); W.QApplication.processEvents()
        if path.endswith(".svg"):
            from PySide6 import QtSvg
            sv = QtSvg.QSvgGenerator(); sv.setFileName(path); sv.setSize(w.size()); sv.setViewBox(w.rect()); p = QtGui.QPainter(sv); w.render(p, QtCore.QPoint()); p.end()
        else:
            im = QtGui.QImage(w.size() * 2, QtGui.QImage.Format.Format_ARGB32); im.setDevicePixelRatio(2); im.fill(QtGui.QColor(B.BG)); w.render(im)
            if not im.save(path):
                raise OSError(t("не удалось записать ", "cannot write ") + path)
        w.close(); w.deleteLater()

    def charts(self):
        s = self.pick(); d = s and self.folder()
        if not d:
            return
        p = self.p; cons = p.cons_list(); base = E._clean(s["name"]); ext = self.fmt.currentText(); out = []; f = dsp.log_grid(15, 200, 48); prm = s["params"]; pts = [(q, [p.find(q["id"], f"sub:{x['id']}") for x in p.subs]) for q in p.positions]; pts = [x for x in pts if all(x[1])]
        try:
            if self.gv["points"].isChecked():
                for q, parts in pts:
                    ff = dsp.log_grid(max(15, max(m.freq[0] for m in parts)), min(200, min(m.freq[-1] for m in parts)), FINE); look = lambda *a, **k: dsp.smooth_view(ff, O.predict(*a, ff, interp=dsp.interp_fine, **k)); cv = [(ff, look(parts, None, cons, with_hp=False), t("До", "Before"), B.MUTED, 1.8, True)]
                    cv += [(ff, look([m], [prm[j]], [cons[j]]), p.subs[j]["name"], B.sub_color(p, j), 1.4, False) for j, m in enumerate(parts)] + [(ff, look(parts, prm, cons), t("После", "After"), B.MAIN, 3, False)]
                    out.append(os.path.join(d, f"{base}_{E._clean(q['name'])}.{ext}")); self.shot(out[-1], f"{q['name']} · {s['name']}", cv, ff[0], ff[-1])
            if self.gv["filters"].isChecked():
                fw = dsp.log_grid(10, 300, 48); out.append(os.path.join(d, f"{base}_filters.{ext}")); self.shot(out[-1], t("Фильтры · ", "Filters · ") + s["name"], [(fw, 20 * np.log10(np.abs(O.sub_filter(dict(prm[j], delay_ms=0.0, invert=False), cons[j], fw)) + 1e-6), x["name"], B.sub_color(p, j), 2.2, False) for j, x in enumerate(p.subs)], 10, 300)
            if self.gv["data"].isChecked():
                out.append(os.path.join(d, f"{base}_responses.csv")); cols, rows = ["freq_hz"], [f]
                for q, parts in pts:
                    cols += [f"{q['name']}_before_db", f"{q['name']}_after_db"]; rows += [dsp.smooth_db(f, O.predict(parts, None, cons, f, with_hp=False)), dsp.smooth_db(f, O.predict(parts, prm, cons, f))]
                with open(out[-1], "w", encoding="utf-8-sig") as fh:
                    fh.write(";".join(cols) + "\n"); fh.writelines(";".join(f"{r[i]:.3f}" for r in rows) + "\n" for i in range(len(f)))
            if out:
                self.saved(out, d)
        except OSError as e:
            trouble.show(self.app, e, "save", out[-1] if out else d)

    def tpl_save(self):
        fn, _ = W.QFileDialog.getSaveFileName(self, t("Сохранить шаблон", "Save template"), "LimeAlign.limealign-template", "Lime Align (*.limealign-template)")
        if fn:
            try:
                with open(fn, "w", encoding="utf-8") as fh:
                    json.dump(self.p.to_template(hardware=self.app.cfg.hw), fh, ensure_ascii=False, indent=1)
                self.app.say(t("Шаблон сохранён.", "Template saved."))
            except OSError as e:
                trouble.show(self.app, e, "save", fn)

    def tpl_load(self):
        fn, _ = W.QFileDialog.getOpenFileName(self, t("Загрузить шаблон", "Load template"), "", "Lime Align (*.limealign-template *.sublime-template)")
        if not fn:
            return
        try:
            with open(fn, encoding="utf-8") as fh:
                d = json.load(fh)
            self.p.snapshot(t("Перед загрузкой шаблона", "Before loading a template")); hw = self.p.apply_template(d)
        except Exception as e:                  # noqa: BLE001
            trouble.show(self.app, e, "template", fn); return
        if isinstance(hw, dict) and self.app.yes(t("Применить и настройки оборудования из шаблона?", "Apply the hardware settings from the template too?")):
            keep = {k: self.app.cfg.hw[k] for k in ("exe", "link")}; self.app.cfg.hw.update({k: v for k, v in hw.items() if k in H.HW_DEFAULT}); self.app.cfg.hw.update(keep)      # the path to a program and the way to reach the device are never taken from someone else's file
            self.app.hw_changed()
        self.app.changed()

    def restore_(self):
        i = self.hist.currentRow()
        if i >= 0:
            i = len(self.p.history) - 1 - i; h = self.p.history[i]
            if self.app.yes(t(f"Вернуть проект к версии «{h['time']} · {tr(h['label'])}»? Нынешнее состояние останется в истории.", f"Restore the version “{h['time']} · {tr(h['label'])}”? The current state stays in the history.")):
                data = h; self.p.snapshot(t("Перед возвратом версии", "Before restoring a version")); self.app.set_project(self.p.restore(self.p.history.index(data)), self.app.path); self.app.touch()
