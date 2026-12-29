"""Zone map (experimental): the seats from above, the sound between the measured positions."""
from __future__ import annotations

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets as W
from PySide6.QtCore import Qt

from subopt import dsp, optimizer as O, zone as Z
from . import base as B
from .base import t, label, button, row, num, check, Segments
from .physics import ask


class Plan(W.QWidget):
    """The plan: positions are moved with the mouse, the map is under them."""
    moved = QtCore.Signal(str, float, float); picked = QtCore.Signal(str)

    def __init__(self):
        super().__init__(); self.setMinimumSize(320, 220); self.setMouseTracking(True); self.pts = []; self.img = None; self.rect_ = None; self.drag = None; self.sel = None; self.read = None; self.box = (-150, -100, 150, 160); self.k = 1.0; self.o = (0.0, 0.0); self.scale_ = None

    def show_(self, pts, img, rect, scale, read):
        """pts: [(id, name, x, y, kind, measured)]; img: QImage over the rectangle rect (cm)."""
        self.pts, self.img, self.rect_, self.scale_, self.read = pts, img, rect, scale, read
        if self.drag is None and pts:
            x, y = [q[2] for q in pts], [q[3] for q in pts]; m = 55; self.box = (min(min(x) - m, -110), min(min(y) - m, -70), max(max(x) + m, 110), max(max(y) + m, 70))
        self.update()

    def fit(self):
        a, b, c, d = self.box; w, h = self.width() - 90, self.height() - 60; self.k = max(0.2, min(w / (c - a), h / (d - b))); self.o = (20 + w / 2 - (a + c) / 2 * self.k, 38 + h / 2 - (b + d) / 2 * self.k)

    def px(self, x, y):
        return QtCore.QPointF(self.o[0] + x * self.k, self.o[1] + y * self.k)

    def cm(self, p):
        return (p.x() - self.o[0]) / self.k, (p.y() - self.o[1]) / self.k

    def paintEvent(self, _e):
        if self.drag is None:
            self.fit()
        p = QtGui.QPainter(self); p.setRenderHints(QtGui.QPainter.RenderHint.Antialiasing | QtGui.QPainter.RenderHint.SmoothPixmapTransform); C = QtGui.QColor; p.fillRect(self.rect(), C(B.PANEL)); p.setPen(C(B.MUTED)); p.drawText(QtCore.QRectF(0, 6, self.width() - 60, 20), Qt.AlignmentFlag.AlignCenter, t("▲  колонки и экран", "▲  speakers and screen"))
        if self.img is not None:
            a, b, c, d = self.rect_; p.drawImage(QtCore.QRectF(self.px(a, b), self.px(c, d)), self.img)
        for i, q in enumerate(self.pts):                # distances to the nearest neighbour
            if len(self.pts) > 1:
                d, j = min((np.hypot(q[2] - r[2], q[3] - r[3]), j) for j, r in enumerate(self.pts) if j != i)
                if i < j or min((np.hypot(self.pts[j][2] - r[2], self.pts[j][3] - r[3]), n) for n, r in enumerate(self.pts) if n != j)[1] != i:
                    r = self.pts[j]; a, b = self.px(q[2], q[3]), self.px(r[2], r[3]); p.setPen(QtGui.QPen(C(B.CROSS), 1, Qt.PenStyle.DotLine)); p.drawLine(a, b); m = (a + b) / 2; s = f"{d:.0f}"; w = p.fontMetrics().horizontalAdvance(s) + 8; z = QtCore.QRectF(m.x() - w / 2, m.y() - 9, w, 18); p.setPen(Qt.PenStyle.NoPen); p.setBrush(C(B.TIPBG)); p.drawRoundedRect(z, 4, 4); p.setPen(C(B.FG)); p.drawText(z, Qt.AlignmentFlag.AlignCenter, s)
        for i, n, x, y, kind, ok in self.pts:
            c = self.px(x, y); r = 9 if kind != "extra" else 6; p.setPen(QtGui.QPen(C(B.FG if i == self.sel else B.BG), 2)); p.setBrush(C(B.LIME if kind == "mlp" else B.CURVES[0] if kind == "seat" else B.CROSS) if ok else C(B.PANEL))
            if not ok:
                p.setPen(QtGui.QPen(C(B.WARN), 2))
            p.drawEllipse(c, r, r); p.setPen(C(B.FG)); f = p.fontMetrics(); w = f.horizontalAdvance(n) + 8; z = QtCore.QRectF(c.x() - w / 2, c.y() + r + 3, w, 17); p.setBrush(C(B.TIPBG)); p.save(); p.setPen(Qt.PenStyle.NoPen); p.drawRoundedRect(z, 4, 4); p.restore(); p.drawText(z, Qt.AlignmentFlag.AlignCenter, n)
        if self.scale_:
            lo, hi, unit, lut = self.scale_; x = self.width() - 56; y0, h = 44, self.height() - 84
            for j in range(int(h)):
                p.fillRect(QtCore.QRectF(x, y0 + j, 12, 1.5), C(*[int(v) for v in lut[int((1 - j / h) * (len(lut) - 1))][:3]]))
            p.setPen(C(B.FG)); [p.drawText(QtCore.QRectF(x - 24, y0 + (1 - u) * h - 9 + (-12 if u == 1 else 12 if u == 0 else 0), 78, 18), Qt.AlignmentFlag.AlignCenter if u in (0, 1) else Qt.AlignmentFlag.AlignRight, f"{lo + (hi - lo) * u:.0f}" + (f" {unit}" if u == 1 else "")) for u in (0, 1)]
        p.end()

    def hit(self, pos):
        return next((q for q in reversed(self.pts) if (self.px(q[2], q[3]) - pos).manhattanLength() < 20), None)

    def mousePressEvent(self, e):
        q = self.hit(e.position())
        if q and e.button() == Qt.MouseButton.LeftButton:
            self.drag = q[0]; self.sel = q[0]; self.picked.emit(q[0]); self.update()

    def mouseMoveEvent(self, e):
        x, y = self.cm(e.position())
        if self.drag:
            x, y = round(x / 5) * 5, round(y / 5) * 5; self.pts = [(*q[:2], x, y, *q[4:]) if q[0] == self.drag else q for q in self.pts]; self.update(); return
        s = self.read(x, y) if self.read else ""; self.setCursor(Qt.CursorShape.OpenHandCursor if self.hit(e.position()) else Qt.CursorShape.ArrowCursor)
        W.QToolTip.showText(e.globalPosition().toPoint(), s, self) if s else W.QToolTip.hideText()

    def mouseReleaseEvent(self, _e):
        if self.drag:
            q = next(q for q in self.pts if q[0] == self.drag); self.drag = None; self.moved.emit(q[0], q[2], q[3])


class ZoneView(W.QWidget):
    def __init__(self, app):
        super().__init__(); self.app = app; h = W.QHBoxLayout(self); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(8); self.lock = True
        f, a = B.frame(None, (10, 8, 10, 8)); h.addWidget(f, 1); self.kind = Segments([("lv", t("Громкость на частоте", "Level at a frequency")), ("flat", t("Неровность баса", "Bass unevenness")), ("diff", t("Отличие от главного места", "Difference from the main seat"))], "lv"); self.kind.changed.connect(lambda _k: self.draw()); a.addLayout(row(self.kind, None, ask(app, "place"))); self.plan = Plan(); self.plan.moved.connect(self.move_); self.plan.picked.connect(self.pick); a.addWidget(self.plan, 1)
        self.sl = B.Slider(Qt.Orientation.Horizontal); self.sl.setRange(0, 100); self.sl.setValue(45); self.sl.valueChanged.connect(lambda _v: self.draw()); self.fl = label("", "h"); self.fl.setMinimumWidth(70); self.w1 = W.QWidget(); r = row(label(t("Частота", "Frequency"), "muted"), self.sl, self.fl); r.setContentsMargins(0, 0, 0, 0); self.w1.setLayout(r); a.addWidget(self.w1); self.note = label("", "muted", True); a.addWidget(self.note)
        f, a = B.frame(t("Точки", "Positions"), (12, 10, 12, 12)); f.setFixedWidth(290); h.addWidget(f); a.addWidget(label(t("Эксперимент. Расставьте точки на схеме так, как стоял микрофон: числа между ними — сантиметры.", "Experimental. Place the points as the microphone stood: the numbers between them are centimeters."), "muted", True)); self.list = W.QListWidget(); self.list.setStyleSheet(f"background: {B.FIELD}; border: 1px solid {B.LINE}; border-radius: 6px;"); self.list.currentRowChanged.connect(self.from_list); a.addWidget(self.list, 1)
        self.x, self.y = num(0, -600, 600, 0, t(" см", " cm"), 5), num(0, -600, 600, 0, t(" см", " cm"), 5); [q.valueChanged.connect(lambda _v: self.typed()) for q in (self.x, self.y)]; a.addLayout(row(label(t("Вправо", "Right"), "muted"), self.x, spacing=6)); a.addLayout(row(label(t("Назад", "Back"), "muted"), self.y, spacing=6)); self.ex = check(t("Дополнительная точка", "Extra position"), fn=lambda _=0: self.typed(), tip=t("Нужна только для карты. В обычном расчёте не участвует, пока на «Оптимизации» не включено «Оптимизировать зону».", "For the map only. Not used in a normal run unless “Optimize the zone” is on in Optimization.")); a.addWidget(self.ex)
        a.addLayout(row(button(t("Добавить точку", "Add a position"), self.add, "go"), None)); a.addLayout(row(button(t("Замерить на «Микрофоне»", "Measure on Microphone"), self.go), None)); self.opt = check(t("Оптимизировать зону", "Optimize the zone"), fn=lambda _=0: self.zone_on(), tip=t("Расчёт на «Оптимизации» будет ровнять все точки сразу", "The run on Optimization will even out all positions at once")); a.addWidget(self.opt); self.lock = False; self.cur = None

    @property
    def p(self):
        return self.app.project

    def refresh(self, prm):
        """prm: filters of a scenario or None (no filters)."""
        p = self.p; self.prm = prm; self.lock = True; self.xy = Z.layout(p.positions); ids = [q["id"] for q in p.positions]; self.cur = self.cur if self.cur in ids else (p.mlp_id() or (ids[0] if ids else None)); self.have = {}
        for q in p.positions:
            ms = [p.find(q["id"], f"sub:{s['id']}") for s in p.subs]
            if all(ms) and all(m.meta.get("has_phase", True) for m in ms):
                self.have[q["id"]] = ms
        self.list.blockSignals(True); self.list.clear(); self.list.addItems([self.app.pos_title(q["id"]) + (t(" · доп.", " · extra") if q.get("extra") else "") + ("" if q["id"] in self.have else t(" · нет замеров", " · not measured")) for q in p.positions]); self.list.setCurrentRow(ids.index(self.cur) if self.cur else -1); self.list.blockSignals(False)
        q = p.pos(self.cur) if self.cur else None; [w.setEnabled(q is not None) for w in (self.x, self.y, self.ex)]
        if q:
            self.x.setValue(self.xy[self.cur][0]); self.y.setValue(self.xy[self.cur][1]); self.ex.setChecked(bool(q.get("extra"))); self.ex.setEnabled(not q.get("mlp"))
        self.opt.setChecked(bool(p.settings.use_zone)); self.lock = False; self.solve(); self.draw()

    def solve(self):
        """Pressure of the sum at the measured positions and on a grid around them."""
        s = self.p.settings; self.G = None; ids = list(self.have)
        if len(ids) < 2:
            return
        ms = [m for i in ids for m in self.have[i]]; lo, hi = max(s.f_lo, max(m.freq[0] for m in ms)), min(s.f_hi, min(m.freq[-1] for m in ms))
        if hi <= lo * 1.1:
            return
        self.f = dsp.log_grid(lo, hi, 24); cons = self.p.cons_list(); P = np.array([O.predict(self.have[i], self.prm, cons, self.f, with_hp=self.prm is not None) for i in ids]); xy = np.array([self.xy[i] for i in ids]); R = Z.REACH; a, b, c, d = xy[:, 0].min() - R, xy[:, 1].min() - R, xy[:, 0].max() + R, xy[:, 1].max() + R; st = max(2.5, max(c - a, d - b) / 100); X, Y = np.arange(a, c + st, st), np.arange(b, d + st, st); q = np.stack(np.meshgrid(X, Y), -1).reshape(-1, 2)
        if len(np.unique(xy.round(1), axis=0)) < len(xy):
            self.G = "same"; return
        self.G = dict(X=X, Y=Y, st=st, ok=Z.near(xy, q), rect=(a - st / 2, b - st / 2, X[-1] + st / 2, Y[-1] + st / 2), H=Z.field(xy, P, self.f, q), P=P, ids=ids, fok=Z.f_ok(xy)); L = 10 * np.log10(np.abs(self.G["H"]) ** 2 + 1e-20); T = O.target_curve(self.f, s); S = dsp.smoothing_matrix(self.f, 6); self.G["L"] = 10 * np.log10(np.abs(self.G["H"]) ** 2 @ S.T + 1e-20); e = self.G["L"] - T; self.G["flat"] = np.sqrt(((e - e.mean(1, keepdims=True)) ** 2).mean(1)); self.G["raw"] = L
        LP = 10 * np.log10(np.abs(P) ** 2 @ S.T + 1e-20); m = self.p.mlp_id(); ref = LP[ids.index(m)] if m in ids else LP.mean(0); self.G["diff"] = np.abs(self.G["L"] - ref).mean(1)

    def draw(self):
        p = self.p; g = self.G; k = self.kind.value; pts = [(q["id"], q["name"], *self.xy[q["id"]], "mlp" if q.get("mlp") else "extra" if q.get("extra") else "seat", q["id"] in self.have) for q in p.positions]; self.plan.sel = self.cur; self.w1.setVisible(k == "lv")
        if not isinstance(g, dict):
            self.plan.show_(pts, None, None, None, None); self.fl.setText(""); self.note.setText(t("Две точки стоят на одном месте: разведите их.", "Two positions are at the same spot: move them apart.") if g == "same" else t("Нужны замеры всех сабов с фазой хотя бы в двух точках. Для карты лучше 5–9 точек через 40–60 см.", "All subs must be measured with phase at two positions or more. For a map, 5–9 positions 40–60 cm apart are better.")); return
        f = self.f; i = int(round(self.sl.value() / 100 * (len(f) - 1))); hz, db = t("Гц", "Hz"), t("дБ", "dB"); self.fl.setText(f"{f[i]:.0f} {hz}"); v = dict(lv=lambda: g["raw"][:, i], flat=lambda: g["flat"], diff=lambda: g["diff"])[k](); ok = g["ok"]
        if k == "lv":
            hi = float(np.ceil(v[ok].max())); lo = min(hi - 12, float(np.floor(np.percentile(v[ok], 2)))); lo = max(lo, hi - 30)
        else:
            lo, hi = 0.0, max(6.0, float(np.ceil(v[ok].max())))
        lut = np.array([np.interp(np.linspace(0, 1, 256), np.linspace(0, 1, len(B.HEAT)), [c[j] for c in B.HEAT]) for j in range(3)]).T; lut = lut if k == "lv" else lut[::-1]; n = np.clip((v - lo) / (hi - lo) * 255, 0, 255).astype(int); im = np.zeros((len(v), 4), np.uint8); im[:, :3] = lut[n]; im[:, 3] = np.where(ok, 235, 0); im = im.reshape(len(g["Y"]), len(g["X"]), 4).copy(); q = QtGui.QImage(im.data, im.shape[1], im.shape[0], 4 * im.shape[1], QtGui.QImage.Format.Format_RGBA8888).copy()

        def read(x, y):
            a, b = int(round((x - g["X"][0]) / g["st"])), int(round((y - g["Y"][0]) / g["st"]))
            if not (0 <= a < len(g["X"]) and 0 <= b < len(g["Y"])) or not ok[b * len(g["X"]) + a]:
                return ""
            j = b * len(g["X"]) + a; return f"{v[j]:.1f} {db}"
        self.plan.show_(pts, q, g["rect"], (lo, hi, db, lut), read); s = float(v[ok].max() - v[ok].min()); x = {"lv": t(f"По зоне громкость на {f[i]:.0f} Гц меняется на {s:.0f} дБ: светлое громче, тёмное — провал.", f"At {f[i]:.0f} Hz the level varies by {s:.0f} dB over the zone: light is louder, dark is a dip."), "flat": t(f"Насколько неровен бас в каждом месте: от {v[ok].min():.1f} до {v[ok].max():.1f} дБ. Светлое — ровнее.", f"How uneven the bass is at each spot: {v[ok].min():.1f} to {v[ok].max():.1f} dB. Lighter is flatter."), "diff": t("Насколько бас отличается от главного места в среднем. Светлое — так же.", "How much the bass differs from the main seat on average. Light means the same.")}[k]
        if g["fok"] < f[-1]:
            x += " " + t(f"Точки стоят редко: выше {g['fok']:.0f} Гц карта между ними — догадка.", f"The positions are far apart: above {g['fok']:.0f} Hz the map between them is a guess.")
        if len(g["ids"]) < 5:
            x += " " + t("Точек мало, карта приблизительная.", "Few positions, so the map is rough.")
        self.note.setText(x)

    # ---- edits
    def save_xy(self):
        """The default layout becomes explicit: otherwise moving one position could shift the others."""
        for q in self.p.positions:
            q["xy"] = [float(v) for v in self.xy[q["id"]]]

    def move_(self, i, x, y):
        self.save_xy(); self.p.pos(i)["xy"] = [float(x), float(y)]; self.cur = i; self.app.touch(); self.refresh(self.prm)

    def pick(self, i):
        self.cur = i; self.list.blockSignals(True); self.list.setCurrentRow([q["id"] for q in self.p.positions].index(i)); self.list.blockSignals(False); q = self.p.pos(i); self.lock = True; self.x.setValue(self.xy[i][0]); self.y.setValue(self.xy[i][1]); self.ex.setChecked(bool(q.get("extra"))); self.ex.setEnabled(not q.get("mlp")); self.lock = False

    def from_list(self, r):
        if 0 <= r < len(self.p.positions):
            self.pick(self.p.positions[r]["id"]); self.plan.sel = self.cur; self.plan.update()

    def typed(self):
        if self.lock or not self.cur:
            return
        self.save_xy(); q = self.p.pos(self.cur); q["xy"] = [self.x.value(), self.y.value()]; was = bool(q.get("extra")); q["extra"] = self.ex.isChecked()
        if was != q["extra"]:
            return QtCore.QTimer.singleShot(0, self.app.changed)
        self.app.touch(); self.refresh(self.prm)

    def add(self):
        p = self.p; self.save_xy(); i = p.add_position(); q = p.pos(i)
        if not q.get("mlp"):
            q["extra"] = True
        q["xy"] = list(Z.layout(p.positions)[i]); self.cur = i; QtCore.QTimer.singleShot(0, self.app.changed)

    def go(self):
        m = self.app.pages["mic"]; m.kind.set("meas"); self.app.show_page("mic", True); ids = [q["id"] for q in self.p.positions]
        if self.cur in ids:
            m.pos.setCurrentIndex(ids.index(self.cur))

    def zone_on(self):
        if not self.lock:
            self.p.settings.use_zone = self.opt.isChecked(); QtCore.QTimer.singleShot(0, self.app.changed)
