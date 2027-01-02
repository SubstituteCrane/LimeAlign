"""Parts of the pages: settings written as a sentence, the small windows under it, large figures."""
from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets as W
from PySide6.QtCore import Qt

from . import base as B
from .base import t, label, Elided
from .icons import icon


class Sentence(W.QWidget):
    """Settings written in words. The underlined parts open the fields behind them."""
    picked = QtCore.Signal(str, object)
    GAP, LINE = 5, 33

    def __init__(self):
        super().__init__(); self.parts = None; self.bits = []; self.tok = {}; self.setSizePolicy(W.QSizePolicy.Policy.Ignored, W.QSizePolicy.Policy.Fixed)

    def put(self, *parts):
        """parts: text or (key, text). Text that starts with a comma or a full stop sticks to the previous word."""
        if parts == self.parts:
            return
        old = [x for x in parts if not isinstance(x, str)] ; same = self.parts is not None and [type(x) for x in parts] == [type(x) for x in self.parts] and [x for x in parts if isinstance(x, str)] == [x for x in self.parts if isinstance(x, str)]; self.parts = parts
        if same:                                # only the values have changed: the buttons stay, and so does what is open under them
            for k, x in old:
                self.tok[k].setText(x)
            return self.arrange()
        focus = next((k for k, b in self.tok.items() if b.hasFocus()), None)
        for w, _s in self.bits:
            w.hide(); w.deleteLater()
        self.bits = []; self.tok = {}
        for x in parts:
            if isinstance(x, str):
                for i, word in enumerate(x.split()):
                    w = label(word, "word"); self.bits.append((w, i == 0 and x[0] in ",.")); w.setParent(self); w.show()
            else:
                k, text = x; b = W.QPushButton(text, self); b.setObjectName("tok"); b.setCursor(Qt.CursorShape.PointingHandCursor); b.clicked.connect(lambda _=0, k=k, b=b: self.picked.emit(k, b)); self.tok[k] = b; self.bits.append((b, False)); b.show()
        if focus in self.tok:
            self.tok[focus].setFocus()
        self.arrange()

    def arrange(self):
        x = y = 0; full = max(200, self.width())
        for w, stick in self.bits:
            w.ensurePolished(); s = w.sizeHint(); n = min(s.width(), full); gap = 0 if stick or not x else self.GAP
            if x and x + gap + n > full:
                x, y, gap = 0, y + self.LINE, 0
            w.setGeometry(x + gap, y + (self.LINE - s.height()) // 2, n, s.height()); x += gap + n
        self.setFixedHeight(y + self.LINE if self.bits else 0)

    def resizeEvent(self, e):
        super().resizeEvent(e); self.arrange()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QtCore.QEvent.Type.FontChange:
            self.arrange()


class Option(W.QFrame):
    """One of several ways: a radio button with a line of explanation under it, the whole card can be clicked."""

    def __init__(self, text, group, fn=None, tip=None):
        super().__init__(); self.setObjectName("opt"); v = W.QVBoxLayout(self); v.setContentsMargins(12, 9, 12, 10); v.setSpacing(2); self.rb = W.QRadioButton(text); self.rb.setObjectName("strong"); group.addButton(self.rb); self.words = label("", "small", True); self.words.setContentsMargins(23, 0, 0, 0); v.addWidget(self.rb); v.addWidget(self.words); self.rb.toggled.connect(self.look); self.fn = fn
        if fn:
            self.rb.clicked.connect(lambda _=0: fn())
        if tip:
            self.setToolTip(f"<p>{tip}</p>")

    def put(self, words):
        self.words.setText(words)

    def look(self, on):
        self.setProperty("on", bool(on)); self.style().unpolish(self); self.style().polish(self)

    def isChecked(self):
        return self.rb.isChecked()

    def setChecked(self, on):
        self.rb.setChecked(on)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self.rb.click()


class Popover(W.QFrame):
    """A small window under a part of the sentence. The fields in it are borrowed: when it closes, they go back to their panel."""

    def __init__(self, parent):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint); self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.v = W.QVBoxLayout(self); self.v.setContentsMargins(16, 14, 16, 16); self.w = None; self.give = None

    def paintEvent(self, _e):
        """A window with round corners has to paint its own background."""
        p = QtGui.QPainter(self); p.setRenderHint(p.RenderHint.Antialiasing); p.setPen(QtGui.QPen(QtGui.QColor(B.HOVER), 1)); p.setBrush(QtGui.QColor(B.PANEL)); p.drawRoundedRect(QtCore.QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 9, 9); p.end()

    def open(self, w, under, give=None, width=300):
        """w: what to show; under: the widget it hangs from; give(): return the borrowed widget."""
        self.close(); self.w, self.give = w, give; self.v.addWidget(w); w.show(); w.setMinimumWidth(width); self.adjustSize()
        g = under.mapToGlobal(QtCore.QPoint(0, under.height() + 5)); s = under.screen().availableGeometry(); n = self.sizeHint(); self.move(max(s.left() + 4, min(g.x(), s.right() - n.width() - 4)), g.y() if g.y() + n.height() < s.bottom() else max(s.top() + 4, s.bottom() - n.height() - 4)); self.show()

    def refit(self):
        """Some of the fields appeared or disappeared."""
        if self.isVisible():
            QtCore.QTimer.singleShot(0, self.adjustSize)

    def hideEvent(self, e):
        super().hideEvent(e)
        if self.w is not None:
            w, g, self.w, self.give = self.w, self.give, None, None; w.setMinimumWidth(0); self.v.removeWidget(w)
            if g:
                g()


class Groups(W.QWidget):
    """All settings of a page one under another. A group can be borrowed for a popover and comes back to its place."""

    def __init__(self, page):
        super().__init__(); self.page = page; self.v = W.QVBoxLayout(self); self.v.setContentsMargins(12, 10, 12, 12); self.v.setSpacing(14); self.g = {}; self.pop = Popover(page)

    def add(self, key, title, w):
        """title is shown in the panel only: under the sentence the words themselves say what it is."""
        box = W.QWidget(); b = W.QVBoxLayout(box); b.setContentsMargins(0, 0, 0, 0); b.setSpacing(7); b.addWidget(label(title, "h")); b.addWidget(w); self.g[key] = (w, b); self.v.addWidget(box); return w

    def end(self):
        self.v.addStretch(1)

    def open(self, key, under, width=300):
        w, b = self.g[key]; b.removeWidget(w); self.pop.open(w, under, lambda: (b.addWidget(w), w.show()), width)


class Figure(W.QWidget):
    """A result: its name and a large number under it."""

    def __init__(self, name):
        super().__init__(); v = W.QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0); self.name = Elided(name, "small"); self.v = label("—"); self.v.setMinimumWidth(10); self.v.setMinimumHeight(32); v.addWidget(self.name); v.addWidget(self.v); self.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Fixed)


def figure(now, unit="", was=None, color=None):
    """The number itself, and in front of it what it was before."""
    head = f"<span style='font-size: {B.pts(13):.2f}pt; color: {B.MUTED}'>{was} → </span>" if was is not None else ""
    return head + f"<span style='font-size: {B.pts(18):.2f}pt; font-weight: 600; color: {color or B.FG}'>{now}</span>" + (f" <span style='color: {B.MUTED}'>{unit.strip()}</span>" if unit else "")


class Chips(W.QWidget):
    """Names in one line, one of them is chosen. What does not fit goes to a menu at the end."""
    picked = QtCore.Signal(str); menu = QtCore.Signal(str, object)
    GAP = 6

    def __init__(self):
        super().__init__(); self.b = {}; self.cur = None; self.setFixedHeight(34); self.setSizePolicy(W.QSizePolicy.Policy.Ignored, W.QSizePolicy.Policy.Fixed); self.more = W.QPushButton(self); self.more.setObjectName("chip"); self.more.setToolTip(t("Остальные сценарии", "Other scenarios")); self.rest = W.QMenu(self); self.more.setMenu(self.rest); self.more.hide()

    def put(self, items, cur):
        """items: (name, figure beside it, hint)"""
        for x in self.b.values():
            x.hide(); x.deleteLater()
        self.b = {}; self.cur = cur
        for n, fig, tip in items:
            b = W.QPushButton((n if len(n) < 30 else n[:28] + "…") + (f"   {fig}" if fig else ""), self); b.setObjectName("chip"); b.setCheckable(True); b.setChecked(n == cur); b.setToolTip(tip); b.setAccessibleName(n); b.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu); b.clicked.connect(lambda _=0, n=n: self.press(n)); b.customContextMenuRequested.connect(lambda pos, n=n, b=b: self.menu.emit(n, b.mapToGlobal(pos))); self.b[n] = b
        self.arrange()

    def press(self, n):
        self.b[n].setChecked(n == self.cur); self.picked.emit(n)

    def arrange(self):
        size = {n: b.sizeHint().width() for n, b in self.b.items()}; full = self.width(); show = list(self.b); need = lambda q: sum(size[n] + self.GAP for n in q); self.more.setText(t("ещё ", "more ") + str(max(1, len(show)))); w = self.more.sizeHint().width() + 14
        if need(show) > full:
            while len(show) > 1 and need(show) + w > full:      # the chosen one is always on the screen, the newest ones after it
                show.remove(next(n for n in show if n != self.cur) if show[0] == self.cur or self.cur not in show else show[0])
        x = 0
        for n, b in self.b.items():
            b.setVisible(n in show)
            if n in show:
                k = min(size[n], max(60, full - x)); b.setGeometry(x, 0, k, self.height()); x += k + self.GAP
        left = [n for n in self.b if n not in show]; self.more.setVisible(bool(left)); self.rest.clear(); [self.rest.addAction(n, lambda n=n: self.picked.emit(n)) for n in left]
        if left:
            self.more.setText(t("ещё ", "more ") + str(len(left))); self.more.setGeometry(x, 0, w, self.height())

    def resizeEvent(self, e):
        super().resizeEvent(e); self.arrange()


class DockTitle(W.QWidget):
    """The heading of a panel with buttons of its own. It is dragged like an ordinary one."""

    def __init__(self, dock, *items):
        super().__init__(); self.setObjectName("page"); self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground); h = W.QHBoxLayout(self); h.setContentsMargins(24, 4, 18, 4); h.setSpacing(8); h.addWidget(label(dock.windowTitle(), "h")); h.addStretch(1); [h.addWidget(x) for x in items]
        for name, tip, fn in (("float", t("Отдельным окном и обратно", "Separate window and back"), lambda: dock.setFloating(not dock.isFloating())), ("close", t("Закрыть панель. Вернуть: кнопка «Вид» вверху", "Close the panel. To bring it back: View at the top"), dock.close)):
            b = W.QToolButton(); b.setObjectName("mini"); b.setIcon(icon(name, B.MUTED, size=12)); b.setIconSize(QtCore.QSize(12, 12)); b.setToolTip(tip); b.setAccessibleName(tip); b.clicked.connect(lambda _=0, fn=fn: fn()); h.addWidget(b)
