"""Preparation: where the subs and the seats are, which devices are used, what to check before the first sound."""
from __future__ import annotations

import os
import re

from PySide6 import QtCore, QtWidgets as W
from PySide6.QtCore import Qt

from subopt import device
from subopt.i18n import tr
from . import base as B, hw as H
from .base import t, label, button, row, check, DockPage, clear_layout
from .meas import SetupPanel, prep_list
from .room import RoomPlan, place


class PrepPage(DockPage):
    def __init__(self, app):
        super().__init__(app); c = W.QWidget(); c.setObjectName("page"); sc = W.QScrollArea(); sc.setWidgetResizable(True); sc.setFrameShape(W.QFrame.Shape.NoFrame); sc.setStyleSheet(f"QScrollArea {{ background: {B.BG}; }}"); sc.setWidget(c); self.setCentralWidget(sc)
        v = W.QVBoxLayout(c); v.setContentsMargins(24, 16, 24, 16); v.setSpacing(14); v.addLayout(self.head(t("Подготовка", "Preparation"), sub=t("Расставьте сабы и места как в комнате: по этому плану программа подсказывает, куда ставить микрофон.", "Place the subs and the seats as in the room: the program uses this plan to show where the microphone goes.")))
        h = W.QHBoxLayout(); h.setSpacing(36); v.addLayout(h, 1); left = W.QVBoxLayout(); left.setSpacing(16); h.addLayout(left, 3); right = W.QVBoxLayout(); right.setSpacing(8); w = W.QWidget(); w.setLayout(right); right.setContentsMargins(0, 0, 0, 0); w.setMaximumWidth(460); w.setMinimumWidth(300); h.addWidget(w, 2)
        self.plan = RoomPlan(True); self.plan.setMinimumHeight(270); self.plan.setMaximumHeight(520); self.plan.setToolTip(t("Сабы и места можно перетаскивать", "Drag the subs and the seats")); self.plan.moved.connect(self.moved); left.addWidget(self.plan, 1); self.setup = SetupPanel(app, True); left.addWidget(self.setup)
        right.addWidget(label(t("Устройства", "Devices"), "h")); self.en = check(t("Доступ к микрофону и miniDSP или Equalizer APO", "Access to the microphone and miniDSP or Equalizer APO"), fn=self.access, tip=t("Выключено — программа работает только с файлами. Интернет и права администратора не нужны никогда.", "When off, the program works with files only. It never needs the internet or administrator rights.")); right.addWidget(self.en)
        self.dev = W.QGridLayout(); self.dev.setHorizontalSpacing(12); self.dev.setVerticalSpacing(5); self.dev.setColumnStretch(1, 1); right.addLayout(self.dev); right.addLayout(row(button(t("Настроить устройства", "Set up the devices"), lambda: app.show_page("hw")), None)); right.addSpacing(14)
        right.addWidget(label(t("Проверьте перед замерами", "Check before measuring"), "h")); self.ticks = []; self.list = W.QVBoxLayout(); self.list.setSpacing(9); right.addLayout(self.list); right.addStretch(1); self.fill()
        self.sim = label("", "muted", True); self.sim.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse | Qt.TextInteractionFlag.LinksAccessibleByKeyboard); self.sim.linkActivated.connect(lambda _x: self.simulate())
        self.b_rew = button(t("Открыть замеры REW", "Open REW measurements"), lambda: app.pages["meas"].add(), tip=t("Готовые замеры из файлов: Measurement as text, с фазой и без сглаживания", "Ready measurements from files: Measurement as text, with phase and no smoothing")); self.b_next = button(t("Дальше: уровни", "Next: levels"), lambda: app.show_page("levels")); self.foot(self.b_rew, self.b_next, hint=self.sim); self.prime(self.b_next)

    def resizeEvent(self, e):
        super().resizeEvent(e); D = W.QBoxLayout.Direction; self.setup.lay.setDirection(D.LeftToRight if self.width() >= 1090 else D.TopToBottom)

    def fill(self):
        """What to check: the first sentence is the thing itself, the rest explains it."""
        clear_layout(self.list); self.ticks = []
        for i, x in enumerate(prep_list()):
            a, b = (re.split(r"(?<!e\.g)\. ", x, maxsplit=1) + [""])[:2]; q = check("", fn=lambda on, i=i: self.tick(i, on)); q.setAccessibleName(a); tx = label(a.rstrip(".") + (f"<br><span style='color:{B.MUTED}'>{b}</span>" if b else ""), None, True); tx.mousePressEvent = lambda _e, q=q: q.toggle(); tx.setCursor(Qt.CursorShape.PointingHandCursor); h = W.QHBoxLayout(); h.setSpacing(8); h.addWidget(q, 0, Qt.AlignmentFlag.AlignTop); h.addWidget(tx, 1); self.list.addLayout(h); self.ticks.append(q)

    @staticmethod
    def done(cfg):
        """Which lines are ticked. The old mark "all done" ticks them all."""
        n = len(prep_list()); return set(range(n)) if cfg.flags.get("prep_ok") else {i for i in cfg.flags.get("prep", []) if i < n}

    def tick(self, i, on):
        f = self.app.cfg.flags; q = self.done(self.app.cfg); q.add(i) if on else q.discard(i); f["prep"] = sorted(q); f["prep_ok"] = len(q) == len(self.ticks); self.app.cfg.save(); self.app.advice.refresh(); self.app.way()

    def access(self, on):
        if on != self.app.cfg.hw["enabled"]:
            self.app.pages["hw"].en.setChecked(on)

    def simulate(self):
        """The simulator: every step can be tried without devices and without sound."""
        h = self.app.pages["hw"]; on = not self.app.cfg.hw["backend"] == "sim"; h.back.set("sim" if on else "soundcard")
        if on and not self.app.cfg.hw["enabled"]:
            h.en.setChecked(True)

    def moved(self, kind, i, x, y):
        place(self.p, kind, i, x, y); self.app.touch(); self.app.stale_all("prep"); self.look()

    def look(self):
        self.plan.put(self.p, done=lambda a, b: self.p.find(a, f"sub:{b}") is not None)

    def refresh(self):
        app = self.app; hw = app.cfg.hw; on = bool(hw["enabled"]); sim = hw["backend"] == "sim"; self.look(); self.setup.refresh(); self.en.blockSignals(True); self.en.setChecked(on); self.en.blockSignals(False); q = self.done(app.cfg)
        for i, x in enumerate(self.ticks):
            x.blockSignals(True); x.setChecked(i in q); x.blockSignals(False)
        good = lambda x: f"<span style='color:{B.GOOD}'>{x}</span>"; warn = lambda x: f"<span style='color:{B.WARN}'>{x}</span>"; st = app.cfg.state.get(app.cfg.key()); rows = []
        if sim:
            rows.append((t("Микрофон", "Microphone"), t("симулятор", "simulator"), t("отвечает замерами открытого проекта", "answers with the measurements of the open project")))
        else:
            c = [n for k, n in (("cal_path", "90°"), ("cal_path0", "0°")) if hw[k] and os.path.isfile(hw[k])]; rows.append((t("Микрофон", "Microphone"), hw["in_dev"] or t("системный по умолчанию", "system default"), good(t("калибровка ", "calibration ") + t(" и ", " and ").join(c)) if c else warn(t("калибровка не выбрана", "no calibration chosen"))))
        if H.own_eq(self.p):
            rows.append((t("Эквалайзер", "Equalizer"), t("свой", "own"), tr(device.describe(device.active(self.p.settings)))))
        elif H.APO:
            rows.append((t("Эквалайзер", "Equalizer"), "Equalizer APO", good(t("папка config найдена", "config folder found")) if H.apo_ready(hw) else warn(t("папка config не выбрана", "config folder is not chosen"))))
        elif sim:
            rows.append((t("Эквалайзер", "Equalizer"), "miniDSP", t(f"симулятор, пресет {hw['preset']}", f"simulator, preset {hw['preset']}")))
        elif hw["dsp_mode"] == "manual":
            rows.append((t("Эквалайзер", "Equalizer"), "miniDSP", t("вручную, файлами", "manually, with files")))
        else:
            via = t("встроенная связь", "built-in link") if hw["link"] == "usb" else "minidsp-rs"
            rows.append((t("Эквалайзер", "Equalizer"), "miniDSP", t(f"по USB, {via}, пресет {hw['preset']}", f"over USB, {via}, preset {hw['preset']}") + (" · " + good(t("на связи", "connected")) if st else "")))
        clear_layout(self.dev)
        for r, (a, b, x) in enumerate(rows):
            self.dev.addWidget(label(a, "muted"), 2 * r, 0); n = label(b, None, True); n.setStyleSheet("font-weight: 600;"); self.dev.addWidget(n, 2 * r, 1); self.dev.addWidget(label(x, "muted", True), 2 * r + 1, 1)
        go = lambda n: f"<a href='sim' style='color:{B.FG}'>{n}</a>"; self.sim.setText(t(f"Включён симулятор: звук не играет, шаги можно пробовать. {go('Выключить')}", f"The simulator is on: no sound, every step can be tried. {go('Turn it off')}") if sim else t(f"Нет железа под рукой? {go('Включите симулятор')}, он пройдёт все шаги без звука.", f"No hardware at hand? {go('Turn on the simulator')}, it goes through every step without sound."))
