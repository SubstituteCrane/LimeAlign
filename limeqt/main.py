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
from subopt.i18n import tr
from subopt.project import Project
from . import base as B, chart as C, hw as H
from .analysis import AnalysisPage
from .base import t, label, button, row, Lime
from .export import ExportPage
from .fb import FeedbackPage
from .generator import GeneratorWindow
from .guide import AdvicePanel, HelpPage
from .hardware import HardwarePage
from .live import Ear
from .meas import MeasPage
from .mic import MicPage
from .opt import OptPage
from .places import PlacesWindow
from .speakers import SpeakersPage
from .spl_window import SplWindow
from .splash import Splash, wanted

MASK = "Lime Align (*.limealign *.sublime *.subopt)"


class Main(W.QMainWindow):
    def __init__(self, cfg, project=None, page="meas", path="", dirty=False):
        super().__init__(); self.cfg = cfg; self.project = self.default_names(project or self.blank()); self.path = path; self.dirty = dirty; self.job = H.Job(self); self.cur = None; self.stale = set(); self.splw = self.genw = self.placew = None; self.hook_charts(); self.ear = Ear(self); self.replacing = False; self.t_end = 0
        self.resize(1360, 820); self.setMinimumSize(1110, 560); root = W.QWidget(); root.setObjectName("page"); self.setCentralWidget(root); v = W.QVBoxLayout(root); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0)
        bar = W.QWidget(); bar.setObjectName("bar"); bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground); h = W.QHBoxLayout(bar); h.setContentsMargins(12, 0, 10, 0); h.setSpacing(0); self.lime = Lime(); h.addWidget(self.lime); h.addSpacing(6); self.brand = label(B.APP, "brand"); h.addWidget(self.brand); h.addSpacing(10)
        self.stack = W.QStackedWidget(); self.pages = {}; self.nav = {}; g = self.grp = W.QButtonGroup(self)
        spec = [("meas", t("Замеры", "Measurements"), MeasPage), ("mic", t("Микрофон", "Microphone"), MicPage), ("opt", t("Оптимизация", "Optimization"), OptPage), ("fb", t("Фидбэк EQ", "Feedback EQ"), FeedbackPage), ("spk", t("Колонки", "Speakers"), SpeakersPage), ("an", t("Анализ", "Analysis"), AnalysisPage), ("export", t("Экспорт", "Export"), ExportPage), ("hw", t("Оборудование", "Hardware"), HardwarePage), ("help", t("Помощь", "Help"), HelpPage)]
        self.advice = AdvicePanel(self)
        for i, (k, name, cls) in enumerate(spec, 1):
            b = W.QToolButton(); b.setObjectName("nav" if i < 8 else "icon"); b.setText({"hw": "⚙", "help": "?"}.get(k, name)); b.setCheckable(True); b.setToolTip(name + (f" · Ctrl+{i}" if i < 8 else "")); b.setAccessibleName(name); b.setFocusPolicy(Qt.FocusPolicy.NoFocus); b.clicked.connect(lambda _=0, k=k: self.show_page(k)); g.addButton(b); self.nav[k] = b
            self.pages[k] = cls(self); self.stack.addWidget(self.pages[k]); self.stale.add(k)
            if i < 8:
                h.addWidget(b); self.key(f"Ctrl+{i}", lambda k=k: self.show_page(k))
        h.addStretch(1); self.badge = button(t("Советы", "Advice"), lambda: self.toggle_advice()); self.spl_b = button("SPL", self.open_spl, tip=t("SPL-метр: что сейчас приходит на микрофон", "SPL meter: what the microphone hears now")); self.gen_b = button("∿", self.open_gen, tip=t("Генератор: тон, свип, шум на выбранный саб", "Generator: tone, sweep, noise on the chosen sub"))
        self.pj = W.QPushButton(t("Проект", "Project")); self.menu = W.QMenu(self); self.pj.setMenu(self.menu); self.menu.aboutToShow.connect(self.fill_menu); h.addLayout(row(self.badge, self.spl_b, self.gen_b, self.pj, spacing=6)); [x.setMinimumWidth(x.sizeHint().width()) for x in (self.spl_b, self.gen_b, self.pj)]; self.badge.setMinimumWidth(92); h.addWidget(self.nav["hw"]); h.addWidget(self.nav["help"]); v.addWidget(bar)
        self.sp = W.QSplitter(); self.sp.setHandleWidth(8); self.sp.addWidget(self.stack); w = W.QWidget(); l1 = W.QVBoxLayout(w); l1.setContentsMargins(0, 12, 12, 12); l1.addWidget(self.advice); self.adw = w; self.sp.addWidget(w); self.sp.setStretchFactor(0, 1); self.sp.setCollapsible(0, False); self.sp.setCollapsible(1, False); self.sp.setSizes([1030, 330]); w.setVisible(bool(cfg.flags.get("advice", False))); v.addWidget(self.sp, 1)
        foot = W.QWidget(); foot.setObjectName("foot"); foot.setAttribute(Qt.WidgetAttribute.WA_StyledBackground); self.status = label("", "muted"); self.status.setMinimumWidth(60); self.status.setSizePolicy(W.QSizePolicy.Policy.Ignored, W.QSizePolicy.Policy.Preferred); self.prog = W.QProgressBar(); self.prog.setTextVisible(False); self.prog.setFixedSize(130, 6); self.stop_b = button(t("Остановить", "Stop"), self.stop); lang = self.lang = B.Combo(); lang.addItems(["Русский", "English"]); lang.setCurrentIndex(B.LANG == "en"); lang.activated.connect(self.set_lang); dark = B.THEME == "dark"
        th = self.theme_btn = button("", self.set_theme, tip=t("Светлая тема", "Light theme") if dark else t("Тёмная тема", "Dark theme")); th.setIcon(QtGui.QIcon(f"{B.IMG}/{'sun' if dark else 'moon'}.svg")); th.setIconSize(QtCore.QSize(18, 18)); th.setAccessibleName(t("Сменить тему", "Switch theme"))
        self.pn = W.QPushButton(t("Панели", "Panels")); self.pn.setToolTip(t("Показать закрытую панель или вернуть всё на место", "Show a closed panel or put everything back")); self.pn_menu = W.QMenu(self); self.pn.setMenu(self.pn_menu); self.pn_menu.aboutToShow.connect(self.fill_panels)
        fr = row(self.status, self.prog, self.stop_b, label(B.VERSION, "muted"), self.pn, button(t("Полный экран", "Full screen"), self.full, tip=t("Во весь экран и обратно. С клавиатуры — F11; на ноутбуках часто Fn + F11.", "Full screen and back. On the keyboard: F11; on laptops often Fn + F11.")), th, lang); fr.setStretch(0, 1); fr.setContentsMargins(14, 5, 12, 5); foot.setLayout(fr); v.addWidget(foot)
        self.key("F11", self.full); self.key("Ctrl+S", self.save); self.key("Ctrl+O", self.open); self.state = {k: x.saveState() for k, x in self.pages.items()}
        j = self.job; j.busy_changed.connect(self.busy_changed); j.statused.connect(self.job_status); j.progressed.connect(self.job_progress); self.advice.counted.connect(self.count)
        self.auto = QtCore.QTimer(self, interval=120_000); self.auto.timeout.connect(self.autosave); self.auto.start(); self.tick = QtCore.QTimer(self, interval=100); self.tick.timeout.connect(self.job_tick); self.busy_changed(False); H.sync_zero(self); self.refresh_all(); self.show_page(page); self.stack.setFocusPolicy(Qt.FocusPolicy.StrongFocus); self.stack.setFocus()

    def resizeEvent(self, e):
        self.brand.setVisible(self.width() >= 1270); super().resizeEvent(e)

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
    def show_page(self, k, fresh=False):
        ch = self.cur != k; self.nav[k].setChecked(True); self.cur = k
        if k in self.stale or fresh:
            self.stale.discard(k); self.pages[k].refresh()
        elif ch and k == "help":
            self.pages[k].refresh()
        self.stack.setCurrentWidget(self.pages[k]); self.pn.setEnabled(bool(self.pages[k].docks))

    def open_places(self):
        if self.placew is None:
            self.placew = PlacesWindow(self)
        self.placew.refresh(); self.placew.show(); self.placew.raise_()

    def show_guide(self):
        self.pages["help"].kind.set("guide"); self.show_page("help", True)

    def show_physics(self, article):
        h = self.pages["help"]; h.kind.set("phys"); self.show_page("help", True); h.physics(article)

    def stale_all(self, but=None):
        self.project.settings.common = H.shared(self); self.stale = set(self.pages) - {but}; self.advice.refresh(); self.title()

    def refresh_all(self):
        self.project.settings.common = H.shared(self); self.stale = set(self.pages); self.title(); self.advice.refresh()
        if self.cur:
            self.show_page(self.cur)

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
        n = os.path.splitext(os.path.basename(self.path))[0] if self.path else self.project.name if self.project.name in ("Пример", "Example") else t("Новый проект", "New project"); self.setWindowTitle(f"{n}{' *' if self.dirty else ''} · {B.APP}"); p = self.project
        if not self.job.busy() and time.time() > self.t_end:
            self.status.setText(t(f"{n}  ·  сабов: {len(p.subs)}, точек: {len(p.positions)}, замеров: {len(p.measurements)}", f"{n}  ·  subs: {len(p.subs)}, positions: {len(p.positions)}, measurements: {len(p.measurements)}"))

    def say(self, text):
        self.status.setText(text); self.status.setToolTip(text); self.t_end = time.time() + 9; QtCore.QTimer.singleShot(9200, self.title)

    def yes(self, text):
        q = W.QMessageBox.StandardButton; return W.QMessageBox.question(self, B.APP, text, q.Ok | q.Cancel, q.Ok) == q.Ok

    def need_hw(self):
        if self.job.busy():
            self.say(t("Сначала дождитесь конца текущей работы.", "Wait for the current job to finish.")); return False
        if not self.cfg.hw["enabled"]:
            if self.yes(t("Доступ к микрофону и miniDSP выключен. Открыть «Оборудование»?", "Microphone and miniDSP access is off. Open Hardware?")):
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
        self.badge.setText(t("Советы", "Advice") + (f" · {n}" if n else "")); self.badge.setStyleSheet(f"color: {B.BAD if err else B.WARN}; font-weight: 600;" if n else ""); self.badge.setToolTip(t("Советы и проверка замеров", "Advice and measurement check"))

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
        self.spl_b.setText(x or "SPL")

    # ---- background work
    def spin(self):
        self.lime.busy = self.job.busy() or self.pages["opt"].busy()

    def busy_changed(self, on):
        self.spin(); self.stop_b.setVisible(on); self.prog.setVisible(False); self.t0 = self.dur = 0; self.t_end = 0 if on else self.t_end; self.tick.start() if on else self.tick.stop()
        if not on:
            self.t_end = 0 if self.t_end < time.time() else self.t_end; self.title()
        if self.cur:
            self.pages["opt"].dsp_state()
            if self.cur == "meas":
                self.pages["meas"].level.refresh()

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
        o["fb"].live, o["fb"].final = {}, None; o["fb"].tab.setRowCount(0); o["fb"].res.setText(""); o["an"].tones = {}; o["an"].lastsel = None; o["meas"].level.meas = {"near": {}, "mlp": {}}; o["meas"].level.sweeps = {}; self.refresh_all()

    def keep(self):
        """Ask about unsaved changes. False: the user changed their mind."""
        if not self.dirty or not (self.project.measurements or self.project.scenarios):
            return True
        return self.ask_save(t("Сохранить изменения в проекте?", "Save the changes to the project?"), t("Не сохранять", "Do not save"))

    def choose(self, text, *names, default=0):
        """A question with its own buttons → number of the pressed one. Esc and the cross mean the last one (cancel)."""
        b = W.QMessageBox(W.QMessageBox.Icon.Question, B.APP, text, parent=self); r = W.QMessageBox.ButtonRole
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
            W.QMessageBox.warning(self, B.APP, t("Не удалось открыть: ", "Cannot open: ") + tr(str(e))); return False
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
            W.QMessageBox.warning(self, B.APP, t("Не удалось сохранить: ", "Cannot save: ") + str(e)); return False
        self.path = fn; self.dirty = False; self.cfg.recent = fn; self.cfg.save(); self.title(); self.say(t("Проект сохранён.", "Project saved.")); return True

    def autosave(self):
        if self.dirty and self.path.endswith(".limealign") and not self.job.busy() and not self.pages["opt"].busy():
            self.write(self.path)

    # ---- view
    def fill_panels(self):
        """Panels of the open page: ticked means shown."""
        m = self.pn_menu; m.clear()
        for d in self.pages[self.cur].docks:
            a = m.addAction(d.windowTitle()); a.setCheckable(True); a.setChecked(not d.isHidden()); a.triggered.connect(lambda on, d=d: self.show_panel(d, on))
        m.addSeparator(); m.addAction(t("Вернуть всё на место", "Put everything back"), self.panels)

    def show_panel(self, d, on):
        d.setVisible(on)
        if on:
            d.raise_()                          # if the panel is a tab behind another one, bring it to the front

    def panels(self):
        x = self.pages[self.cur]
        x.put_back(self.state[self.cur])

    def full(self):
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    def set_lang(self, i):
        if (B.LANG == "en") != bool(i) and self.idle():
            self.cfg.lang = B.LANG = I18.LANG = "en" if i else "ru"; qt_texts(W.QApplication.instance()); self.rebuild()
        else:
            self.lang.setCurrentIndex(B.LANG == "en")

    def set_theme(self):
        if self.idle():
            self.cfg.theme = "light" if B.THEME == "dark" else "dark"; B.set_theme(self.cfg.theme); B.paint(W.QApplication.instance()); self.rebuild()

    def rebuild(self):
        """A new window in the same place: language and colours are needed by all elements at once."""
        self.pages["opt"].manual(False); self.cfg.save(); shown = [k for k in ("splw", "genw") if getattr(self, k) is not None and getattr(self, k).isVisible()]; [getattr(self, k).close() for k in ("splw", "genw", "placew") if getattr(self, k) is not None]
        w = Main(self.cfg, self.project, self.cur, self.path, self.dirty); w.setGeometry(self.geometry()); w.showFullScreen() if self.isFullScreen() else w.showMaximized() if self.isMaximized() else w.show()
        for k, x in self.pages.items():
            w.pages[k].put_back(x.saveState())
            if hasattr(x, "kind") and x.kind.value != w.pages[k].kind.value:
                w.pages[k].kind.set(x.kind.value); w.stale.add(k)
        o, n = self.pages["opt"], w.pages["opt"]; n.vsubs.setChecked(o.vsubs.isChecked()); n.vph.setChecked(o.vph.isChecked()); n.where.set(o.where.value); w.sp.setSizes(self.sp.sizes()); w.show_page(self.cur, True); w.open_spl() if "splw" in shown else None; w.open_gen() if "genw" in shown else None
        W.QApplication.instance().win = w; self.replacing = True; self.lime.tm.stop(); self.auto.stop(); self.close(); self.deleteLater()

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
        self.ear.tm.stop(); self.ear.close(); [w.close() for w in (self.splw, self.genw, self.placew) if w is not None]; super().closeEvent(e)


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
    B.LANG = I18.LANG = cfg.lang; B.set_theme(cfg.theme); app = W.QApplication.instance() or W.QApplication(sys.argv[:1]); app.setStyle("Fusion"); app.setApplicationName(B.APP); app.setFont(QtGui.QFont("Segoe UI" if sys.platform == "win32" else "Inter", 10)); pg.setConfigOptions(antialias=True); B.paint(app); qt_texts(app); app.setWindowIcon(QtGui.QIcon(f"{B.IMG}/icon.png")); app.setDesktopFileName("limealign"); return app


def main():
    if "--selftest" in sys.argv:
        from .selftest import run
        return run(sys.argv[sys.argv.index("--selftest") + 1:])
    cfg = H.Config(); app = make_app(cfg); fn = next((x for x in sys.argv[1:] if os.path.isfile(x)), ""); first = not os.path.isfile(H.CONFIG)
    sp = Splash() if wanted(cfg) else None
    if sp:
        sp.start()
    app.win = Main(cfg, page="help" if first else "meas"); cfg.save()
    if fn:
        QtCore.QTimer.singleShot(0, lambda: app.win.load(os.path.abspath(fn)))
    if sp:
        app.setQuitOnLastWindowClosed(False); sp.finish(lambda: (app.win.show(), app.win.raise_(), app.win.activateWindow(), app.setQuitOnLastWindowClosed(True)))
    else:
        app.win.show()
    return app.exec()
