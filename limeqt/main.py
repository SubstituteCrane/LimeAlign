"""Main window."""
from __future__ import annotations

import os
import re
import sys
import time

import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets as W
from PySide6.QtCore import Qt

import subopt.i18n as I18
from subopt import device
from subopt.project import Project
from . import base as B, chart as C, hw as H, trouble
from .analysis import AnalysisPage
from .base import t, label, button, many, Elided, Lime
from .export import ExportPage
from .fb import FeedbackPage
from .generator import GeneratorWindow
from .guide import AdvicePanel, HelpPage, way
from .hardware import HardwarePage, SettingsWindow
from .icons import icon, pix
from .levels import LevelsPage
from .live import Ear
from .meas import MeasPage
from .mic import MicPage
from .opt import OptPage
from .places import PlacesWindow
from .prep import PrepPage
from .shell import Meter, Rail
from .speakers import SpeakersPage
from .spl_window import SplWindow
from .splash import Splash, wanted

MASK = "Lime Align (*.limealign *.sublime *.subopt)"


class Main(W.QMainWindow):
    def __init__(self, cfg, project=None, page="meas", path="", dirty=False):
        super().__init__(); self.cfg = cfg; self.project = self.default_names(project or self.blank()); self.path = path; self.dirty = dirty; self.job = H.Job(self); self.cur = None; self.stale = set(); self.splw = self.genw = self.placew = self.setw = None; self.hook_charts(); self.ear = Ear(self); self.replacing = False; self.t_end = 0
        self.resize(1360, 820); self.setMinimumSize(1110, 560); root = W.QWidget(); root.setObjectName("page"); self.setCentralWidget(root); top = W.QHBoxLayout(root); top.setContentsMargins(0, 0, 0, 0); top.setSpacing(0)
        self.lime = Lime(); self.brand = label(B.APP, "brand"); self.brand.setToolTip(B.VERSION); self.pages = {}; self.step3 = "mic"; names = {"prep": t("Подготовка", "Preparation"), "levels": t("Уровни", "Levels"), "mic": t("Замеры", "Measurements"), "opt": t("Расчёт", "Run"), "fb": t("Проверка", "Verification"), "spk": t("Колонки", "Speakers"), "an": t("Анализ", "Analysis"), "export": t("Экспорт", "Export"), "help": t("Помощь", "Help"), "hw": t("Настройки", "Settings")}; self.names = names
        steps = [("prep",), ("levels",), ("mic", "meas"), ("opt",), ("fb",)]; more = [("spk", "spk"), ("an", "chart"), ("export", "out")]
        self.rail = Rail(self, self.lime, self.brand, [(k, names[k[0]], f"Ctrl+{i}") for i, k in enumerate(steps, 1)], [(k, names[k], pic, f"Ctrl+{i}") for i, (k, pic) in enumerate(more, 6)], [("help", names["help"], "help", ""), ("hw", names["hw"], "wrench", "")]); self.nav = self.rail.nav; top.addWidget(self.rail)
        for i, k in enumerate([x[0] for x in steps] + [x[0] for x in more], 1):
            self.key(f"Ctrl+{i}", lambda k=k: self.show_step(k))
        v = W.QVBoxLayout(); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0); top.addLayout(v, 1); v.addWidget(self.top_line()); self.stack = W.QStackedWidget(); self.advice = AdvicePanel(self)
        for k, cls in (("meas", MeasPage), ("prep", PrepPage), ("levels", LevelsPage), ("mic", MicPage), ("opt", OptPage), ("fb", FeedbackPage), ("spk", SpeakersPage), ("an", AnalysisPage), ("export", ExportPage), ("hw", HardwarePage), ("help", HelpPage)):
            self.pages[k] = cls(self); self.stale.add(k)
            if k != "hw":                        # the settings have a window of their own
                self.stack.addWidget(self.pages[k])
        self.sp = W.QSplitter(); self.sp.setHandleWidth(8); self.sp.addWidget(self.stack); w = W.QWidget(); l1 = W.QVBoxLayout(w); l1.setContentsMargins(0, 12, 12, 12); l1.addWidget(self.advice); self.adw = w; self.sp.addWidget(w); self.sp.setStretchFactor(0, 1); self.sp.setCollapsible(0, False); self.sp.setCollapsible(1, False); self.sp.setSizes([1030, 330]); w.setVisible(bool(cfg.flags.get("advice", False))); v.addWidget(self.sp, 1); v.addWidget(self.bottom_line())
        self.key("F11", self.full); self.key("Ctrl+S", self.save); self.key("Ctrl+O", self.open); self.state = {k: x.saveState() for k, x in self.pages.items()}; [x.as_left() for x in self.pages.values()]
        j = self.job; j.busy_changed.connect(self.busy_changed); j.statused.connect(self.job_status); j.progressed.connect(self.job_progress); self.advice.counted.connect(self.count)
        self.auto = QtCore.QTimer(self, interval=120_000); self.auto.timeout.connect(self.autosave); self.auto.start(); self.tick = QtCore.QTimer(self, interval=100); self.tick.timeout.connect(self.job_tick); self.busy_changed(False); H.sync_zero(self); self.refresh_all(); self.show_page(page); self.pages["opt"].dsp_state(); self.stack.setFocusPolicy(Qt.FocusPolicy.StrongFocus); self.stack.setFocus()

    # ---- the frame around the pages
    def top_line(self):
        """The project on the left; advice, the microphone, the equalizer, the generator and the view on the right."""
        bar = W.QWidget(); bar.setObjectName("bar"); bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground); bar.setFixedHeight(52); h = W.QHBoxLayout(bar); h.setContentsMargins(24, 0, 18, 0); h.setSpacing(6)
        self.pj = W.QPushButton(); self.pj.setObjectName("pj"); self.pj.setToolTip(t("Проект: создать, открыть, сохранить", "Project: new, open, save")); self.menu = W.QMenu(self); self.pj.setMenu(self.menu); self.menu.aboutToShow.connect(self.fill_menu); self.pj.setMaximumWidth(260); self.facts = Elided("", "muted"); h.addWidget(self.pj); h.addWidget(self.facts, 1)
        self.badge = button(t("Советы", "Advice"), lambda: self.toggle_advice(), "flat"); self.badge.setIcon(icon("bulb", B.MUTED)); self.spl_b = Meter(self); self.spl_b.clicked.connect(self.open_spl); self.spl_b.setToolTip(t("SPL-метр: что сейчас приходит на микрофон", "SPL meter: what the microphone hears now")); self.spl_b.setAccessibleName(t("SPL-метр", "SPL meter"))
        self.chip = W.QPushButton(); self.chip.setObjectName("flat"); self.chip_menu = W.QMenu(self); self.chip.setMenu(self.chip_menu); self.chip_menu.aboutToShow.connect(self.fill_chip); self.chip.setMaximumWidth(330)
        self.gen_b = button("", self.open_gen, "flat", t("Генератор: тон, свип, шум на выбранный саб", "Generator: tone, sweep, noise on the chosen sub")); self.gen_b.setIcon(icon("wave", B.MUTED)); self.gen_b.setAccessibleName(t("Генератор", "Generator")); self.pn = W.QPushButton(); self.pn.setObjectName("flat"); self.pn.setIcon(icon("view", B.MUTED)); self.pn.setToolTip(t("Вид: панели, весь экран, тема, язык", "View: panels, full screen, theme, language")); self.pn.setAccessibleName(t("Вид", "View")); self.pn_menu = W.QMenu(self); self.pn.setMenu(self.pn_menu); self.pn_menu.aboutToShow.connect(self.fill_panels)
        for x in (self.badge, self.spl_b, self.chip, self.gen_b, self.pn):
            h.addWidget(x)
        return bar

    def bottom_line(self):
        """Words about what to do or what is going on, and the buttons of the open page. The lime one is the next step."""
        foot = W.QWidget(); foot.setObjectName("foot"); foot.setAttribute(Qt.WidgetAttribute.WA_StyledBackground); foot.setMinimumHeight(66); h = W.QHBoxLayout(foot); h.setContentsMargins(24, 10, 24, 10); h.setSpacing(12)
        self.status = label("", "muted", True); self.status.setMinimumWidth(60); self.status.setSizePolicy(W.QSizePolicy.Policy.Ignored, W.QSizePolicy.Policy.Preferred); self.prog = W.QProgressBar(); self.prog.setTextVisible(False); self.prog.setFixedSize(130, 6); self.stop_b = button(t("Остановить", "Stop"), self.stop, "act"); h.addWidget(self.status, 1); h.addWidget(self.prog); h.addWidget(self.stop_b); self.quiet = W.QWidget(); h.addWidget(self.quiet, 1)
        for x in self.pages.values():
            if x.foot_hint is not None:
                x.foot_hint.setMinimumWidth(60); x.foot_hint.setSizePolicy(W.QSizePolicy.Policy.Ignored, W.QSizePolicy.Policy.Preferred); x.foot_hint.hide(); h.addWidget(x.foot_hint, 1)
        for x in self.pages.values():
            if x.acts is not None:
                x.acts.hide(); h.addWidget(x.acts)
        self.foot = foot; return foot

    def resizeEvent(self, e):
        self.rail.shrink(self.width() < 1200); super().resizeEvent(e)

    def foot_state(self):
        """What the bottom line shows: a message of the running job or the hint of the page."""
        talk = self.job.busy() or time.time() < self.t_end; self.status.setVisible(talk); cur = self.pages.get(self.cur); h = cur.foot_hint if cur is not None else None
        for x in self.pages.values():
            if x.foot_hint is not None:
                x.foot_hint.setVisible(x is cur and not talk)
            if x.acts is not None:
                x.acts.setVisible(x is cur)
        self.quiet.setVisible(not talk and h is None); self.foot.setVisible(talk or cur is None or cur.acts is not None or h is not None)

    def way(self):
        """The states of the steps on the left."""
        self.rail.put(way(self))

    def chip_state(self):
        """The equalizer in the top line: is it under control and what is in it now."""
        good, name, text, full = self.pages["opt"].dsp_words(); c = {True: B.GOOD, None: B.WARN, False: B.FAINT}[good]; pm = QtGui.QPixmap(30, 30); pm.fill(Qt.GlobalColor.transparent); p = QtGui.QPainter(pm); p.setRenderHint(p.RenderHint.Antialiasing); p.setPen(Qt.PenStyle.NoPen); p.setBrush(QtGui.QColor(c)); p.drawEllipse(3, 3, 24, 24); p.end(); self.chip.setIcon(QtGui.QIcon(pm)); self.chip.setIconSize(QtCore.QSize(10, 10)); x = f" {name}  {text}"; self.chip.setText(self.chip.fontMetrics().elidedText(x, Qt.TextElideMode.ElideRight, 270)); self.chip.setToolTip(f"<p>{full}</p>")

    def fill_chip(self):
        m = self.chip_menu; m.clear(); o = self.pages["opt"]; full = o.dsp_words()[3]; [m.addAction(x).setEnabled(False) for x in full.split("  ·  ")]; m.addSeparator(); a = m.addAction(o.b_up.text() + "…", o.upload); a.setEnabled(o.b_up.isEnabled())
        if H.auto_dsp(self):
            a = m.addAction(t("Вернуть как было…", "Roll back…"), o.rollback); a.setEnabled(o.b_back.isEnabled())
        m.addSeparator(); m.addAction(t("Настроить устройства", "Set up the devices"), lambda: self.show_page("hw"))

    def key(self, k, fn):
        QtGui.QShortcut(QtGui.QKeySequence(k), self, fn)

    def blank(self):
        p = Project()
        if self.cfg.own_eq:
            p.settings.device = dict(device.DEFAULT, enabled=True)
        return p

    # ---- charts
    def hook_charts(self):
        """What charts keep outside themselves: their look in the settings file, colours of subs and notes in the project."""
        C.STORE = self.cfg.flags.setdefault("charts", {}); old = self.cfg.flags.pop("curves_off", None)
        if old:                                  # beta 16 kept the hidden curves of the impulse here
            C.STORE.setdefault("an.time", {})["off"] = [k if k == "sum" else "sub:" + k for k in old]
        C.HOOK.update(save=self.cfg.save, sub=self.sub_colour, notes=lambda k: self.project.notes.setdefault(k, []), touch=self.touch)

    def sub_colour(self, sid, color):
        """The colour of a sub belongs to the project: it changes on all pages at once."""
        s = self.project.sub(sid)
        if s:
            s.pop("own_color", None)
            if color:
                s["own_color"] = color
            self.dirty = True; QtCore.QTimer.singleShot(0, self.refresh_all)

    # ---- pages
    def show_step(self, k):
        """A click on the left. The third step has two pages: the one seen last is opened."""
        self.show_page(self.step3 if k == "mic" else k)

    def show_page(self, k, fresh=False):
        if k == "hw":
            return self.open_settings()
        self.close_settings(); self.show_(k, fresh)

    def show_(self, k, fresh=False):
        B.close_popups(); ch = self.cur != k; self.nav[k].setChecked(True); self.cur = k; self.step3 = k if k in ("mic", "meas") else self.step3
        if k in self.stale or fresh:
            self.stale.discard(k); self.pages[k].refresh()
        elif ch and k == "help":
            self.pages[k].refresh()
        self.stack.setCurrentWidget(self.pages[k]); self.foot_state()

    def open_settings(self, place=None):
        """The settings open over the page, and the page stays as it was. place: what SettingsWindow.place() gave."""
        B.close_popups()
        if self.cur:
            self.nav[self.cur].setChecked(True)
        else:
            self.show_("prep")
        if self.setw is None:
            self.setw = SettingsWindow(self, self.pages["hw"])
        self.stale.discard("hw"); self.pages["hw"].refresh(); self.setw.start(place)

    def settings_open(self):
        return self.setw is not None and self.setw.isVisible()

    def close_settings(self):
        if self.settings_open():
            self.setw.close()

    def settings_closed(self):
        """The page under the settings catches up with them."""
        if self.cur in self.stale and not self.replacing:
            self.show_(self.cur)

    def open_places(self):
        if self.placew is None:
            self.placew = PlacesWindow(self)
        self.placew.refresh(); self.placew.show(); self.placew.raise_()

    def show_guide(self):
        self.pages["help"].kind.set("guide"); self.show_page("help", True)

    def show_physics(self, article):
        h = self.pages["help"]; h.kind.set("phys"); self.show_page("help", True); h.physics(article)

    def stale_all(self, but=None):
        H.places(self, self.project.settings); self.stale = set(self.pages) - {but}; self.advice.refresh(); self.title(); self.way()

    def refresh_all(self):
        H.places(self, self.project.settings); self.stale = set(self.pages); self.title(); self.advice.refresh()
        if self.settings_open():                 # the page under it is redrawn once, when the settings are closed
            self.stale.discard("hw"); self.pages["hw"].refresh(); self.pages["opt"].dsp_state()
        elif self.cur:
            self.show_(self.cur)
            if self.cur != "opt":
                self.pages["opt"].dsp_state()
        self.way()

    def touch(self):
        """A small edit: the project has changed, nothing needs redrawing."""
        self.dirty = True; self.title()

    def changed(self, label_=None):
        self.dirty = True
        if label_:
            self.project.snapshot(label_)
        self.refresh_all()

    def picked(self):
        """Another scenario has been chosen."""
        self.dirty = True; self.refresh_all()

    def hw_changed(self):
        self.cfg.save(); H.sync_zero(self); self.refresh_all()
        if self.genw is not None and not self.genw.playing():
            self.genw.refresh()

    def title(self):
        n = os.path.splitext(os.path.basename(self.path))[0] if self.path else self.project.name if self.project.name in ("Пример", "Example") else t("Новый проект", "New project"); self.setWindowTitle(f"{n}{' *' if self.dirty else ''} · {B.APP}"); p = self.project; self.pj.setText(self.pj.fontMetrics().elidedText(n, Qt.TextElideMode.ElideRight, 210))
        a, b, c = len(p.subs), len(p.positions), len(p.measurements); x = t(f"{many(a, 'саб', 'саба', 'сабов')} · {many(b, 'место', 'места', 'мест')} · {many(c, 'замер', 'замера', 'замеров')}", f"{many(a, 'sub', 'subs')} · {many(b, 'position', 'positions')} · {many(c, 'measurement', 'measurements')}")
        try:
            at = time.localtime(os.path.getmtime(self.path)) if self.path else None
        except OSError:
            at = None
        w = t("есть изменения", "unsaved changes") if self.dirty else "" if at is None else t("сохранён в ", "saved at ") + time.strftime("%H:%M", at) if time.strftime("%x", at) == time.strftime("%x") else t("сохранён ", "saved ") + time.strftime("%d.%m.%Y", at); self.facts.setText((w + "  ·  " if w else "") + x); self.foot_state()

    def say(self, text):
        self.status.setText(text); self.status.setToolTip(text); self.t_end = time.time() + 9; self.setw.say(text) if self.settings_open() else None; self.foot_state(); QtCore.QTimer.singleShot(9200, self.title)

    def yes(self, text):
        B.close_popups(); q = W.QMessageBox.StandardButton; return W.QMessageBox.question(B.over(self), B.APP, text, q.Ok | q.Cancel, q.Ok) == q.Ok

    def need_hw(self):
        if self.job.busy():
            self.say(t("Сначала дождитесь конца текущей работы.", "Wait for the current job to finish.")); return False
        if not self.cfg.hw["enabled"]:
            if self.yes(t("Доступ к микрофону и miniDSP выключен. Открыть «Настройки»?", "Microphone and miniDSP access is off. Open Settings?")):
                self.show_page("hw")
            return False
        return True

    def source_title(self, s):
        if not s:
            return "—"
        k, _, sid = s.partition(":"); x = self.project.sub(sid); n = x["name"] if x else sid
        return {"sub": n, "sum": t("Все вместе", "All together"), "verify": t("Проверочный замер", "Verification"), "spk": {"L": t("Левая колонка", "Left speaker"), "R": t("Правая колонка", "Right speaker"), "C": t("Центральная колонка", "Center speaker")}.get(sid, sid), "chk": t("Колонка с сабами: ", "Speaker with subs: ") + sid, "noise": t("Шум помещения", "Room noise"), "nf_cone": n + t(" · диффузор", " · cone"), "nf_port": n + t(" · порт", " · port")}.get(k, s)

    def pos_title(self, pid):
        q = self.project.pos(pid); return q["name"] + (" · MLP" if pid == self.project.mlp_id() else "") if q else "—"

    # ---- advice, meter, generator
    def count(self, n, err):
        self.badge.setText(t("Советы", "Advice") + (f" · {n}" if n else "")); self.badge.setIcon(icon("bulb", B.BAD if err else B.WARN if n else B.MUTED)); self.badge.setStyleSheet(f"color: {B.BAD if err else B.WARN}; font-weight: 600;" if n else ""); self.badge.setToolTip(t("Советы и проверка замеров", "Advice and measurement check"))

    def toggle_advice(self, on=None):
        on = not self.adw.isVisible() if on is None else on; self.adw.setVisible(on); self.cfg.flags["advice"] = on; self.cfg.save()

    def window_(self, attr, cls):
        w = getattr(self, attr)
        if w is None:
            w = cls(self); setattr(self, attr, w)
        w.show(); w.raise_(); w.activateWindow(); return w

    def open_spl(self):
        self.window_("splw", SplWindow)

    def open_gen(self):
        w = self.window_("genw", GeneratorWindow)
        if not w.playing():
            w.refresh()

    def spl_text(self, x):
        self.spl_b.say(x)

    # ---- background work
    def spin(self):
        self.lime.busy = self.job.busy() or self.pages["opt"].busy()

    def busy_changed(self, on):
        self.spin(); self.stop_b.setVisible(on); self.prog.setVisible(False); self.t0 = self.dur = 0; self.t_end = 0 if on else self.t_end; self.tick.start() if on else self.tick.stop()
        if not on:
            self.t_end = 0 if self.t_end < time.time() else self.t_end; self.title()
        self.foot_state()
        if self.cur:
            self.pages["opt"].dsp_state(); self.pages["mic"].buttons()
            if self.cur == "levels":
                self.pages["levels"].refresh()

    def job_status(self, text, sec):
        self.status.setText(text); self.t0, self.dur = time.time(), sec; self.prog.setVisible(sec > 0); self.prog.setRange(0, 100); self.prog.setValue(0)

    def job_progress(self, text, frac):
        self.status.setText(text); self.dur = 0; self.prog.setVisible(True); self.prog.setRange(0, 100); self.prog.setValue(int(100 * frac))

    def job_tick(self):
        if self.dur:
            self.prog.setValue(int(min(100, 100 * (time.time() - self.t0) / self.dur)))

    def stop(self):
        self.job.stop(); self.status.setText(t("Останавливаю…", "Stopping…"))

    def idle(self):
        if self.job.busy() or self.pages["opt"].busy():
            self.say(t("Сначала дождитесь конца работы или остановите её.", "Wait for the job to finish or stop it first.")); return False
        return True

    def default_names(self, p):
        """Names like "Sub 1" given by the program follow the language. The user's own names are left alone."""
        for s in p.subs:
            x = re.fullmatch(r"(?:Саб|Sub) (\d+)", s["name"])
            if x:
                s["name"] = t("Саб ", "Sub ") + x.group(1)
        if p.name in ("Пример", "Example"):
            p.name = t("Пример", "Example")
        return p

    # ---- project
    def fill_menu(self):
        m = self.menu; m.clear()
        for n, f, k in [
                (t("Новый", "New"), self.new, ""), (t("Открыть…", "Open…"), self.open, "Ctrl+O"), (t("Последний проект", "Last project"), self.last, ""), (t("Открыть пример", "Open the example"), self.open_demo, ""), ("", None, ""), (t("Сохранить", "Save"), self.save, "Ctrl+S"), (t("Сохранить как…", "Save as…"), self.save_as, "")]:
            if f is None:
                m.addSeparator(); continue
            a = m.addAction(n + (f"\t{k}" if k else ""), f)
            if f == self.last:
                a.setEnabled(bool(self.cfg.recent) and os.path.isfile(self.cfg.recent) and self.cfg.recent != self.path)

    def set_project(self, p, path=""):
        self.project = self.default_names(p); self.path = path; self.dirty = False; H.sync_zero(self); o = self.pages
        o["fb"].live, o["fb"].final, o["fb"].hist, o["fb"].rounds, o["fb"].pick_ = {}, None, {}, [], None; o["fb"].tab.setRowCount(0);  o["an"].tones = {}; o["an"].lastsel = None; o["meas"].level.raw = {"near": {}, "mlp": {}}; o["meas"].level.sweeps = {}; self.refresh_all()

    def keep(self):
        """Ask about unsaved changes. False: the user changed their mind."""
        if not self.dirty or not (self.project.measurements or self.project.scenarios):
            return True
        return self.ask_save(t("Сохранить изменения в проекте?", "Save the changes to the project?"), t("Не сохранять", "Do not save"))

    def choose(self, text, *names, default=0):
        """A question with its own buttons → number of the pressed one. Esc and the cross mean the last one (cancel)."""
        b = B.front(W.QMessageBox(W.QMessageBox.Icon.Question, B.APP, text, parent=B.over(self))); r = W.QMessageBox.ButtonRole
        bt = [b.addButton(n, r.RejectRole if i == len(names) - 1 else r.AcceptRole if i == 0 else r.DestructiveRole) for i, n in enumerate(names)]
        b.setDefaultButton(bt[default]); b.setEscapeButton(bt[-1]); b.exec(); return bt.index(b.clickedButton()) if b.clickedButton() in bt else len(names) - 1

    def ask_save(self, text, no):
        """True: go on, the project was saved or saving was declined."""
        i = self.choose(text, t("Сохранить", "Save"), no, t("Отмена", "Cancel")); return self.save() if i == 0 else i == 1

    def may_exit(self, busy):
        """Leaving is always confirmed: the window is easy to close by accident."""
        if busy and self.choose(t("Идёт работа. Остановить её и выйти?", "A job is running. Stop it and exit?"), t("Остановить и выйти", "Stop and exit"), t("Остаться", "Stay"), default=1):
            return False
        if self.dirty:
            return self.ask_save(t("Выйти из Lime Align? В проекте есть несохранённые изменения.", "Exit Lime Align? The project has unsaved changes."), t("Выйти без сохранения", "Exit without saving"))
        return busy or self.choose(t("Выйти из Lime Align? Несохранённых изменений нет.", "Exit Lime Align? There are no unsaved changes."), t("Выйти", "Exit"), t("Остаться", "Stay"), default=1) == 0

    def new(self):
        if self.idle() and self.keep():
            self.set_project(self.blank())

    def open_demo(self):
        if self.idle() and self.keep():
            self.set_project(demo()); self.show_page("opt")

    def last(self):
        if self.idle() and self.keep():
            self.load(self.cfg.recent)

    def open(self):
        if self.idle() and self.keep():
            fn, _ = W.QFileDialog.getOpenFileName(self, t("Открыть проект", "Open project"), os.path.dirname(self.path or self.cfg.recent), MASK)
            if fn:
                self.load(fn)

    def load(self, fn):
        try:
            p = Project.load(fn)
        except Exception as e:                   # noqa: BLE001
            trouble.show(self, e, "project", fn); return False
        self.cfg.recent = fn; self.cfg.save(); self.set_project(p, fn); return True

    def save(self):
        # files of the previous program are not overwritten: the new project is saved next to them under its own name
        return self.write(self.path) if self.path.endswith(".limealign") else self.save_as()

    def save_as(self):
        fn, _ = W.QFileDialog.getSaveFileName(self, t("Сохранить проект", "Save project"), os.path.splitext(self.path)[0] + ".limealign" if self.path else t("Мой проект", "My project") + ".limealign", "Lime Align (*.limealign)")
        return self.write(fn if fn.endswith(".limealign") else fn + ".limealign") if fn else False

    def write(self, fn):
        try:
            self.project.save(fn + ".tmp"); os.replace(fn + ".tmp", fn)
        except OSError as e:
            trouble.show(self, e, "save", fn); return False
        self.path = fn; self.dirty = False; self.cfg.recent = fn; self.cfg.save(); self.title(); self.say(t("Проект сохранён.", "Project saved.")); return True

    def autosave(self):
        if self.dirty and self.path.endswith(".limealign") and not self.job.busy() and not self.pages["opt"].busy():
            self.write(self.path)

    # ---- view
    def fill_panels(self):
        """Panels of the open page (ticked means shown), then the look of the whole window."""
        m = self.pn_menu; m.clear(); cur = self.pages[self.cur]
        for d in cur.docks:
            a = m.addAction(d.windowTitle()); a.setCheckable(True); a.setChecked(not d.isHidden()); a.triggered.connect(lambda on, d=d: cur.show_dock(d, on))
        if cur.docks:
            m.addAction(t("Вернуть всё на место", "Put everything back"), self.panels); m.addSeparator()
        a = m.addAction(t("Полный экран", "Full screen") + "\tF11", self.full); a.setCheckable(True); a.setChecked(self.isFullScreen()); a.setToolTip(t("Во весь экран и обратно. С клавиатуры — F11; на ноутбуках часто Fn + F11.", "Full screen and back. On the keyboard: F11; on laptops often Fn + F11."))
        m.addAction(t("Светлая тема", "Light theme") if B.THEME == "dark" else t("Тёмная тема", "Dark theme"), self.set_theme); m.addAction("English" if B.LANG == "ru" else "Русский", lambda: self.set_lang(int(B.LANG == "ru")))

    def panels(self):
        x = self.pages[self.cur]; x.put_back(self.state[self.cur]); [x.keep_open(d, d.usual) for d in x.docks]; x.as_left()

    def full(self):
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    def set_lang(self, i):
        if (B.LANG == "en") != bool(i) and self.idle():
            self.cfg.lang = B.LANG = I18.LANG = "en" if i else "ru"; qt_texts(W.QApplication.instance()); self.rebuild()
        else:
            self.pages["hw"].lang.setCurrentIndex(B.LANG == "en")

    def set_theme(self):
        if self.idle():
            self.cfg.theme = "light" if B.THEME == "dark" else "dark"; B.set_theme(self.cfg.theme); B.paint(W.QApplication.instance()); self.rebuild()

    def rebuild(self):
        """A new window in the same place: language and colours are needed by all elements at once."""
        self.pages["opt"].manual(False); self.cfg.save(); place = self.setw.place() if self.settings_open() else None; self.replacing = True; self.close_settings(); shown = [k for k in ("splw", "genw") if getattr(self, k) is not None and getattr(self, k).isVisible()]; [getattr(self, k).close() for k in ("splw", "genw", "placew") if getattr(self, k) is not None]
        w = Main(self.cfg, self.project, self.cur, self.path, self.dirty); w.step3 = self.step3; w.setGeometry(self.geometry()); w.showFullScreen() if self.isFullScreen() else w.showMaximized() if self.isMaximized() else w.show()
        for k, x in self.pages.items():
            w.pages[k].put_back(x.saveState())
            if hasattr(x, "kind") and x.kind.value != w.pages[k].kind.value:
                w.pages[k].kind.set(x.kind.value); w.stale.add(k)
        o, n = self.pages["opt"], w.pages["opt"]; n.vsubs.setChecked(o.vsubs.isChecked()); n.vph.setChecked(o.vph.isChecked()); n.where.set(o.where.value); w.sp.setSizes(self.sp.sizes()); w.show_page(self.cur, True); w.open_spl() if "splw" in shown else None; w.open_gen() if "genw" in shown else None; w.open_settings(place) if place else None
        W.QApplication.instance().win = w; self.lime.tm.stop(); self.spl_b.tm.stop(); self.auto.stop(); self.close(); self.deleteLater()

    def closeEvent(self, e):
        if not self.replacing:
            gen = self.genw is not None and self.genw.playing(); busy = self.job.busy() and not gen or self.pages["opt"].busy()
            if not self.may_exit(busy):
                e.ignore(); return
            if gen:
                self.genw.close()
            self.pages["opt"].leaving = True; self.job.stop(); self.pages["opt"].stop_ev.set(); th = self.job.th
            end = time.time() + 12              # the subs must have time to be switched back on
            while th is not None and th.is_alive() and time.time() < end:
                W.QApplication.processEvents(); time.sleep(0.05)
        self.ear.tm.stop(); self.ear.close(); [w.close() for w in (self.splw, self.genw, self.placew, self.setw) if w is not None]; super().closeEvent(e)


def demo():
    p = Project(); p.name = t("Пример", "Example"); p.template = "POS{p}-SUB{s}"; d = os.path.join(B.HERE, "data")
    if os.path.isdir(d):
        p.add_files(sorted(os.path.join(d, x) for x in os.listdir(d) if x.endswith(".txt")))
        for i, q in enumerate(p.subs, 1):
            q["name"] = t(f"Саб {i}", f"Sub {i}")
    return p


def qt_texts(app):
    """Standard Qt buttons and windows (Cancel, Close) in the language of the program."""
    old = getattr(app, "tr_", None)
    if old is not None:
        app.removeTranslator(old)
    app.tr_ = QtCore.QTranslator(app); L = QtCore.QLibraryInfo
    if B.LANG == "ru" and app.tr_.load("qtbase_ru", L.path(L.LibraryPath.TranslationsPath)):
        app.installTranslator(app.tr_)


def make_app(cfg):
    B.LANG = I18.LANG = cfg.lang; B.set_theme(cfg.theme); app = W.QApplication.instance() or W.QApplication(sys.argv[:1]); app.setStyle("Fusion"); app.setApplicationName(B.APP); app.setFont(B.app_font()); pg.setConfigOptions(antialias=True); B.paint(app); qt_texts(app); app.setWindowIcon(QtGui.QIcon(f"{B.IMG}/icon.png")); app.setDesktopFileName("limealign"); return app


def main():
    if "--selftest" in sys.argv:
        from .selftest import run
        return run(sys.argv[sys.argv.index("--selftest") + 1:])
    cfg = H.Config(); app = make_app(cfg); sys.excepthook = trouble.catch; fn = next((x for x in sys.argv[1:] if os.path.isfile(x)), ""); first = not os.path.isfile(H.CONFIG)
    sp = Splash() if wanted(cfg) else None
    if sp:
        sp.start()
    app.win = Main(cfg, page="help" if first else "prep"); cfg.save()
    if fn:
        QtCore.QTimer.singleShot(0, lambda: app.win.load(os.path.abspath(fn)))
    if sp:
        app.setQuitOnLastWindowClosed(False); sp.finish(lambda: (app.win.show(), app.win.raise_(), app.win.activateWindow(), app.setQuitOnLastWindowClosed(True)))
    else:
        app.win.show()
    return app.exec()
