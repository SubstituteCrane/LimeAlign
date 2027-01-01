"""Analysis page: impulse, waterfall, spectrogram, decay, clarity, group delay, harmonics."""
from __future__ import annotations

import math

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets as W
from PySide6.QtCore import Qt

from subopt import decay as D, harmonics as HM, impulse as I, measure as M
from . import base as B, hw as H
from . import chart as C
from .chart import Chart, param
from .base import t, label, button, row, num, combo, frame, Segments, DockPage, table, fill
from .physics import ask
from .zone import ZoneView

FLOOR = -40.0
NONE = "—"


class AnalysisPage(DockPage):
    def __init__(self, app):
        super().__init__(app); self.A = self.Bb = None; self.was_zone = False; self.opts = []; self.lastsel = None; self.tones = {}; self.keep = {}
        c = W.QWidget(); c.setObjectName("page"); v = W.QVBoxLayout(c); v.setContentsMargins(24, 16, 24, 0); v.setSpacing(8)
        self.kind = Segments([("imp", t("Импульс", "Impulse")), ("water", t("Водопад", "Waterfall")), ("spec", t("Спектрограмма", "Spectrogram")), ("t60", "T60"), ("c80", "C80"), ("gd", t("Групповая задержка", "Group delay")), ("harm", t("Гармоники", "Harmonics")), ("zone", t("Карта зоны", "Zone map"))], "imp")
        self.kind.changed.connect(lambda _k: self.show_kind()); v.addLayout(self.head(t("Анализ", "Analysis"), ask(app, "charts"))); v.addLayout(row(self.kind, None))
        self.pos, self.what, self.a, self.b = combo([], fn=self.picked), combo([], fn=self.picked), combo([], fn=self.compute), combo([], fn=self.compute)
        [x.setSizeAdjustPolicy(W.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon) or x.setMinimumContentsLength(n) for x, n in ((self.a, 17), (self.b, 17), (self.pos, 8), (self.what, 8))]; self.la, self.lb = label(t("До", "Before"), "muted"), label(t("После", "After"), "muted")
        self.span = combo(["300", "500", "800", "1200"], 1, self.draw); self.lsp = label(t("Показать, мс", "Show, ms"), "muted"); self.wave = Segments([("wave", t("Волна", "Wave")), ("env", t("Огибающая", "Envelope"))], "wave"); self.wave.changed.connect(lambda _k: self.draw())
        self.unit = Segments([("db", t("дБ", "dB")), ("pc", "%"), ("spl", "SPL")], "db"); self.unit.changed.connect(lambda _k: self.draw())
        self.hv = Segments([("h", t("По гармоникам", "By harmonic")), ("thd", "THD")], "h"); self.hv.changed.connect(lambda _k: self.show_kind()); self.allsw = B.check(t("Прежние свипы тоже", "Earlier sweeps too"), fn=lambda _=0: self.draw(), tip=t("Сравнить свипы на разной громкости: видно, где саб начинает сдаваться", "Compare sweeps at different levels to see where the sub starts to give in"))
        self.lwhat = label(t("Звучит", "Playing"), "muted")
        self.lpos = label(t("Точка", "Position"), "muted"); v.addLayout(row(self.lpos, self.pos, self.lwhat, self.what, self.la, self.a, self.lb, self.b, None))
        # pure tone
        self.tone, tb = frame(None, (12, 8, 12, 8)); self.tf, self.tl = num(40, 12, 300, 1, t(" Гц", " Hz"), 1), num(-30, -60, M.MAX_LEVEL_DBFS, 0, " dBFS")
        self.tf.valueChanged.connect(lambda _v: self.draw()); self.near = B.check(t("Микрофон у диффузора", "Microphone at the cone"), tip=t("Вблизи комната почти не мешает, это самый честный замер искажений самого саба.", "Up close the room hardly matters: the fairest way to see the sub's own distortion."))
        self.tb = button(t("Сыграть тон и показать спектр", "Play the tone and show the spectrum"), self.play, "go"); tb.addLayout(row(label(t("Частота", "Frequency"), "muted"), self.tf, label(t("Уровень тона", "Tone level"), "muted"), self.tl, self.near, None, self.tb)); v.addWidget(self.tone)
        self.zone = ZoneView(app); v.addWidget(self.zone, 1); self.zone.hide(); self.box, self.g0 = frame(None, (10, 8, 10, 8)); self.g = W.QHBoxLayout(); self.loud = B.check(t("При одинаковой громкости", "At equal loudness"), bool(app.cfg.flags.get("imp_equal")), self.pick_loud, t("Поднять или опустить «После» так, чтобы энергия совпала с «До». Видно форму, а не то, что фильтры сделали тише.", "Raise or lower “After” so that its energy equals “Before”. You see the shape, not the fact that the filters made it quieter.")); self.opt = W.QWidget(); r = row(self.hv, self.allsw, None, self.loud, self.lsp, self.span, self.wave, self.unit); r.setContentsMargins(0, 0, 0, 0); self.opt.setLayout(r); self.g0.addWidget(self.opt); self.g0.addLayout(self.g, 1); v.addWidget(self.box, 1); self.setCentralWidget(c)
        w = W.QWidget(); l1 = W.QHBoxLayout(w); l1.setContentsMargins(10, 6, 10, 10); self.tab = table(["1"]); l1.addWidget(self.tab, 3)
        self.info = W.QLabel(); self.info.setWordWrap(True); self.info.setAlignment(Qt.AlignmentFlag.AlignTop); self.info.setTextFormat(Qt.TextFormat.RichText); sc = W.QScrollArea(); sc.setWidgetResizable(True); sc.setFrameShape(W.QFrame.Shape.NoFrame); sc.setWidget(self.info); sc.setStyleSheet(f"background: {B.PANEL};"); l1.addWidget(sc, 2)
        d = self.dock(t("Подробности", "Details"), w, Qt.DockWidgetArea.BottomDockWidgetArea); self.resizeDocks([d], [180], Qt.Orientation.Vertical); app.job.busy_changed.connect(lambda b: self.tb.setEnabled(not b))

    # ---- lists
    def refresh(self):
        p = self.p; harm = self.kind.value == "harm"; old = self.pid(); self.pids = [q["id"] for q in p.positions if any(p.find(q["id"], f"sub:{s['id']}") for s in p.subs)]
        self.pos.clear(); self.pos.addItems([self.app.pos_title(i) for i in self.pids]); self.pos.setCurrentIndex(self.pids.index(old) if old in self.pids else self.pids.index(p.mlp_id()) if p.mlp_id() in self.pids else 0 if self.pids else -1)
        w = self.what.currentIndex(); self.what.clear(); self.what.addItems([t("Все сабы", "All subs")] + [s["name"] for s in p.subs]); self.what.setCurrentIndex(w if 0 <= w <= len(p.subs) else 0)
        self.sources(); self.compute()

    def pid(self):
        i = self.pos.currentIndex(); return self.pids[i] if getattr(self, "pids", None) and 0 <= i < len(self.pids) else None

    def picked(self):
        self.sources(); self.compute()

    def sources(self):
        p = self.p; o = [("raw", None, t("Без фильтров (расчёт)", "No filters (computed)"))] + [("scn", s, s["name"]) for s in p.scenarios if not s.get("pending")]
        if self.what.currentIndex() <= 0:
            o += [("meas", m, t("Замер: ", "Measured: ") + m.filename) for m in p.measurements if not m.excluded and m.pos == self.pid() and m.source in ("sum", "verify") and m.meta.get("has_phase", True)]
        self.opts = o; n = [x[2] for x in o]; oa, ob = self.a.currentText(), self.b.currentText(); self.a.clear(); self.a.addItems(n); self.b.clear(); self.b.addItems([NONE] + n)
        self.a.setCurrentIndex(n.index(oa) if oa in n else 0); cur = (p.selected, len(p.scenarios)); want = next((i + 1 for i, x in enumerate(o) if x[0] == "scn" and x[1]["name"] == p.selected), 0)
        self.b.setCurrentIndex(n.index(ob) + 1 if ob in n and cur == self.lastsel else 0 if ob == NONE and cur == self.lastsel else want); self.lastsel = cur

    def band(self):
        return float(self.p.settings.f_lo), float(self.p.settings.f_hi)

    def one(self, i):
        """Source → dict(name, kind, ms, total (f, H), subs [(name, colour, f, H)]); None means no data."""
        pid = self.pid()
        if pid is None or not 0 <= i < len(self.opts):
            return None
        kind, obj, name = self.opts[i]; p = self.p
        if kind == "meas":
            f, u = D.uniform([obj]); return dict(name=name, kind=kind, ms=[obj], total=(f, u[0].H), subs=[])
        w = self.what.currentIndex(); idx = list(range(len(p.subs))) if w <= 0 else [w - 1]; ms = [p.find(pid, f"sub:{p.subs[j]['id']}") for j in idx]
        prm = obj["params"] if kind == "scn" else None
        if not all(ms) or prm is not None and len(prm) != len(p.subs) or any(c == "stop" for c, _k in D.problems(ms)):
            return None
        cons = p.cons_list(); P = [prm[j] for j in idx] if prm is not None else None; C = [cons[j] for j in idx]; f, u = D.uniform(ms)
        subs = [(p.subs[j]["name"], B.sub_color(p, j), f, D.O.predict([u[k]], [P[k]] if P else None, [C[k]], f, with_hp=P is not None)) for k, j in enumerate(idx)]
        return dict(name=name, kind=kind, ms=ms, total=(f, sum(x[3] for x in subs)), subs=subs)

    def compute(self):
        self.A = self.one(self.a.currentIndex()); self.Bb = self.one(self.b.currentIndex() - 1); self.keep = {}; self.show_kind()

    def show_kind(self):
        k = self.kind.value; hr = k == "harm"; zn = k == "zone"; th = hr and self.hv.value == "thd"; self.zone.setVisible(zn); self.box.setVisible(not zn); self.docks[0].setVisible(not zn) if self.docks and (zn or self.was_zone) else None; self.was_zone = zn; self.hv.setVisible(hr); self.allsw.setVisible(th)
        [w.setVisible(not zn) for w in (self.lpos, self.pos, self.lwhat, self.what)]
        for w in (self.la, self.a, self.lb, self.b):
            w.setVisible(not hr and not (zn and w in (self.la, self.a)))
        self.span.setVisible(k in ("water", "spec", "imp")); self.lsp.setVisible(k in ("water", "spec", "imp")); self.wave.setVisible(k == "imp"); self.tone.setVisible(hr); self.unit.setVisible(hr and not th); self.opt.setVisible(hr or k in ("water", "spec", "imp")); self.draw()

    def items(self):
        return [(t("До", "Before") if self.Bb else self.A["name"], self.A)] + ([(t("После", "After"), self.Bb)] if self.Bb else []) if self.A else []

    def dec(self, q):
        if id(q) not in self.keep:
            self.keep[id(q)] = D.analyze(*q["total"], self.band())
        return self.keep[id(q)]

    def draw(self):
        while self.g.count():
            w = self.g.takeAt(0).widget(); w.hide(); w.deleteLater()
        self.tab.setRowCount(0); k = self.kind.value; self.loud.setVisible(k == "imp" and bool(self.Bb))
        if k == "harm":
            return self.draw_thd() if self.hv.value == "thd" else self.draw_harm()
        if k == "zone":
            i = self.b.currentIndex() - 1; x = self.opts[i] if 0 <= i < len(self.opts) else None; prm = x[1]["params"] if x and x[0] == "scn" and len(x[1]["params"]) == len(self.p.subs) else None; self.lb.setText(t("С фильтрами", "With filters")); return self.zone.refresh(prm)
        self.lb.setText(t("После", "After"))
        if not self.A:
            self.tab.hide(); self.info.setText(t("Нужны отдельные замеры всех сабов в выбранной точке, с фазой.", "Separate measurements of all subs at this position are needed, with phase.")); self.g.addWidget(label(t("Нет данных для этого вида", "No data for this view"), "muted"), 0, Qt.AlignmentFlag.AlignCenter); return
        {"imp": self.draw_imp, "gd": self.draw_gd, "water": self.draw_water, "spec": self.draw_spec, "t60": self.draw_line, "c80": self.draw_line}[k]()

    def holder(self, title, *chart):
        w = W.QWidget(); l1 = W.QVBoxLayout(w); l1.setContentsMargins(0, 0, 0, 0); l1.addWidget(label(title, "h")); ch = self.ready(Chart(*chart[:3], renew=True, **(chart[3] if len(chart) > 3 else {}))); l1.addWidget(ch, 1); self.g.addWidget(w, 1); return ch

    def ready(self, ch):
        """Charts of this page are made anew for every redraw, so a redraw never happens inside their own event."""
        ch.on_change = lambda: QtCore.QTimer.singleShot(0, self.draw); ch.params = self.offers; return ch

    def offers(self, f, _y):
        """What the menu of a chart may change in the open view."""
        k = self.kind.value; out = []; ms = t(" мс", " ms")
        if k in ("imp", "water", "spec"):
            out.append(param("span", t("Показать", "Show"), "pick", self.span.currentText(), lambda v: (self.span.setCurrentText(v), QtCore.QTimer.singleShot(0, self.draw)), options=[(self.span.itemText(i), self.span.itemText(i) + ms) for i in range(self.span.count())]))
        if k == "imp":
            out.append(param("wave", t("Вид", "View"), "pick", self.wave.value, self.wave.set, options=[("wave", t("Волна", "Wave")), ("env", t("Огибающая", "Envelope"))]))
            if self.Bb:
                out.append(param("loud", t("При одинаковой громкости", "At equal loudness"), "check", self.loud.isChecked(), self.loud.setChecked))
        if k == "harm":
            thd = self.hv.value == "thd"; out.append(param("hv", t("Вид", "View"), "pick", self.hv.value, self.hv.set, options=[("h", t("По гармоникам", "By harmonic")), ("thd", "THD")]))
            if thd:
                out.append(param("all", t("Прежние свипы тоже", "Earlier sweeps too"), "check", self.allsw.isChecked(), self.allsw.setChecked))
            else:
                out.append(param("unit", t("Единицы", "Units"), "pick", self.unit.value, self.unit.set, options=[("db", t("дБ", "dB")), ("pc", "%"), ("spl", "SPL")]))
            if f:
                x = round(min(max(f, self.tf.minimum()), self.tf.maximum()), 1); out.insert(0, param("tf", t(f"Смотреть {x:g} Гц в таблице", f"Show {x:g} Hz in the table"), "do", set=lambda: self.tf.setValue(x), group="here"))
        return out

    def cols(self, names):
        self.tab.show(); self.tab.setColumnCount(len(names)); self.tab.setHorizontalHeaderLabels(names); self.tab.horizontalHeader().setSectionResizeMode(W.QHeaderView.ResizeMode.Stretch)

    @staticmethod
    def link(chs):
        for c in chs[1:]:
            c.setXLink(chs[0]); c.setYLink(chs[0])
        for c in chs:
            c.links = [x for x in chs if x is not c]

    # ---- impulse and group delay
    def keys(self, q):
        """Curves of one source with a key that survives renaming: (key, name, colour, f, H); the sum is last."""
        n = len(q["subs"]); w = self.what.currentIndex(); ids = [s["id"] for s in self.p.subs] if w <= 0 else [self.p.subs[w - 1]["id"]]
        return ([("sub:" + (ids[i] if i < len(ids) else str(i)), *x) for i, x in enumerate(q["subs"])] if n > 1 else []) + [("sum", t("Сумма", "Sum") if n > 1 else q["subs"][0][0] if q["subs"] else t("Все вместе", "All together"), B.MAIN, *q["total"])]

    def pick_loud(self, on):
        self.app.cfg.flags["imp_equal"] = bool(on); self.app.cfg.save(); QtCore.QTimer.singleShot(0, self.draw)

    def zero(self):
        """Common zero of time: the arrival of the earliest sub "before". This makes before and after comparable."""
        q = self.A; x = q["subs"] or [("", "", *q["total"])]; return min(I.arrival(f, h) for _n, _c, f, h in x)

    def draw_imp(self):
        z = self.zero(); env = self.wave.value == "env"; T = float(self.span.currentText()) / 1000; tt = np.arange(-0.08, T, 0.0005); ms = t(" мс", " ms"); chs = []; top = 1e-12; data = []; eq = self.loud.isChecked() and self.Bb; e0 = None
        for name, q in self.items():
            rows = [(key, n, c, I.impulse(f, h, tt + z), I.arrival(f, h) - z) for key, n, c, f, h in self.keys(q)]; e = float(np.sum(np.abs(rows[-1][3]) ** 2)) + 1e-30; e0 = e0 or e
            if eq and e != e0:
                k = np.sqrt(e0 / e); rows = [(a, n, c, x * k, y) for a, n, c, x, y in rows]; name += t(" · громкость выровнена", " · equal loudness")
            top = max(top, max(np.abs(x[3]).max() for x in rows)); data.append((name, rows))
        for k, (name, rows) in enumerate(data):
            ch = self.holder(name, t("доля от пика", "fraction of peak"), "", 2, dict(logx=False, xunit=t("мс", "ms"), key="an.time", part=f".imp{k}")); chs.append(ch); lo = -0.02 if env else -1.05; many = len(rows) > 1
            for key, n, c, x, a in rows:
                if many and key in ch.off():
                    ch.curve(tt[:2] * 1000, np.zeros(2), n, c, key=key); continue
                c = ch.colour(key, c)
                ch.curve(tt * 1000, (np.abs(x) if env else x.real) / top, n, c, 2.6 if key == "sum" else 1.6, z=3 if key == "sum" else 1, key=key); q = QtGui.QColor(c); q.setAlpha(110)
                ln = pg.InfiniteLine(a * 1000, angle=90, pen=pg.mkPen(q, width=1.2, style=Qt.PenStyle.DotLine)); ln.setZValue(-1); ch.addItem(ln, ignoreBounds=True)
                ch.addItem(pg.ScatterPlotItem([a * 1000], [lo + (0.045 if env else 0.075)], symbol="t1", size=11, pen=pg.mkPen(None), brush=pg.mkBrush(c)), ignoreBounds=True)
            ch.addItem(pg.InfiniteLine(0, angle=90, pen=pg.mkPen(B.LINE, style=Qt.PenStyle.DashLine))); ch.view(-80, T * 1000, lo, 1.05)
        self.link(chs); short = [n.split(" · ")[0] for n, _r in data]; self.cols([t("Саб", "Sub")] + [x + " · " + n for n in short for x in (t("приход", "arrival"), t("пик", "peak"))]); names = []
        for _n, r in data:
            names += [x[1] for x in r if x[1] not in names]
        cell = lambda r, n: next(((f"{a * 1000:+.1f}{ms}", f"{20 * np.log10(np.abs(x).max() / top):+.1f} " + t("дБ", "dB")) for _k, m, _c, x, a in r if m == n), ("", "")); fill(self.tab, [[n] + [y for _k, r in data for y in cell(r, n)] for n in names])
        self.info.setText(self.note(t("Импульс саба растянут на десятки миллисекунд: низкая частота не бывает короткой. Треугольники внизу — приход: к этому моменту пришла половина энергии. Чем ближе они друг к другу, тем дружнее играют сабы. 0 мс — самый ранний саб «до». Огибающая показывает силу без колебаний.",
                                      "A sub's impulse is stretched over tens of milliseconds: low frequencies cannot be short. The triangles at the bottom mark the arrival: half of the energy has come by then. The closer they are, the better the subs play together. 0 ms is the earliest sub “before”. The envelope shows strength without the oscillation.")
                                    + ("" if self.A["kind"] != "meas" and (not self.Bb or self.Bb["kind"] != "meas") else t(" Настоящий замер мог получить другой ноль времени.", " A real measurement may have a different time zero."))))

    def draw_gd(self):
        z = self.zero(); chs = []; ys = []; a, b = self.band(); data = []
        for k, (name, q) in enumerate(self.items()):
            ch = self.holder(name, t("мс", "ms"), t("мс", "ms"), 1, dict(key="an.time", part=f".gd{k}")); chs.append(ch); S = self.keys(q); r = []
            for key, n, c, f, h in S:
                g, ok = I.group_delay(f, h); g = (g - z) * 1000; w = 2.6 if key == "sum" else 1.5; good = np.where(ok, g, np.nan); ch.curve(f, g, n, c, 1.0, True, 0.35, key=key, silent=True); ch.curve(f, good, n, c, w, key=key)
                s = ok & (f >= a) & (f <= b); ys.append(g[s]); r.append((n, f, good))
            data.append((name, r))
        y = np.concatenate(ys) if ys else np.zeros(1); y = y if len(y) else np.zeros(1); lo, hi = np.percentile(y, 1), np.percentile(y, 99)
        for ch in chs:
            ch.view(max(12, a * 0.8), min(200, b * 1.2), min(lo - 5, -5), hi + 10)
        self.link(chs); fs = [f for f in (20, 25, 30, 40, 50, 60, 80, 100) if a <= f <= b]; self.cols([t("Частота", "Frequency")] + [f"{n} · {m}" for m, r in data for n, _f, _g in r]); v = lambda f, g, x: "—" if not np.isfinite(np.interp(x, f, g)) else f"{np.interp(x, f, g):.0f} " + t("мс", "ms")
        fill(self.tab, [[f"{x} " + t("Гц", "Hz")] + [v(f, g, x) for _m, r in data for _n, f, g in r] for x in fs])
        self.info.setText(self.note(t("На сколько каждая частота запаздывает. На самом низу запаздывание всегда больше: так работают порт и сабсоник. Бледный пунктир — провал АЧХ, там значение ненадёжно. На слух заметны только большие горбы.",
                                      "How late each frequency arrives. The lowest bass is always later: that is how the port and the subsonic filter work. Faint dashes mark response dips, where the value is unreliable. Only large humps are audible.")))

    # ---- decay
    @staticmethod
    def _t(v):
        return "" if v is None else "?" if not np.isfinite(v) else (f"< {D.LIMIT:.2f}" if v < D.LIMIT else f"{v:.2f}") + t(" с", " s")

    @staticmethod
    def _c(v):
        return "" if v is None else "?" if not np.isfinite(v) else ("> " if v >= D.C_LIMIT - 1e-6 else "") + f"{v:+.0f} " + t("дБ", "dB")

    def note(self, text):
        out = []; both = [q for q in (self.A, self.Bb) if q]; codes = {k for q in both for _c, k in D.problems(q["ms"])}
        if "smooth" in codes:
            out.append(t("Замер сглажен: экспортируйте без сглаживания.", "The measurement is smoothed: export without smoothing."))
        if "coarse" in codes:
            out.append(t("Шаг частоты грубее 1 Гц: длинный гул не виден.", "The frequency step is coarser than 1 Hz: long ringing is hidden."))
        cut = [self.keep[id(q)]["cut"] for q in both if id(q) in self.keep and self.keep[id(q)]["cut"]]
        if cut:
            out.append(t(f"Хвост замера обрезан примерно на {min(cut) * 1000:.0f} мс. В REW: IR windows → Right window 1500 мс, экспорт заново.", f"The tail is cut at about {min(cut) * 1000:.0f} ms. In REW: IR windows → Right window 1500 ms, export again."))
        s = f"<p style='color:{B.WARN}'>" + " ".join(out) + "</p>" if out else ""
        if self.Bb and self.Bb["kind"] == "scn":
            text += t(" «После» — прогноз, проверьте его контрольным замером.", " “After” is a prediction; check it with a verification measurement.")
        return s + f"<p style='color:{B.MUTED}'>{text}</p>"

    def decay_info(self, kind):
        A = self.dec(self.A); Bb = self.dec(self.Bb) if self.Bb else None; band = self.band(); self.cols([t("Частота", "Frequency"), t("T60 до", "T60 before"), t("T60 после", "T60 after"), t("Изменение", "Change"), t("C80 до", "C80 before"), t("C80 после", "C80 after"), t("200 мс, до", "200 ms, before"), t("200 мс, после", "200 ms, after")]); rows, col = [], []
        lv = lambda v: "" if v is None else f"{v:+.0f} " + t("дБ", "dB")
        for r in D.table(A, Bb):
            a, b, ch, c = r["a"], r["b"], "", None
            if b is not None and np.isfinite(a) and np.isfinite(b):
                d = (max(b, D.LIMIT) / max(a, D.LIMIT) - 1) * 100; ch = t("почти то же", "about the same") if abs(d) < 7 else f"{d:+.0f} %"; c = None if abs(d) < 7 else B.GOOD if d < 0 else B.BAD
            rows.append((f"{r['f']:.0f} " + t("Гц", "Hz"), self._t(a), self._t(b), ch, self._c(r["ca"]), self._c(r["cb"]), lv(r["ra"]), lv(r["rb"]))); col.append(c)
        fill(self.tab, rows, col); y = lambda q, key: D.typical(q, band, key); s = self._t(y(A, "t60")) + (" → " + self._t(y(Bb, "t60")) if Bb else ""); c = self._c(y(A, "c80")) + (" → " + self._c(y(Bb, "c80")) if Bb else "")
        head = f"<p><b>{band[0]:.0f}–{band[1]:.0f} {t('Гц', 'Hz')}: T60 {s}, C80 {c}</b></p>"
        text = t("C80 сравнивает первые 80 мс с тем, что тянется после. Выше — удары баса чётче, ниже — частота гудит. Общей нормы для баса нет: сравнивайте «до» и «после».", "C80 compares the first 80 ms with what lingers after. Higher means tighter hits, lower means the frequency booms. There is no common norm for bass: compare before and after.") if kind == "c80" else \
            t("T60 — время спада на 60 дБ. Программа не различает спады короче ", "T60 is the time to fall by 60 dB. The program cannot resolve decays shorter than ") + f"{D.LIMIT:.2f} " + t("с. «?» — спад не виден над шумом. Пик T60 в провале АЧХ обычно не слышен.", "s. “?” means the decay is hidden by noise. A T60 peak in a response dip is usually inaudible.")
        self.info.setText(head + self.note(text))

    def xr(self):
        f = [self.dec(q)["f"] for _n, q in self.items()]; return max(15.0, max(x[0] for x in f)), min(min(x[-1] for x in f), max(self.band()[1] * 1.25, 100.0))

    def draw_line(self):
        ms = self.kind.value == "t60"; ch = Chart(t("T60, мс", "T60, ms") if ms else t("C80, дБ", "C80, dB"), t("мс", "ms") if ms else t("дБ", "dB"), 0 if ms else 1, key="an." + self.kind.value, renew=True); self.ready(ch); self.g.addWidget(ch); it = self.items(); x0, x1 = self.xr(); top, lo = 300.0, 0.0
        for key, (name, q), col, wd, ds in zip(("before", "after") if len(it) > 1 else ("after",), it, (B.MUTED, B.MAIN) if len(it) > 1 else (B.MAIN,), (1.8, 3.0), (len(it) > 1, False)):
            a = self.dec(q); y = a["t60"] * 1000 if ms else a["c80"]; ch.curve(a["f"], y, name, col, wd, dash=ds, key=key); s = (a["f"] >= x0) & (a["f"] <= x1) & np.isfinite(y)
            if s.any():
                top, lo = max(top, y[s].max()), min(lo, y[s].min())
        ch.view(x0, x1, 0 if ms else lo - 2, top * 1.1 if ms else D.C_LIMIT + 3); self.decay_info(self.kind.value)

    def draw_spec(self):
        cm = pg.ColorMap([0, 0.3, 0.55, 0.75, 0.92, 1], list(B.HEAT)); chs = []; T = float(self.span.currentText()); f0, f1 = self.xr()
        for name, q in self.items():
            a = self.dec(q); ch = self.holder(name, t("Время, мс", "Time, ms"), t("мс", "ms"), 0, dict(key="an.spec")); chs.append(ch); x = np.linspace(math.log10(f0), math.log10(f1), 420); n = max(2, int(np.searchsorted(a["t"], T / 1000)))
            im = np.array([np.interp(10 ** x, a["f"], a["L"][:, j]) for j in range(n)]).T; it = pg.ImageItem(im, levels=(FLOOR, 5)); it.setLookupTable(cm.getLookupTable(nPts=256)); it.setRect(QtCore.QRectF(x[0], 0, x[-1] - x[0], a["t"][n - 1] * 1000)); ch.addItem(it); ch.view(f0, f1, 0, T)

            def rd(f, y, a=a, n=n):
                i, j = int(np.argmin(np.abs(a["f"] - f))), min(n - 1, int(np.searchsorted(a["t"], max(y, 0) / 1000))); return [f"<b>{f:.1f} {t('Гц', 'Hz')}</b> &nbsp; {y:.0f} {t('мс', 'ms')} &nbsp; <b>{a['L'][i, j]:+.1f}</b> {t('дБ', 'dB')}"]
            ch.reader = rd
        self.link(chs); self.decay_info("spec")

    def draw_water(self):
        """Slices of the response at equal intervals: the far one is the arrival of the sound, the near one the end of the view."""
        T = float(self.span.currentText()); f0, f1 = self.xr(); N, depth, skew = 32, 30.0, 0.10; W_ = math.log10(f1 / f0); chs = []; ca, cb = QtGui.QColor(B.ACC), QtGui.QColor(B.CURVES[0]); hz = [f for f in (15, 20, 30, 40, 50, 60, 80, 100, 150, 200) if f0 <= f <= f1]
        for name, q in self.items():
            a = self.dec(q); ch = self.holder(name, "", t("дБ", "dB"), 1, dict(key="an.water", marks=False)); chs.append(ch); pi = ch.getPlotItem(); pi.showGrid(False, False); pi.getAxis("left").setTicks([[(depth + d - FLOOR, f"{d:g}") for d in (0, -10, -20, -30, -40)]]); pi.getAxis("bottom").setStyle(showValues=False)
            s = (a["f"] >= f0) & (a["f"] <= f1); lx = np.log10(a["f"][s]); pen = pg.mkPen(B.LINE)
            for f in (f for f in C.LINES if f0 <= f <= f1):
                x = math.log10(f); ch.addItem(pg.PlotDataItem([x, x, x + skew * W_], [depth - FLOOR + 5, depth, 0], pen=pen))
            for f in hz:
                x = math.log10(f); tx = pg.TextItem(f"{f}", color=B.MUTED, anchor=(0.5, 0)); tx.setPos(x + skew * W_, 0); ch.addItem(tx)
            for i in range(N):
                u = i / (N - 1); j = min(a["L"].shape[1] - 1, int(np.searchsorted(a["t"], u * T / 1000))); y = np.maximum(a["L"][s, j], FLOOR) - FLOOR; b = depth * (1 - u); m = 1 - u; c = QtGui.QColor(*(int(p * m + r * u) for p, r in zip(ca.getRgb()[:3], cb.getRgb()[:3])))
                x = lx + skew * W_ * u; path = QtGui.QPainterPath(QtCore.QPointF(x[0], b)); [path.lineTo(float(p), float(b + r)) for p, r in zip(x, y)]; path.lineTo(float(x[-1]), b); path.closeSubpath()
                g = W.QGraphicsPathItem(path); g.setPen(pg.mkPen(c, width=1.3)); g.setBrush(QtGui.QBrush(QtGui.QColor(B.PANEL))); g.setZValue(1 + i); ch.addItem(g)

            def rd(f, y, a=a):
                u = max(0.0, min(1.0, 1 - y / depth)); f = 10 ** (math.log10(f) - skew * W_ * u); i = int(np.argmin(np.abs(a["f"] - f))); g = lambda ms_: a["L"][i, min(a["L"].shape[1] - 1, int(np.searchsorted(a["t"], ms_ / 1000)))]
                return [f"<b>{f:.0f} {t('Гц', 'Hz')}</b>"] + [f"{k} {t('мс', 'ms')} &nbsp;<b>{g(k):+.0f}</b> {t('дБ', 'dB')}" for k in (0, 100, 200, 400) if k <= T]
            ch.reader = rd; ch.setMouseEnabled(False, False); ch.view(f0 * 10 ** (-0.01 * W_), f1 * 10 ** (W_ * (skew + 0.01)), -5, depth - FLOOR + 9)
        self.decay_info("water")

    # ---- harmonics
    def harm_subs(self):
        w = self.what.currentIndex(); return self.p.subs if w <= 0 else [self.p.subs[w - 1]]

    @staticmethod
    def cut(f, L, nz):
        """Without the lowest frequencies, where the sub does not really play."""
        i = HM.plays(f, L[1]); return f[i:], {k: v[i:] for k, v in L.items()}, {k: v[i:] for k, v in nz.items()}

    @staticmethod
    def wider(m):
        """The same marks with one more point on both sides: parts of one curve meet without a gap."""
        p = np.concatenate([[False], m, [False]]); return m | p[:-2] | p[2:]

    def quiet(self, got):
        """Warning when room noise hides most of the harmonics. got: [(level of the tone, limit in %, share of frequencies where something is heard)]."""
        x = [g for g in got if g[2] < 0.5]
        if not x:
            return ""
        lv, lim = min(g[0] for g in x), max(g[1] for g in x)
        return f"<p style='color:{B.WARN}'>" + t(f"Слишком тихо, чтобы увидеть всё: тон около {lv:.0f} дБ, и шум комнаты прячет искажения слабее примерно {lim:.1g} %. Для честной картины прибавьте громкость до обычной или мерьте у диффузора.", f"Too quiet to see everything: the tone is about {lv:.0f} dB, and room noise hides distortion below about {lim:.1g} %. For a fair picture turn the volume up to your usual level or measure at the cone.") + "</p>"

    def harm_of(self, sid):
        """The latest built-in sweep of this sub: at the cone (if ticked) or at the position."""
        for m in reversed(self.p.measurements):
            if m.meta.get("harm") and m.source == (f"nf_cone:{sid}" if self.near.isChecked() else f"sub:{sid}") and (self.near.isChecked() or m.pos == self.pid()):
                return self.cut(*HM.load(m.meta["harm"]))
        return None

    def sweeps_of(self, sid):
        """Built-in sweeps of the sub, newest first: [(caption, sweep level, f, L, noise)]."""
        out = []
        for m in reversed(self.p.measurements):
            if m.meta.get("harm") and m.source == (f"nf_cone:{sid}" if self.near.isChecked() else f"sub:{sid}") and (self.near.isChecked() or m.pos == self.pid()):
                out.append((f"{m.meta.get('sweep_dbfs', 0):.0f} dBFS, {m.meta.get('time', '')}", m.meta.get("sweep_dbfs", 0), *self.cut(*HM.load(m.meta["harm"]))))
        return out[:4] if self.allsw.isChecked() else out[:1]

    def draw_thd(self):
        """Total distortion over all frequencies at once."""
        ch = self.holder(t("THD по частоте, гармоники со 2-й по 5-ю", "THD over frequency, harmonics 2 to 5"), "%", "%", 2, dict(key="an.thd")); ch.out = lambda v: 10 ** v; f0 = self.tf.value(); top = 1.0; low = 100.0; ends = [1e4, 0.0]; got = False; loud = []; rows = []; hz = t("Гц", "Hz"); d = t("дБ", "dB"); self.cols([t("Саб", "Sub"), t("Свип", "Sweep"), t("Частота", "Frequency"), t("Уровень тона", "Tone level"), "THD", t("Больше всего", "Highest"), t("Выше 10 %", "Above 10 %")]); ax = ch.getPlotItem().getAxis("left")
        for s in self.harm_subs():
            c = B.sub_color(self.p, self.p.subs.index(s))
            for k, (n, _lv, f, L, nz) in enumerate(self.sweeps_of(s["id"])):
                got = True; y, clean = HM.total(L, nz); ok = np.isfinite(y) & (y > 0); f, y, clean, T = f[ok], y[ok], clean[ok], L[1][ok]
                if not len(f):
                    continue
                if k == 0:
                    loud.append((float(np.median(T)), float(np.median(100 * np.sqrt(sum(10 ** (nz[q][ok] / 10) for q in nz if q > 1) / 10 ** (T / 10)))), float(clean.mean())))
                nm = s["name"] + (f" · {n}" if self.allsw.isChecked() else ""); ends = [min(ends[0], f[0]), max(ends[1], f[-1])]; z = np.log10(y); pale = self.wider(~clean) if clean.any() else ~clean
                ch.curve(f, np.where(clean, z, np.nan), nm, c, (2.6, 1.8, 1.4, 1.2)[k], k > 0, 1.0 if k == 0 else 0.75, key=f"sub:{s['id']}" + (f":{k}" if k else "")); ch.curve(f, np.where(pale, z, np.nan), nm + t(" · не выше", " · at most"), c, 1.4, k > 0, 0.35, key=f"sub:{s['id']}" + (f":{k}" if k else ""), legend=False); top, low = max(top, y.max()), min(low, y.min()); i = int(np.argmax(np.where(clean, y, 0))); over = f[clean & (y > 10)]; at = int(np.argmin(np.abs(f - f0))); has = f[0] * 0.97 <= f0 <= f[-1] * 1.03
                rows.append([s["name"], n, f"{f0:g} {hz}", f"{np.interp(f0, f, T):.0f} {d}" if has else NONE, (("" if clean[at] else "< ") + f"{y[at]:.2g} %") if has else NONE, f"{y[i]:.2g} %, {f[i]:.0f} {hz}" if clean.any() else NONE, f"{over.min():.0f}–{over.max():.0f} {hz}" if len(over) else NONE])
        for v in (3, 10):
            ch.addItem(pg.InfiniteLine(math.log10(v), angle=0, pen=pg.mkPen(B.WARN if v == 3 else B.BAD, width=1, style=Qt.PenStyle.DashLine)))
        ax.setTicks([[(math.log10(v), f"{v:g}") for v in (0.1, 0.3, 1, 3, 10, 30, 100)]]); ends = ends if ends[1] > 0 else [10.0, 200.0]; ch.view(ends[0], ends[1], math.log10(max(0.05, min(1.0, low * 0.7))), math.log10(max(20, min(150, top * 1.4)))); hold = ch.lines
        ln = pg.InfiniteLine(math.log10(f0), angle=90, movable=True, pen=pg.mkPen(B.ACC, width=1.6), hoverPen=pg.mkPen(B.ACC, width=3)); ln.sigPositionChangeFinished.connect(lambda x: QtCore.QTimer.singleShot(0, lambda v=10 ** x.value(): self.tf.setValue(round(v, 1)))); ch.addItem(ln); C.Grip(ch, ln, done=lambda x=ln: x.sigPositionChangeFinished.emit(x))

        def rd(f, _y):
            out = [f"<b>{f:.1f} {hz}</b>"]
            for n, ff, yy, col in hold:
                v = float(np.interp(f, ff, yy)) if ff[0] <= f <= ff[-1] else np.nan
                if np.isfinite(v):
                    out.append(f"{B.mark(col, ch.dashed.get((n, col)))} {n} &nbsp;<b>{10 ** v:.2g}</b> %")
            return out
        ch.reader = rd; fill(self.tab, rows)
        self.info.setText(self.quiet(loud) + f"<p style='color:{B.MUTED}'>" + ("" if got else t("Нужен встроенный замер саба: в файлах REW гармоник нет. ", "A built-in sub measurement is needed: REW files have no harmonics. ")) + t("Линии — ориентиры 3 % и 10 %. Бледная кривая: гармоники утонули в шуме, настоящее значение не выше неё. Сам шум в THD не входит. Честнее всего мерить у диффузора: на месте слушателя комната усиливает одни гармоники и гасит другие. Чтобы сравнить громкости, повторите свип с другим уровнем и включите «Прежние свипы тоже».", "The lines mark 3 % and 10 %. A pale curve means the harmonics are buried in noise and the real value is no higher. Noise itself is not part of THD. Measuring at the cone is fairest: at the seat the room boosts some harmonics and cancels others. To compare levels, repeat the sweep at another level and turn on “Earlier sweeps too”.") + "</p>")

    def draw_harm(self):
        subs = self.harm_subs(); u = self.unit.value; f0 = self.tf.value(); COL = (B.MAIN, "", B.CURVES[1], B.CURVES[4], B.CURVES[3], B.CURVES[6]); COL = {1: B.MAIN, 2: B.CURVES[1], 3: B.CURVES[4], 4: B.CURVES[3], 5: B.CURVES[6]}; rows = []; got = False; chs = []; loud = []; span = []; d = t("дБ", "dB")
        fm = lambda v, top: "—" if not np.isfinite(v) else f"{HM.percent(v - top):.2g} %" if u == "pc" else f"{v:.0f} {d}" if u == "spl" else f"{v - top:+.0f} {d}"
        self.cols([t("Саб", "Sub"), t("Откуда", "From"), t("Частота", "Frequency"), t("Основной тон", "Fundamental")] + [f"H{k}" for k in (2, 3, 4, 5)] + ["THD"])
        for s in subs:
            h = self.harm_of(s["id"]); w = W.QWidget(); l1 = W.QVBoxLayout(w); l1.setContentsMargins(0, 0, 0, 0); l1.addWidget(label(s["name"], "h")); self.g.addWidget(w, 1); sp = W.QSplitter(Qt.Orientation.Vertical); sp.setHandleWidth(4); l1.addWidget(sp, 1)
            if h:
                got = True; f, L, nz = h; ch = Chart({"db": t("относительно тона, дБ", "relative to the tone, dB"), "pc": "%", "spl": t("дБ", "dB")}[u], "%" if u == "pc" else d, 2 if u == "pc" else 1, key="an.harm", part="." + s["id"], renew=True); self.ready(ch); sp.addWidget(ch); chs.append(ch); ys = []; top = L[1]
                rel = lambda v: HM.percent(v - top) if u == "pc" else v if u == "spl" else v - top; floor = rel(np.mean([nz[k] for k in (2, 3, 4, 5)], 0)); y2, some = HM.total(L, nz)
                for k in (1, 2, 3, 4, 5) if u == "spl" else (2, 3, 4, 5):
                    m = HM.heard(L[k], nz[k]) if k > 1 else np.ones(len(f), bool); y = rel(np.where(m, L[k], np.fmax(L[k], nz[k]))); y = np.where(self.wider(m) if m.any() else m, y, np.nan); ch.curve(f, y, f"H{k}" if k > 1 else t("Тон", "Tone"), COL[k], 2.4 if k < 4 else 1.4, key=f"H{k}"); ys.append(y[np.isfinite(y)])
                ch.band(f, np.full(len(f), 0.0 if u == "pc" else floor.min() - 80), floor, B.MUTED); ch.curve(f, floor, t("Шум", "Noise"), B.MUTED, 1.0, True, key="noise"); ys.append(floor)
                loud.append((float(np.median(top)), float(np.median(HM.percent(10 * np.log10(sum(10 ** (nz[k] / 10) for k in (2, 3, 4, 5))) - top))), float(some.mean())))
                ln = pg.InfiniteLine(math.log10(f0), angle=90, movable=True, pen=pg.mkPen(B.ACC, width=1.6), hoverPen=pg.mkPen(B.ACC, width=3)); ln.sigPositionChangeFinished.connect(lambda x: QtCore.QTimer.singleShot(0, lambda v=10 ** x.value(): self.tf.setValue(round(v, 1)))); ch.addItem(ln); C.Grip(ch, ln, done=lambda x=ln: x.sigPositionChangeFinished.emit(x))
                y = np.concatenate(ys); hi = y.max(); span.append((f[0], f[-1], 0 if u == "pc" else max(np.nanpercentile(floor, 5) - 6, hi - 70), min(hi * 1.1, 40) if u == "pc" else hi + 5))
                i = int(np.argmin(np.abs(f - f0))); under = lambda k: "< " + fm(max(nz[k][i] + HM.MARGIN, top[i] - 80), top[i])
                if f[0] * 0.97 <= f0 <= f[-1] * 1.03:
                    rows.append([s["name"], t("свип", "sweep"), f"{f0:g} " + t("Гц", "Hz"), f"{top[i]:.0f} {d}"] + [fm(L[k][i], top[i]) if HM.heard(L[k], nz[k])[i] else under(k) for k in (2, 3, 4, 5)] + [("" if some[i] else "< ") + f"{y2[i]:.2g} %"])
            r = self.tones.get(s["id"])
            if r:
                got = True; ch = self.ready(Chart(d, d, key="an.tone", renew=True)); sp.addWidget(ch); f, y = r["f"], r["L"]; q = (f >= 10) & (f <= min(1000, 9 * r["f0"])); ch.curve(f[q], y[q], t("Спектр тона", "Tone spectrum"), B.ACC, 1.4); top = r["peaks"][1]
                for k, v in r["peaks"].items():
                    if k < 9 and (v > r["noise"] + 6 or k == 1):
                        tx = pg.TextItem(f"{k}×" if k > 1 else f"{r['f0']:.0f}", color=COL.get(k, B.MUTED), anchor=(0.5, 1)); tx.setPos(math.log10(k * r["f0"]), v + 1); ch.addItem(tx)
                ch.view(10, min(1000, 9 * r["f0"]), max(r["noise"] - 15, top - 100), top + 30); g = lambda k: r["peaks"].get(k, np.nan)
                rows.append([s["name"], t("тон", "tone"), f"{r['f0']:.0f} " + t("Гц", "Hz"), f"{top:.0f} {d}"] + [fm(g(k), top) if g(k) > r["noise"] + 6 else t("в шуме", "in noise") for k in (2, 3, 4, 5)] + [f"{r['thd']:.1f} %"])
            if not h and not r:
                l1.addWidget(label(t("Для этого саба ещё нет встроенного замера", "No built-in measurement of this sub yet"), "muted"), 1, Qt.AlignmentFlag.AlignCenter)
        self.link(chs); fill(self.tab, rows)
        for c in chs:                            # one scale for all, wide enough for every sub: the charts can be compared by eye
            a = np.array(span); c.view(a[:, 0].min(), a[:, 1].max(), a[:, 2].min(), a[:, 3].max())
        for c in chs:                            # the verticals are shared, but the scale and the frequency line are separate for each
            c.links = [x for x in chs if x is not c]
        self.info.setText(self.quiet(loud) + f"<p style='color:{B.MUTED}'>" + (t("Серая область — шум комнаты: искажения под ней не видны. ", "The grey area is room noise: distortion below it cannot be seen. ") if loud else "") + (t("Линию частоты можно тянуть. ", "The frequency line can be dragged. ") if got else t("Гармоники берутся из встроенных замеров: сделайте замер саба на шаге «Замеры» или сыграйте тон. В файлах REW их нет. ", "Harmonics come from built-in measurements: measure a sub on the Measurements step or play a tone. REW files do not contain them. "))
                          + t("Ориентир: −20 дБ — это 10 %, −30 дБ — около 3 %. На самом низу 10 % часто не слышно, а третья гармоника и выше выдают саб сильнее второй. На месте слушателя комната усиливает одни гармоники и гасит другие, поэтому честнее мерить у диффузора. Уровень меняет всё: сравнивайте при одинаковом.",
                              "A guide: −20 dB is 10 %, −30 dB about 3 %. At the very bottom 10 % is often inaudible, while the third harmonic and above give the sub away more than the second. At the seat the room boosts some harmonics and cancels others, so measuring at the cone is fairer. Level changes everything: compare at the same one.") + "</p>")

    def play(self):
        app = self.app; subs = [dict(s) for s in self.harm_subs()]; f, lv, near = self.tf.value(), self.tl.value(), self.near.isChecked(); auto = H.auto_dsp(app)
        if not app.need_hw():
            return
        if auto and H.outputs_clash(self.p) and len(self.p.subs) > 1:
            return app.say(H.clash_text())
        pid = self.pid() or self.p.mlp_id()
        if not app.yes(t(f"Прозвучит тон {f:g} Гц, {lv:g} dBFS, 4 секунды на каждый саб. Продолжить?", f"A {f:g} Hz tone at {lv:g} dBFS will play for 4 seconds per sub. Continue?")):
            return

        def work():
            rig = H.make_rig(app, near=near); rig.cur_pos = pid; out = {}
            for s in subs:
                if near and not app.job.ask(t(f"Поставьте микрофон в 2 см от диффузора «{s['name']}».", f"Place the microphone 2 cm from the “{s['name']}” cone.")) or app.job.stop_ev.is_set():
                    break
                rig.solo(s["id"]); out[s["id"]] = rig.measure_tone(f, lv)
            return out
        app.job.start(work, lambda o: (self.tones.update(o), self.draw()))
