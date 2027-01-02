"""The room from above: subs, seats, where the microphone stands and what is measured.

Centimetres, the same as on the zone map: x to the right, y away from the speakers, zero where the main seat stands at first."""
from __future__ import annotations

import math

from PySide6 import QtCore, QtGui, QtWidgets as W
from PySide6.QtCore import Qt

from subopt import mains as MM, zone as Z
from . import base as B
from .base import t
from .icons import pix

SPOTS = ((0.08, 0.13), (0.92, 0.13), (0.92, 0.80), (0.08, 0.80), (0.5, 0.92), (0.08, 0.46), (0.92, 0.46), (0.3, 0.92))      # where a sub stands until it is moved: parts of the room


class RoomPlan(W.QWidget):
    """picked: a seat was clicked; moved: something was dragged to another place (only if edit)."""
    picked = QtCore.Signal(str, str); moved = QtCore.Signal(str, str, float, float)

    def __init__(self, edit=False):
        super().__init__(); self.edit = edit; self.setMinimumSize(300, 230); self.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Expanding); self.setMouseTracking(True); self.items = []; self.box = (-200, -280, 200, 120); self.drag = None; self.mic = None; self.wide = 2.5; self.hot = None
        self.setAccessibleName(t("План комнаты", "Room plan"))

    def put(self, p, mic=None, done=None):
        """p: the project; mic: the seat with the microphone; done: (seat, sub) -> is it measured."""
        o = MM.options(p.settings); self.wide = float(o["width"]); far = float(o["dist"]) * 100; xy = Z.layout(p.positions); xs = [a for a, _b in xy.values()] or [0.0]; ys = [b for _a, b in xy.values()] or [0.0]; half = max(self.wide * 50 + 85, max(abs(min(xs)), abs(max(xs))) + 95, 190)
        self.box = (-half, min(-far, min(ys) - 100) - 45, half, max(max(ys) + 105, 105)); x0, y0, x1, y1 = self.box; self.mic = mic; self.items = []
        for i, s in enumerate(p.subs):
            a, b = SPOTS[i % len(SPOTS)]; x, y = s.get("xy") or (x0 + a * (x1 - x0), y0 + b * (y1 - y0)); self.items.append(dict(kind="sub", id=s["id"], name=s["name"], x=min(x1 - 20, max(x0 + 20, float(x))), y=min(y1 - 20, max(y0 + 20, float(y))), color=B.sub_color(p, i)))
        for q in p.positions:
            a, b = xy[q["id"]]; self.items.append(dict(kind="extra" if q.get("extra") else "seat", id=q["id"], name=q["name"], x=a, y=b, main=q["id"] == p.mlp_id(), ring=[B.sub_color(p, i) if done and done(q["id"], s["id"]) else None for i, s in enumerate(p.subs)]))
        self.update()

    # ---- geometry
    def fit(self):
        x0, y0, x1, y1 = self.box; w, h = self.width() - 6, self.height() - 6; self.k = min(w / (x1 - x0), h / (y1 - y0)); self.o = (3 + w / 2 - (x0 + x1) / 2 * self.k, 3 + h / 2 - (y0 + y1) / 2 * self.k)

    def px(self, x, y):
        return QtCore.QPointF(self.o[0] + x * self.k, self.o[1] + y * self.k)

    def radius(self, q):
        return 13.0 if q["kind"] == "extra" else max(10.0, min(27.0, 30 * self.k)) if q["kind"] == "seat" else max(12.0, min(23.0, 25 * self.k))

    def hit(self, pos):
        return next((q for q in reversed(self.items) if max(abs(d) for d in (self.px(q["x"], q["y"]) - pos).toTuple()) < self.radius(q) + 5), None)

    # ---- picture
    def paintEvent(self, _e):
        if self.drag is None:
            self.fit()
        p = QtGui.QPainter(self); p.setRenderHint(p.RenderHint.Antialiasing); C = QtGui.QColor; F = QtCore.QRectF; x0, y0, x1, y1 = self.box; a, b = self.px(x0, y0), self.px(x1, y1); p.setPen(QtGui.QPen(C(B.FAINT), 2)); p.setBrush(C(B.PANEL)); p.drawRoundedRect(F(a, b), 5, 5); mid = Qt.AlignmentFlag.AlignCenter; f = self.font(); small = QtGui.QFont(f); small.setPointSizeF(B.pts(8.5)); bold = QtGui.QFont(f); bold.setWeight(QtGui.QFont.Weight.DemiBold)
        c = self.px(0, y0); half = self.wide * 50 * self.k; p.setPen(Qt.PenStyle.NoPen); p.setBrush(C(B.FAINT)); p.drawRoundedRect(F(c.x() - half * 0.68, c.y() + 7, half * 1.36, 6), 3, 3); p.setPen(C(B.MUTED)); p.setFont(small); p.drawText(F(c.x() - 60, c.y() + 15, 120, 16), mid, t("экран", "screen"))
        p.setBrush(Qt.BrushStyle.NoBrush); p.setPen(QtGui.QPen(C(B.FAINT), 1.5))
        for x in (c.x() - half, c.x() + half):
            p.drawRoundedRect(F(x - 9, c.y() + 7, 18, 22), 2, 2); p.drawEllipse(QtCore.QPointF(x, c.y() + 20), 5, 5)
        row = [q for q in self.items if q["kind"] == "seat"]
        if row and max(q["y"] for q in row) - min(q["y"] for q in row) < 45:        # one row of seats: a sofa under them
            r = max(self.radius(q) for q in row); l1, m = self.px(min(q["x"] for q in row), min(q["y"] for q in row)), self.px(max(q["x"] for q in row), max(q["y"] for q in row)); z = F(l1.x() - r - 14, l1.y() - r - 10, m.x() - l1.x() + 2 * r + 28, m.y() - l1.y() + 2 * r + 30); p.setPen(Qt.PenStyle.NoPen); p.setBrush(C(B.RAISE)); p.drawRoundedRect(z, 14, 14); p.setBrush(C(B.LINE)); p.drawRoundedRect(F(z.left(), z.bottom() - 15, z.width(), 15), 7, 7)
        for q in self.items:
            z = self.px(q["x"], q["y"]); r = self.radius(q)
            if q["kind"] == "sub":
                p.setPen(QtGui.QPen(C(q["color"]), 2)); p.setBrush(C(B.BG)); p.drawRoundedRect(F(z.x() - r, z.y() - r, 2 * r, 2 * r), 5, 5); p.drawEllipse(z, r * 0.64, r * 0.64); p.setPen(Qt.PenStyle.NoPen); p.setBrush(C(q["color"])); p.drawEllipse(z, r * 0.24, r * 0.24)
                p.setFont(bold); p.setPen(C(B.FG)); n = p.fontMetrics().elidedText(q["name"], Qt.TextElideMode.ElideRight, 110); w = p.fontMetrics().horizontalAdvance(n); x = min(max(z.x() - w / 2, self.px(x0, 0).x() + 6), self.px(x1, 0).x() - w - 6); low = z.y() + r + 18 > b.y(); p.drawText(F(x, z.y() - r - 19 if low else z.y() + r + 2, w + 2, 17), Qt.AlignmentFlag.AlignVCenter, n); continue
            p.setPen(QtGui.QPen(C(B.LINE), 4)); p.setBrush(C(B.BG)); p.drawEllipse(z, r, r); n = len(q["ring"])
            for i, col in enumerate(q["ring"]):         # a part of the ring for every sub measured here
                if col:
                    pen = QtGui.QPen(C(col), 4); pen.setCapStyle(Qt.PenCapStyle.FlatCap); p.setPen(pen); g = 360 / n; gap = 5 if n > 1 else 0; p.drawArc(F(z.x() - r, z.y() - r, 2 * r, 2 * r), int((90 - g * i - gap) * 16), int(-(g - 2 * gap) * 16))
            if q["id"] == self.mic or q is self.hot:
                p.setBrush(Qt.BrushStyle.NoBrush); p.setPen(QtGui.QPen(C(B.FG if q["id"] == self.mic else B.FAINT), 1.5)); p.drawEllipse(z, r + 7, r + 7)
            p.setPen(C(B.FG)); p.setFont(bold); s = q["name"]
            if p.fontMetrics().horizontalAdvance(s) < 2 * r - 3:
                p.drawText(F(z.x() - r, z.y() - r, 2 * r, 2 * r), mid, s)
            else:                                       # a long name goes under the seat
                p.setFont(small); p.drawText(F(z.x() - 60, z.y() + r + 4, 120, 16), mid, p.fontMetrics().elidedText(s, Qt.TextElideMode.ElideRight, 116)); p.setFont(bold); p.drawText(F(z.x() - r, z.y() - r, 2 * r, 2 * r), mid, "★" if q["main"] else "")
            if q["id"] == self.mic:
                m = QtCore.QPointF(z.x() + r * 0.72 + 5, z.y() - r * 0.72 - 7); p.setPen(Qt.PenStyle.NoPen); p.setBrush(C(B.FG)); p.drawEllipse(m, 12, 12); p.drawPixmap(QtCore.QPointF(m.x() - 8, m.y() - 8), pix("mic", B.BG, 16, 1.6))
        p.end()

    # ---- mouse
    def mousePressEvent(self, e):
        q = self.hit(e.position())
        if q is None or e.button() != Qt.MouseButton.LeftButton:
            return
        if self.edit:
            z = self.px(q["x"], q["y"]) - e.position(); self.drag = (q, z.x(), z.y(), False)
        if q["kind"] != "sub":
            self.picked.emit("seat", q["id"])

    def mouseMoveEvent(self, e):
        if self.drag:
            q, dx, dy, _m = self.drag; x0, y0, x1, y1 = self.box; x, y = (e.position().x() + dx - self.o[0]) / self.k, (e.position().y() + dy - self.o[1]) / self.k; q["x"], q["y"] = (float(round(min(b - 20, max(a + 20, v)) / 5) * 5) for v, a, b in ((x, x0, x1), (y, y0, y1))); self.drag = (q, dx, dy, True); self.update(); return
        q = self.hit(e.position()); self.setCursor(Qt.CursorShape.ArrowCursor if q is None else Qt.CursorShape.OpenHandCursor if self.edit else Qt.CursorShape.PointingHandCursor if q["kind"] != "sub" else Qt.CursorShape.ArrowCursor); q = q if q and q["kind"] != "sub" and not self.edit else None
        if q is not self.hot:
            self.hot = q; self.update()
        self.setToolTip("" if q is None else q["name"])

    def mouseReleaseEvent(self, _e):
        if self.drag:
            q, _x, _y, went = self.drag; self.drag = None
            if went:
                self.moved.emit("sub" if q["kind"] == "sub" else "seat", q["id"], q["x"], q["y"])

    def leaveEvent(self, e):
        self.hot = None; self.update(); super().leaveEvent(e)


def place(p, kind, i, x, y):
    """Write a new place to the project. A seat keeps the same place on the zone map."""
    q = p.sub(i) if kind == "sub" else p.pos(i)
    if q is not None:
        if kind == "seat":                      # the neighbours that stood "by default" must not jump after it
            for k, (a, b) in Z.layout(p.positions).items():
                p.pos(k)["xy"] = [a, b]
        q["xy"] = [x, y]
