"""Editing the filters by hand: handles on the chart, fields, locks, undo. The response of the system stays on the other half of the page.

The editor keeps its own list of bands: a band may be switched off or locked, and a scenario has no place for that. The scenario gets only what plays now.
The original is never touched: the first change makes a copy."""
from __future__ import annotations

import copy
import math

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets as W
from PySide6.QtCore import Qt

from subopt import device, dsp, optimizer as O
from subopt.export import biquads
from subopt.i18n import tr
from subopt.minidsp_cli import PEQ_SLOTS
from . import base as B
from .chart import Chart, param
from .base import t, label, button, row, check, num, frame, Segments

F0, F1 = 10.0, 400.0


def model_of(params):
    """Settings of a scenario → what the editor holds: one channel per sub, the shared filters last."""
    band = lambda q: [dict(kind="ap", f=float(f), g=0.0, q=float(z), on=True, lock=False) for f, z in q.get("allpass", ())] + [dict(kind="peq", f=float(f), g=float(g), q=float(z), on=True, lock=False) for f, g, z in q.get("peq", ()) if abs(g) >= 0.05]
    return [dict(delay=float(p["delay_ms"]), invert=bool(p["invert"]), gain=float(p.get("gain_db", 0.0)), lock=dict(delay=False, invert=False, gain=False), bands=band(p)) for p in params] + [dict(bands=band(O.common_of(params) or {}))]


def params_of(m):
    """What plays now."""
    eq = lambda c: dict(allpass=[(round(b["f"], 1), round(b["q"], 2)) for b in c["bands"] if b["on"] and b["kind"] == "ap"], peq=[(round(b["f"], 3), round(b["g"], 3), round(b["q"], 3)) for b in c["bands"] if b["on"] and b["kind"] == "peq"])
    return O.with_common([dict(delay_ms=round(c["delay"], 3), invert=c["invert"], gain_db=round(c["gain"], 3), **eq(c)) for c in m[:-1]], eq(m[-1]))


def same(a, b):
    """Two sets of settings play alike."""
    f = lambda prm: [(round(p["delay_ms"], 2), bool(p["invert"]), round(p.get("gain_db", 0.0), 1), [tuple(np.round(x, 2)) for x in p["allpass"]], [tuple(np.round(x, 2)) for x in p["peq"] if abs(x[1]) >= 0.05]) for p in prm] + [[[tuple(np.round(x, 2)) for x in (O.common_of(prm) or {}).get(k, [])] for k in ("allpass", "peq")]]
    return len(a) == len(b) and f(a) == f(b)


class Dot(pg.TargetItem):
    """Handle of one band. Drag: frequency and gain; wheel: Q; right click: its own menu."""

    def __init__(self, ed, i, pos, color, chosen, on, lock):
        c = QtGui.QColor(color); face = QtGui.QColor(c if chosen else B.PANEL); c.setAlphaF(1.0 if on else 0.4)
        super().__init__(pos=pos, size=17 if chosen else 14, symbol="s" if lock else "o", pen=pg.mkPen(c, width=2.4), hoverPen=pg.mkPen(B.FG, width=2.4), brush=pg.mkBrush(face), hoverBrush=pg.mkBrush(c), movable=True)
        self.ed, self.i = ed, i; self.setZValue(40 if chosen else 30); self.setCursor(Qt.CursorShape.SizeAllCursor)

    def mouseDragEvent(self, ev):
        if ev.button() != Qt.MouseButton.LeftButton or not self.ed.may():
            return ev.ignore()
        ev.accept(); vb = self.getViewBox()
        if ev.isStart():
            self.shift = self.pos() - vb.mapSceneToView(ev.buttonDownScenePos()); self.ed.grab(self.i)
        q = vb.mapSceneToView(ev.scenePos()) + self.shift; self.ed.dragged(self.i, 10 ** q.x(), q.y(), ev.isFinish())

    def mouseClickEvent(self, ev):
        ev.accept(); self.ed.choose(self.i)
        if ev.button() == Qt.MouseButton.RightButton:
            self.ed.band_menu(self.i)

    def wheelEvent(self, ev):
        ev.accept(); self.ed.wheel(self.i, ev.delta() / 120)


def lock_icon(on):
    """A padlock drawn with the pen: open or closed."""
    pm = QtGui.QPixmap(32, 32); pm.fill(Qt.GlobalColor.transparent); p = QtGui.QPainter(pm); p.setRenderHint(p.RenderHint.Antialiasing); c = QtGui.QColor(B.ACC if on else B.MUTED); p.setPen(QtGui.QPen(c, 3)); a = QtGui.QPainterPath(QtCore.QPointF(10, 16)); a.lineTo(10, 11); a.arcTo(QtCore.QRectF(10, 4, 12, 13), 180, -180)
    a.lineTo(22, 16 if on else 11); p.drawPath(a); p.setPen(Qt.PenStyle.NoPen); p.setBrush(c); p.drawRoundedRect(QtCore.QRectF(6, 15, 20, 13), 3, 3); p.end(); return QtGui.QIcon(pm)


class ManualEdit(W.QWidget):
    def __init__(self, page):
        super().__init__(); self.pg_ = page; self.m = []; self.k = 0; self.i = -1; self.past = []; self.next = []; self.before = None; self.hold = False; self.prob = None; self.dots = []; self.why = ""
        v = W.QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); box, b = frame(None, (10, 8, 10, 8)); v.addWidget(box)
        self.b_undo = button("↶", self.undo, tip=t("Отменить, Ctrl+Z", "Undo, Ctrl+Z")); self.b_redo = button("↷", self.redo, tip=t("Повторить, Ctrl+Shift+Z", "Redo, Ctrl+Shift+Z")); [x.setFixedWidth(34) for x in (self.b_undo, self.b_redo)]
        self.b_rest = button(t("Довести остальное", "Fill in the rest"), self.rest, tip=t("Программа подберёт всё, что не закреплено замком, а закреплённое оставит как есть. Общий PEQ при этом не меняется.", "The program finds everything that is not locked and leaves the locked settings as they are. The shared PEQ does not change."))
        self.title = label(t("Фильтры вручную", "Filters by hand"), "h"); b.addLayout(row(self.title, None, self.b_undo, self.b_redo, self.b_rest, button(t("Готово", "Done"), lambda: page.manual(False), "go")))
        self.tabs = W.QHBoxLayout(); b.addLayout(self.tabs); self.seg = None
        sp = W.QSplitter(Qt.Orientation.Vertical); sp.setHandleWidth(4); b.addWidget(sp, 1); self.ch = Chart(t("дБ", "dB"), t("дБ", "dB"), key="manual"); self.ph = Chart("°", "°", 0, master=self.ch); self.ph.setXLink(self.ch); self.ch.links, self.ph.links = [self.ph], [self.ch]; sp.addWidget(self.ch); sp.addWidget(self.ph); sp.setSizes([330, 130]); sp.setStretchFactor(0, 3); sp.setStretchFactor(1, 1)
        self.ch.on_change = self.draw; self.ch.params = self.offers; self.ph.setMouseEnabled(y=False); [c.scene().sigMouseClicked.connect(self.click) for c in (self.ch, self.ph)]
        hz, db, ms = t(" Гц", " Hz"), t(" дБ", " dB"), t(" мс", " ms"); self.lk = {}
        self.delay = num(0, 0, 80, 2, ms, 0.1, w=104); self.gain = num(0, -40, 12, 1, db, 0.5, w=98); self.inv = check(t("Инверсия", "Inverted")); self.chan = W.QWidget(); r = row(label(t("Задержка", "Delay"), "muted"), self.delay, self.lock_b("delay"), label("Gain", "muted"), self.gain, self.lock_b("gain"), self.inv, self.lock_b("invert"), None, spacing=6); r.setContentsMargins(0, 0, 0, 0); self.chan.setLayout(r); b.addWidget(self.chan)
        self.what = label("", "muted"); self.f, self.g, self.q = num(50, F0, F1, 1, hz, 0.5, w=98), num(0, -40, 24, 1, db, 0.5, w=92), num(3, 0.1, 50, 2, "", 0.1, w=80); self.on = check(t("Вкл", "On")); self.lb = self.lock_b(None); self.b_del = button("✕", lambda: self.remove(self.i), tip=t("Удалить фильтр, Delete", "Delete the filter, Delete")); self.b_del.setFixedWidth(34)
        self.one = W.QWidget(); r = row(self.what, self.f, self.g, label("Q", "muted"), self.q, self.on, self.lb, self.b_del, None, spacing=6); r.setContentsMargins(0, 0, 0, 0); self.one.setLayout(r); b.addWidget(self.one)
        self.b_peq, self.b_ap = button("+ PEQ", lambda: self.add("peq")), button("+ All-pass", lambda: self.add("ap")); self.cnt = label("", "muted"); b.addLayout(row(self.b_peq, self.b_ap, self.cnt, None)); self.note = label("", "muted", True); self.note.setMinimumHeight(34); self.note.setAlignment(Qt.AlignmentFlag.AlignTop); b.addWidget(self.note)
        for x, key in ((self.delay, "delay"), (self.gain, "gain")):
            x.valueChanged.connect(lambda val, key=key: self.field(lambda c, _b: c.__setitem__(key, float(val))))
        self.inv.toggled.connect(lambda on: self.field(lambda c, _b: c.__setitem__("invert", bool(on)))); self.on.toggled.connect(lambda on: self.field(lambda _c, z: z.__setitem__("on", bool(on))))
        for x, key in ((self.f, "f"), (self.g, "g"), (self.q, "q")):
            x.valueChanged.connect(lambda val, key=key: self.field(lambda _c, z: z.__setitem__(key, float(val))))
        for k, fn in ((QtGui.QKeySequence.StandardKey.Delete, lambda: self.remove(self.i)),):
            QtGui.QShortcut(QtGui.QKeySequence(k), self, fn, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.tm = QtCore.QTimer(self); self.tm.setSingleShot(True); self.tm.timeout.connect(lambda: self.push(True)); self.late = QtCore.QTimer(self); self.late.setSingleShot(True); self.late.timeout.connect(self.settle)

    def lock_b(self, key):
        x = W.QToolButton(); x.setObjectName("lock"); x.setCheckable(True); x.setIcon(lock_icon(False)); x.setIconSize(QtCore.QSize(16, 16)); x.setAutoRaise(True); x.setToolTip("<p>" + t("Закрепить: «Довести остальное» это не тронет", "Lock: “Fill in the rest” will leave it alone") + "</p>"); x.setAccessibleName(t("Закрепить", "Lock"))
        x.toggled.connect(lambda on, x=x: (x.setIcon(lock_icon(on)), self.field(lambda c, z: c["lock"].__setitem__(key, bool(on)) if key else z.__setitem__("lock", bool(on)), sound=False)))
        if key:
            self.lk[key] = x
        return x

    # ---- loading
    p = property(lambda self: self.pg_.p)

    def may(self):
        return bool(self.m) and not self.pg_.busy()

    def problem(self):
        p = self.p; ids, mp = p.opt_inputs(); self.prob = None; self.why = ""
        try:
            self.prob = O.Problem(mp, ids, [x["id"] for x in p.subs], p.mlp_id(), p.cons_list(), p.settings, p.pos_weights()) if ids else None
        except (ValueError, KeyError) as e:
            self.why = tr(str(e))

    def load(self):
        """The chosen scenario, or a clean sheet."""
        s = self.pg_.scn(); prm = s["params"] if s else O.identity_params(len(self.p.subs)); m = (s or {}).get("manual"); self.problem()
        if self.m and same(params_of(self.m), prm) and len(self.m) == len(self.p.subs) + 1:
            pass                                    # our own change has come back
        else:
            self.m = copy.deepcopy(m) if m and len(m) == len(prm) + 1 and same(params_of(m), prm) else model_of(prm); self.past, self.next = [], []; self.i = -1
        names = [(str(j), x["name"]) for j, x in enumerate(self.p.subs)] + ([(str(len(self.p.subs)), t("Общие", "Shared"))] if self.p.settings.common or self.m[-1]["bands"] else []); self.k = min(self.k, len(names) - 1)
        if self.seg is None or [x.text() for x in self.seg.btn.values()] != [n for _k, n in names]:
            B.clear_layout(self.tabs); self.seg = Segments(names, str(self.k)); self.seg.changed.connect(lambda k: self.channel(int(k))); self.tabs.addWidget(self.seg); self.tabs.addStretch(1)
        self.show_all()

    def channel(self, k):
        self.k = k; self.i = -1; self.ch.zoomed = False; self.show_all()

    def cur(self):
        return self.m[self.k]

    def band(self):
        z = self.cur()["bands"] if self.m else []; return z[self.i] if 0 <= self.i < len(z) else None

    def colour(self):
        return B.sub_color(self.p, self.k) if self.k < len(self.p.subs) else B.WARN

    # ---- changes
    def mark(self):
        """Remember the state before a change."""
        self.past = (self.past + [copy.deepcopy(self.m)])[-100:]; self.next = []

    def field(self, fn, sound=True):
        """A number was typed or a switch was clicked. sound: it changes what plays."""
        if self.hold or not self.may() or fn is None:
            return
        self.mark(); z = self.band(); fn(self.cur(), z if z is not None else {}); self.fit(); self.push() if sound else self.store(); self.show_all()

    def fit(self):
        """A Generic EQ has its own steps: the values jump to the nearest ones."""
        if self.prob is None or not self.prob.dev:
            return
        try:
            a = params_of(self.m); b = O.snapped(self.prob, a)
        except ValueError:
            return
        for c, p in zip(self.m, b):
            c["delay"], c["gain"] = p["delay_ms"], p["gain_db"]; it = {"ap": iter(p["allpass"]), "peq": iter(p["peq"])}
            for z in c["bands"]:
                if z["on"]:
                    x = next(it[z["kind"]]); z["f"], z["q"] = x[0], x[-1]; z["g"] = x[1] if z["kind"] == "peq" else 0.0

    def grab(self, i):
        self.mark(); self.i = i

    def dragged(self, i, f, g, last):
        z = self.cur()["bands"][i]; z["f"] = round(min(F1, max(F0, f)), 1)
        if z["kind"] == "peq":
            z["g"] = round(min(24.0, max(-40.0, g)), 1)
        if last:
            self.tm.stop(); self.fit(); self.push(); self.soon()
        else:
            self.fields(); self.draw_live()
            if not self.tm.isActive():
                self.tm.start(25)

    def wheel(self, i, n):
        if not self.may():
            return
        if not self.late.isActive() or self.i != i:
            self.mark()
        self.i = i; z = self.cur()["bands"][i]; z["q"] = round(min(50.0, max(0.1, z["q"] * 1.12 ** n)), 2); self.late.start(350); self.push(True); self.soon()

    def settle(self):
        """The wheel has stopped."""
        self.fit(); self.push(); self.show_all()

    def soon(self):
        """Redraw after the event of the dot itself has ended: the redraw replaces the dots."""
        QtCore.QTimer.singleShot(0, self.show_all)

    def choose(self, i):
        self.i = i; self.soon()

    def add(self, kind, f=None, g=None):
        if not self.may():
            return
        if f is None:                               # into the widest free place of the range
            s = self.p.settings; x = sorted([s.f_lo, s.f_hi] + [b["f"] for b in self.cur()["bands"] if s.f_lo < b["f"] < s.f_hi]); a = max(range(len(x) - 1), key=lambda n: x[n + 1] / x[n]); f = math.sqrt(x[a] * x[a + 1])
        self.mark(); z = self.cur()["bands"]; z.append(dict(kind=kind, f=round(min(F1, max(F0, f)), 1), g=round(min(24.0, max(-40.0, -3.0 if g is None else g)), 1) if kind == "peq" else 0.0, q=4.0 if kind == "peq" else 1.5, on=True, lock=False)); self.i = len(z) - 1; self.fit(); self.push(); self.show_all()

    def remove(self, i):
        z = self.cur()["bands"] if self.m else []
        if self.may() and 0 <= i < len(z):
            self.mark(); z.pop(i); self.i = -1; self.push(); self.show_all()

    def undo(self):
        if self.past and self.may():
            self.next.append(self.m); self.m = self.past.pop(); self.i = min(self.i, len(self.cur()["bands"]) - 1); self.push(); self.show_all()

    def redo(self):
        if self.next and self.may():
            self.past.append(self.m); self.m = self.next.pop(); self.i = min(self.i, len(self.cur()["bands"]) - 1); self.push(); self.show_all()

    def store(self):
        """Only the locks changed: the sound is the same, so a copy of the scenario is not needed yet."""
        s = self.pg_.scn()
        if s and "manual" in s:
            s["manual"] = copy.deepcopy(self.m); self.pg_.app.touch()

    def push(self, live=False):
        self.pg_.by_hand(params_of(self.m), copy.deepcopy(self.m), self.prob, live)

    # ---- the program does the rest
    def locks(self):
        """Settings that are switched off do not take part, so their locks are left out."""
        return [dict(c["lock"], allpass=[b["lock"] for b in c["bands"] if b["on"] and b["kind"] == "ap"], peq=[b["lock"] for b in c["bands"] if b["on"] and b["kind"] == "peq"]) for c in self.m[:-1]]

    def rest(self):
        if self.pg_.busy():
            return self.pg_.stop_ev.set()
        if self.prob is None:
            return self.pg_.app.say(self.why or t("Нет замеров всех сабов на главном месте", "The main seat needs all subs measured"))
        prm, lk = params_of(self.m), self.locks(); pr = self.prob; self.pg_.fill_rest(lambda **k: O.fill(pr, prm, lk, **k)); self.show_all()

    def filled(self, params):
        """The rest was found: locked and switched off bands stay what they were."""
        self.mark(); old = self.m; new = model_of(params); new[-1] = old[-1]
        for a, b in zip(old[:-1], new[:-1]):
            b["lock"] = a["lock"]
            for z in a["bands"]:
                if not z["on"]:
                    b["bands"].append(z)
                elif z["lock"]:
                    k = min((x for x in b["bands"] if x["kind"] == z["kind"] and not x["lock"]), key=lambda x: abs(math.log(x["f"] / z["f"])) + abs(x["g"] - z["g"]) + abs(x["q"] - z["q"]), default=None)
                    if k is not None:
                        k["lock"] = True
        self.m = new; self.i = -1; self.push(); self.show_all()

    # ---- limits
    def over(self, params=None):
        """What goes beyond the limits of the subs or of the device: [(does not fit at all, text)]."""
        prm = params or params_of(self.m); cons = self.p.cons_list(); f = dsp.log_grid(F0, 250, 48); dev = device.active(self.p.settings); out = []; com = O.common_of(prm); d = t("дБ", "dB"); shared = bool(self.p.settings.common)
        for s, p, c, z in zip(self.p.subs, prm if shared else O.fold(prm), cons, self.p.with_trim(prm)):
            n = s["name"]; E = 20 * np.log10(np.abs(O.eq_resp(p, f) * (O.eq_resp(com, f) if shared else 1)) + 1e-9); i = int(np.argmax(E)); low = f < c.noboost_below
            if E[i] > c.max_boost + 0.1:
                out.append((False, t(f"{n}: подъём {E[i]:.1f} {d} на {f[i]:.0f} Гц, предел {c.max_boost:g}.", f"{n}: boost of {E[i]:.1f} {d} at {f[i]:.0f} Hz, the limit is {c.max_boost:g}.")))
            if low.any() and E[low].max() > 0.5:
                out.append((False, t(f"{n}: подъём ниже {c.noboost_below:g} Гц, там сабу опасно.", f"{n}: a boost below {c.noboost_below:g} Hz, dangerous for the sub.")))
            if p["delay_ms"] > c.delay_max + 1e-6:
                out.append((False, t(f"{n}: задержка больше предела {c.delay_max:g} мс.", f"{n}: the delay is above the limit of {c.delay_max:g} ms.")))
            if dev:
                k, a = len(p["peq"]), len(p["allpass"])
                if k > dev["n_peq"] or a > dev["n_ap"]:
                    out.append((True, t(f"{n}: {k} PEQ и {a} all-pass, а в «{dev['name']}» {dev['n_peq']} и {dev['n_ap']}.", f"{n}: {k} PEQ and {a} all-pass, but “{dev['name']}” has {dev['n_peq']} and {dev['n_ap']}.")))
            else:
                k = len(biquads(p, 96000, c))
                if k > PEQ_SLOTS:
                    out.append((True, t(f"{n}: фильтров {k}, а на выходе miniDSP места на {PEQ_SLOTS}. Загрузить не получится.", f"{n}: {k} filters, but a miniDSP output holds {PEQ_SLOTS}. This cannot be uploaded.")))
                if z["gain_db"] > 6:
                    out.append((True, t(f"{n}: gain выше +6 {d} в miniDSP не загружается.", f"{n}: a gain above +6 {d} cannot be uploaded to the miniDSP.")))
        if shared and com:
            k, top = len(com["peq"]) + len(com["allpass"]), int(self.p.settings.common.get("n", 10))
            if k > top:
                out.append((True, t(f"Общих фильтров {k}, а места на {top}.", f"{k} shared filters, but there is room for {top}.")))
        return out

    # ---- view
    def show_all(self):
        self.fields(); self.draw()

    def fields(self):
        if not self.m:
            return
        self.hold = True; c = self.cur(); z = self.band(); own = "delay" in c; run = self.pg_.busy(); self.chan.setVisible(own); free = lambda *w: [x.setEnabled(not run) for x in w]
        if own:
            self.delay.setValue(c["delay"]); self.gain.setValue(c["gain"]); self.inv.setChecked(c["invert"]); [x.setChecked(c["lock"][k]) for k, x in self.lk.items()]
        self.one.setEnabled(z is not None and not run); self.what.setText({"peq": "PEQ", "ap": "All-pass"}[z["kind"]] if z else t("Фильтр:", "Filter:"))
        if z:
            self.f.setValue(z["f"]); self.g.setValue(z["g"]); self.q.setValue(z["q"]); self.on.setChecked(z["on"]); self.lb.setChecked(z["lock"])
        self.g.setVisible(not z or z["kind"] == "peq"); free(self.chan, self.b_peq, self.b_ap); self.b_undo.setEnabled(bool(self.past) and not run); self.b_redo.setEnabled(bool(self.next) and not run); self.b_rest.setText(t("Остановить", "Stop") if run else t("Довести остальное", "Fill in the rest"))
        n = [b for b in c["bands"] if b["on"]]; self.cnt.setText(t(f"PEQ: {sum(b['kind'] == 'peq' for b in n)}, all-pass: {sum(b['kind'] == 'ap' for b in n)}", f"PEQ: {sum(b['kind'] == 'peq' for b in n)}, all-pass: {sum(b['kind'] == 'ap' for b in n)}")); self.hold = False
        if not run:
            x = self.over(); self.note.setText(" ".join(a for _b, a in x) if x else self.why or t("Тяните точки: влево-вправо — частота, вверх-вниз — усиление, колесо над точкой — Q.", "Drag the dots: left and right for frequency, up and down for gain, the wheel over a dot for Q.")); self.note.setStyleSheet(f"color: {B.BAD if any(b for b, _a in x) else B.WARN};" if x else "")

    def draw_live(self):
        """While a dot is being dragged only the curves move: the dot itself must stay in the hand."""
        ch = self.ch; f = self.fr; c = self.cur(); E = self.eq_db(c); lx = np.log10(f); self.l_eq.setData(lx, E); z = self.band()
        if self.l_one is not None and z is not None and z["kind"] == "peq":
            self.l_one.setData(lx, 20 * np.log10(np.abs(O.eq_resp(dict(peq=[(z["f"], z["g"], z["q"])]), f)) + 1e-9))
        P = self.phase(c); self.l_ph.setData(lx, P)
        for i, d in self.dots:
            b = c["bands"][i]
            if i == self.i or b["kind"] == "ap":
                d.setPos(math.log10(b["f"]), b["g"] if b["kind"] == "peq" else float(np.interp(b["f"], f, P)))
        ch.lines = [(n, a, E if key == "eq" else y, col) for (n, a, y, col), key in zip(ch.lines, self.keys)]

    def eq_db(self, c):
        return 20 * np.log10(np.abs(O.eq_resp(dict(peq=[(b["f"], b["g"], b["q"]) for b in c["bands"] if b["on"] and b["kind"] == "peq"]), self.fr)) + 1e-9)

    def phase(self, c):
        """Phase of the all-pass filters alone, without breaks: every one turns by 360° in all."""
        g = np.concatenate([[1.0], self.fr]); return np.degrees(np.unwrap(np.angle(O.eq_resp(dict(allpass=[(b["f"], b["q"]) for b in c["bands"] if b["on"] and b["kind"] == "ap"]), g))))[1:]

    def draw(self):
        if not self.m:
            return
        ch, ph = self.ch, self.ph; ch.reset(); ph.reset(); self.dots = []; self.l_one = None; f = self.fr = dsp.log_grid(F0, 250, 48); c = self.cur(); s = self.p.settings; col = self.colour(); own = self.k < len(self.p.subs)
        name = self.p.subs[self.k]["name"] if own else t("Общие", "Shared"); E = self.eq_db(c); con = self.p.cons_list()[self.k] if own else None
        if con and (con.subsonic_hz or con.lt):
            ch.curve(f, E + 20 * np.log10(np.abs(O.fixed_resp(con, f)) + 1e-9), t("С сабсоником", "With the subsonic") if con.subsonic_hz else t("С Linkwitz transform", "With the Linkwitz transform"), col, 1.1, True, 0.55, key="fixed")
        for j, x in enumerate(self.p.subs + [None]):
            if j == self.k:
                self.l_eq = ch.curve(f, E, name, col, 2.6, z=4, key="common" if not own else f"sub:{x['id']}")
            elif x is not None or self.m[-1]["bands"]:
                ch.curve(f, self.eq_db(self.m[j]), x["name"] if x else t("Общие", "Shared"), B.sub_color(self.p, j) if x else B.WARN, 1.2, x is None, 0.45, key=f"sub:{x['id']}" if x else "common")
        z = self.band(); P = self.phase(c)
        if z and z["kind"] == "peq":
            y = 20 * np.log10(np.abs(O.eq_resp(dict(peq=[(z["f"], z["g"], z["q"])]), f)) + 1e-9); self.l_one = ch.curve(f, y, t("Этот фильтр", "This filter"), B.FG, 1.2, "dot", 0.7, z=3, key="one", silent=True); ch.band(f, np.zeros(len(f)), y, col, 0.10)
        self.keys = ["eq" if n == name else "" for n, *_x in ch.lines]; ch.curve(f, np.zeros(len(f)), "0", B.MUTED, 1.0, fixed=True, silent=True)
        if con:                                     # beyond the limits of this sub
            q = QtGui.QColor(B.WARN); q.setAlpha(20); r = lambda a, b, way, u=q: (lambda i: (i.setZValue(-6), ch.addItem(i, ignoreBounds=True)))(pg.LinearRegionItem((a, b), orientation=way, brush=pg.mkBrush(u), pen=pg.mkPen(None), movable=False))
            r(con.max_boost, 80, "horizontal"); r(-200, -abs(con.max_cut), "horizontal")
            if con.noboost_below > F0:
                u = QtGui.QColor(B.BAD); u.setAlpha(22); r(math.log10(F0) - 1, math.log10(con.noboost_below), "vertical", u)
        self.l_ph = ph.curve(f, P, t("Поворот фазы all-pass", "All-pass phase shift"), col, 2.0, key="eq"); n = sum(b["on"] and b["kind"] == "ap" for b in c["bands"])
        for i, b in enumerate(c["bands"]):
            y = b["g"] if b["kind"] == "peq" else float(np.interp(b["f"], f, P)); d = Dot(self, i, (math.log10(b["f"]), y), col, i == self.i, b["on"], b["lock"]); (ch if b["kind"] == "peq" else ph).addItem(d, ignoreBounds=True); self.dots.append((i, d))
        g = [b["g"] for b in c["bands"] if b["kind"] == "peq"] + [float(E.max()), float(E.min()), 6.0, -12.0]; ch.view(max(F0, s.f_lo * 0.7), min(250, s.f_hi * 1.4), min(g) - 3, max(g) + 3); ph.home = (*ch.home[:2], -390 * max(n, 1) - 30, 30 * max(n, 1) + 30); ph.setYRange(*ph.home[2:], padding=0)
        ph.getPlotItem().getAxis("left").setTicks([[(v, f"{v}".replace("-", "−")) for v in range(0, -360 * max(n, 1) - 1, -180 if n < 2 else -360)]])

    @staticmethod
    def about(b):
        return ("PEQ " if b["kind"] == "peq" else "All-pass ") + f"{b['f']:g} " + t("Гц", "Hz") + (f", {b['g']:+g} " + t("дБ", "dB") if b["kind"] == "peq" else "") + f", Q {b['q']:g}" + ("" if b["on"] else t(" · выключен", " · off")) + (t(" · закреплён", " · locked") if b["lock"] else "")

    # ---- mouse
    def click(self, e):
        """A click beside the dots clears the choice."""
        if e.button() == Qt.MouseButton.LeftButton and not e.isAccepted() and self.i >= 0 and not e.modifiers():
            self.choose(-1)

    def offers(self, f, y):
        if f is None or not self.may():
            return []
        f = round(min(F1, max(F0, f)), 1); out = []
        if y is not None:
            g = round(min(24.0, max(-40.0, y)), 1); out.append(param("add", t(f"Добавить PEQ здесь: {f:g} Гц, {g:+g} дБ", f"Add a PEQ here: {f:g} Hz, {g:+g} dB"), "do", set=lambda: self.add("peq", f, g), group="here"))
        return out + [param("add_ap", t(f"Добавить all-pass на {f:g} Гц", f"Add an all-pass at {f:g} Hz"), "do", set=lambda: self.add("ap", f), group="here")]

    def band_menu(self, i):
        z = self.cur()["bands"][i]; m = W.QMenu(self); a = m.addAction(self.about(z)); a.setEnabled(False); m.addSeparator()

        def flip(k):
            self.i = i; self.mark(); z[k] = not z[k]; self.push() if k == "on" else self.store(); self.show_all()
        for k, n in (("on", t("Включён", "On")), ("lock", t("Закрепить", "Lock"))):
            a = m.addAction(n); a.setCheckable(True); a.setChecked(z[k]); a.triggered.connect(lambda _=0, k=k: flip(k)); a.setEnabled(self.may())
        if z["kind"] == "peq":
            a = m.addAction(t("Перевернуть усиление", "Flip the gain")); a.triggered.connect(lambda _=0: self.field(lambda _c, b: b.__setitem__("g", -b["g"]))); a.setEnabled(self.may())
        m.addSeparator(); a = m.addAction(t("Удалить", "Delete")); a.triggered.connect(lambda _=0: self.remove(i)); a.setEnabled(self.may()); self.last_menu = m; m.popup(QtGui.QCursor.pos())
