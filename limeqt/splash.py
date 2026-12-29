"""The picture with the lime subwoofer: a greeting at the very first start and a part of About."""
from __future__ import annotations

import os
import time

from PySide6 import QtCore, QtGui, QtWidgets as W
from PySide6.QtCore import Qt

from . import base as B

PICTURE = os.path.join(B.IMG, "splash.png")
SHOW, FADE = 1.5, 0.3             # seconds


class Picture(W.QWidget):
    """The picture with rounded corners, sharp at any screen scale."""

    def __init__(self, radius=12):
        super().__init__(); self.src = QtGui.QImage(PICTURE); self.radius = radius; self.pm = None; self.setAccessibleName("Lime Align")

    def fit(self, width):
        k = self.src.height() / max(1, self.src.width()); self.setFixedSize(int(width), int(width * k)); self.pm = None; self.update()

    def paintEvent(self, _e):
        if self.src.isNull():
            return
        r = self.devicePixelRatioF(); want = QtCore.QSize(round(self.width() * r), round(self.height() * r))
        if self.pm is None or self.pm.size() != want:
            self.pm = QtGui.QPixmap.fromImage(self.src.scaled(want, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)); self.pm.setDevicePixelRatio(r)
        p = QtGui.QPainter(self); p.setRenderHint(p.RenderHint.Antialiasing); q = QtGui.QPainterPath(); q.addRoundedRect(QtCore.QRectF(self.rect()), self.radius, self.radius); p.setClipPath(q); p.drawPixmap(0, 0, self.pm); p.end()


class Splash(Picture):
    """Shown once, in the middle of the screen with the cursor. A click or any key skips it."""

    def __init__(self):
        super().__init__(16); self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Window); self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground); self.then = None; self.over = False; self.t0 = time.time()
        s = (QtGui.QGuiApplication.screenAt(QtGui.QCursor.pos()) or QtGui.QGuiApplication.primaryScreen()).availableGeometry(); self.fit(min(800, s.width() * 0.6, s.height() * 1.4)); self.move(s.center() - self.rect().center())

    def start(self):
        self.show(); self.raise_(); self.activateWindow(); self.t0 = time.time()
        for _ in range(4):                       # some systems paint a new window only on the second pass
            W.QApplication.processEvents(); time.sleep(0.01)

    def finish(self, then):
        """Wait for the rest of the time, fade out, then call then()."""
        self.then = then; QtCore.QTimer.singleShot(0 if self.over else int(max(0.0, SHOW - (time.time() - self.t0)) * 1000), self.fade)

    def fade(self):
        if self.then is None or getattr(self, "an", None):
            return
        self.an = QtCore.QPropertyAnimation(self, b"windowOpacity", self); self.an.setDuration(int(FADE * 1000)); self.an.setStartValue(1.0); self.an.setEndValue(0.0); self.an.setEasingCurve(QtCore.QEasingCurve.Type.InOutQuad); self.an.finished.connect(self.done); self.an.start()

    def done(self):
        f, self.then = self.then, None; self.hide()
        if f:
            f()
        self.deleteLater()

    def skip(self):
        self.over = True; self.fade()

    def mousePressEvent(self, _e):
        self.skip()

    def keyPressEvent(self, _e):
        self.skip()


def wanted(cfg):
    """Only at the very first start; the mark is saved at once, so a crash or a quick exit does not bring it back."""
    if cfg.flags.get("splash") or not os.path.isfile(PICTURE):
        return False
    cfg.flags["splash"] = True; cfg.save(); return True


class Beside(W.QWidget):
    """Text on the left, the picture on the right; under the text when the window is narrow."""

    def __init__(self, texts):
        super().__init__(); self.lay = W.QBoxLayout(W.QBoxLayout.Direction.LeftToRight, self); self.lay.setContentsMargins(0, 0, 0, 0); self.lay.setSpacing(18); w = W.QWidget(); v = W.QVBoxLayout(w); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(8)
        for x in texts:
            v.addWidget(B.label(x, wrap=True))
        v.addStretch(1); self.lay.addWidget(w, 1); self.pic = Picture(); self.lay.addWidget(self.pic, 0, Qt.AlignmentFlag.AlignTop); self.pic.setVisible(not self.pic.src.isNull()); self.pic.fit(300)

    def resizeEvent(self, e):
        w = self.width(); narrow = w < 640; self.lay.setDirection(W.QBoxLayout.Direction.TopToBottom if narrow else W.QBoxLayout.Direction.LeftToRight); k = int(min(w, 420) if narrow else min(460, max(260, w * 0.40)))
        if k != self.pic.width():
            self.pic.fit(k)
        super().resizeEvent(e)
