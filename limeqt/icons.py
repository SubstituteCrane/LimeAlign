"""Line icons of the program, drawn from paths: one set for both themes, any colour, sharp at any screen scale."""
from __future__ import annotations

from PySide6 import QtCore, QtGui, QtSvg

PATHS = dict(
    chev="M4 6l4 4 4-4", check="M3.2 8.4l3.2 3.2 6.4-7", plus="M8 3v10M3 8h10", close="M4 4l8 8M12 4l-8 8", float="M5.5 2.5h8v8M10.5 5.5h-8v8h8z", arrow="M3 8h10M9.2 4.2L13 8l-3.8 3.8", undo="M5.5 3L2.5 6l3 3M2.5 6h7a3.8 3.8 0 010 7.6H6",
    gear="M8 5.6a2.4 2.4 0 100 4.8 2.4 2.4 0 000-4.8zM8 1.5v2M8 12.5v2M1.5 8h2M12.5 8h2M3.4 3.4l1.4 1.4M11.2 11.2l1.4 1.4M12.6 3.4l-1.4 1.4M4.8 11.2l-1.4 1.4",
    wrench="M14.06 4.06L11.57 6.55L9.45 4.43L11.94 1.94A4.1 4.1 0 006.54 7.34L3.16 10.72A1.5 1.5 0 005.28 12.84L8.66 9.46A4.1 4.1 0 0014.06 4.06z",
    help="M5.8 6a2.2 2.2 0 114 1.3c-.7.8-1.8 1-1.8 2.2M8 12v.2M8 1.5a6.5 6.5 0 100 13 6.5 6.5 0 000-13z", wave="M1.5 8c1.6-6 3.2-6 4.4 0s2.8 6 4.2 0 2.8-5 4.4-.6",
    mic="M8 1.8a2 2 0 00-2 2v4a2 2 0 004 0v-4a2 2 0 00-2-2zM3.8 7.6a4.2 4.2 0 008.4 0M8 11.8v2.6", spk="M4 1.8h8v12.4H4zM8 7.6a2 2 0 100 4 2 2 0 000-4zM8 4.4v.1",
    chart="M2 13.5V2.5M2 13.5h12M4.5 10l3-4 2.5 2.4L14 3.6", out="M8 2v8M4.8 5.2L8 2l3.2 3.2M2.5 10.5v3h11v-3", view="M2 3.5h12v9H2zM6 3.5v9M6 8h8", bulb="M5.6 10.4a4.4 4.4 0 114.8 0v1.4H5.6zM6.4 14.2h3.2",
    pen="M10.8 2.8l2.4 2.4-7.6 7.6-3 .6.6-3z", list="M2.5 4h11M2.5 8h11M2.5 12h11")
_made = {}


def pix(name, color, size=16, width=1.5):
    """The icon as a picture for this screen."""
    k = (name, color, size, width)
    if k not in _made:
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="{PATHS[name]}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"/></svg>'
        pm = QtGui.QPixmap(size * 3, size * 3); pm.fill(QtCore.Qt.GlobalColor.transparent); p = QtGui.QPainter(pm); QtSvg.QSvgRenderer(QtCore.QByteArray(svg.encode())).render(p); p.end(); pm.setDevicePixelRatio(3); _made[k] = pm
    return _made[k]


def after(name, color, off, size=16, gap=7):
    """An icon that stands after the words of a button, with some air before it."""
    i = QtGui.QIcon()
    for c, m in ((color, QtGui.QIcon.Mode.Normal), (off, QtGui.QIcon.Mode.Disabled)):
        pm = QtGui.QPixmap((size + gap) * 3, size * 3); pm.fill(QtCore.Qt.GlobalColor.transparent); p = QtGui.QPainter(pm); p.drawPixmap(QtCore.QRect(gap * 3, 0, size * 3, size * 3), pix(name, c, size, 1.8)); p.end(); pm.setDevicePixelRatio(3); i.addPixmap(pm, m)
    return i


def icon(name, color, on=None, size=16, off=None):
    """on: the colour while the button is pressed; off: while it cannot be pressed."""
    i = QtGui.QIcon(pix(name, color, size))
    if on:
        i.addPixmap(pix(name, on, size), QtGui.QIcon.Mode.Normal, QtGui.QIcon.State.On)
    if off:
        i.addPixmap(pix(name, off, size), QtGui.QIcon.Mode.Disabled)
    return i
