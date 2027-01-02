"""Settings: audio, sweep, miniDSP or an own equalizer, language and theme. They open in a window of their own over the program."""
from __future__ import annotations

import os
import sys

from PySide6 import QtCore, QtGui, QtWidgets as W
from PySide6.QtCore import Qt

from subopt import apo as A, device, measure as M
from subopt.apo import CHANNELS
from subopt.i18n import tr
from . import base as B, hw as H, trouble
from .base import t, label, button, row, check, num, combo, frame, Segments, DockPage, LogBox, clear_layout


class HardwarePage(DockPage):
    def __init__(self, app):
        super().__init__(app); self.hw = app.cfg.hw; hw = self.hw; self.lock = True
        c = W.QWidget(); c.setObjectName("page"); sc = W.QScrollArea(); sc.setWidgetResizable(True); sc.setFrameShape(W.QFrame.Shape.NoFrame); sc.setWidget(c); sc.setStyleSheet(f"QScrollArea {{ background: {B.BG}; }}"); self.setCentralWidget(sc)
        v = W.QVBoxLayout(c); v.setContentsMargins(24, 16, 24, 16); v.setSpacing(8); self.sc = sc
        self.lang = B.Combo(); self.lang.addItems(["Русский", "English"]); self.lang.setCurrentIndex(B.LANG == "en"); self.lang.activated.connect(app.set_lang); self.lang.setAccessibleName(t("Язык", "Language")); dark = B.THEME == "dark"; self.theme = button(t("Светлая тема", "Light theme") if dark else t("Тёмная тема", "Dark theme"), app.set_theme); self.theme.setIcon(QtGui.QIcon(f"{B.IMG}/{'sun' if dark else 'moon'}.svg"))
        f, a = frame(t("Программа", "Program")); v.addWidget(f); a.addLayout(row(label(t("Язык", "Language"), "muted"), self.lang, self.theme, button(t("Полный экран", "Full screen"), lambda: (app.close_settings(), app.full()), tip=t("Во весь экран и обратно. С клавиатуры — F11; на ноутбуках часто Fn + F11.", "Full screen and back. On the keyboard: F11; on laptops often Fn + F11.")), None, label(B.VERSION, "muted")))
        f, a = frame(); v.addWidget(f); self.en = check(t("Разрешить доступ к микрофону, звуковому выходу и miniDSP или Equalizer APO", "Allow access to the microphone, audio output and miniDSP or Equalizer APO"), hw["enabled"], lambda _=0: self.save()); a.addWidget(self.en)
        a.addWidget(label(t("Выключено — программа работает только с файлами. Интернет и права администратора не нужны никогда.", "When off, the program works with files only. It never needs the internet or administrator rights."), "muted", True))
        g = W.QGridLayout(); g.setSpacing(8); v.addLayout(g); v.addStretch(1)
        # --- audio
        f, a = frame(t("Звук", "Audio")); g.addWidget(f, 0, 0, 2, 1); self.back = Segments([("soundcard", t("Звуковая карта", "Sound card")), ("sim", t("Симулятор", "Simulator"))], hw["backend"]); self.back.changed.connect(lambda _k: self.save()); a.addLayout(row(self.back, None))
        self.simnote = label(t("Симулятор отвечает замерами открытого проекта. Железо не нужно, звук не играет: можно попробовать всё без риска.", "The simulator answers with the measurements of the open project. No hardware, no sound: try everything safely."), "muted", True); a.addWidget(self.simnote)
        self.real = W.QWidget(); q = W.QGridLayout(self.real); q.setContentsMargins(0, 0, 0, 0); a.addWidget(self.real); self.f = {}
        self.ind, self.outd = combo([]), combo([]); [x.setSizeAdjustPolicy(W.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon) or x.setMinimumContentsLength(18) for x in (self.ind, self.outd)]
        for x in (self.ind, self.outd):
            x.activated.connect(lambda _i: self.save())

        def add(r, n, w, tip=None):
            l1 = label(n, "muted"); q.addWidget(l1, r, 0); q.addWidget(w, r, 1)
            if tip:
                w.setToolTip(f"<p>{tip}</p>"); l1.setToolTip(f"<p>{tip}</p>")
        add(0, t("Микрофон", "Microphone"), self.ind); add(1, t("Канал микрофона", "Microphone channel"), self.n("in_ch", 1, 32)); add(2, t("Выход", "Output"), self.outd); add(3, t("Каналов выхода", "Output channels"), self.n("n_out", 1, 32), t("HDMI на ресивер обычно 8 (7.1), USB miniDSP — 2", "HDMI to a receiver is usually 8 (7.1), a USB miniDSP is 2"))
        add(4, t("Канал саба", "Sub channel"), self.n("sub_ch", 1, 32), t("В Windows 7.1: 1 L, 2 R, 3 C, 4 LFE", "In Windows 7.1: 1 L, 2 R, 3 C, 4 LFE")); add(5, t("Канал опоры, 0 — нет", "Reference channel, 0 = none"), self.n("ref_ch", 0, 32), t("Опорный сигнал времени, обычно центр (3). Без него задержки между замерами не сравнимы", "The timing reference, usually the center (3). Without it, delays between measurements cannot be compared"))
        q.setColumnStretch(1, 1); a.addLayout(row(button(t("Обновить устройства", "Refresh devices"), self.devices), None)); a.addSpacing(4)
        a.addWidget(label(t("Файлы калибровки микрофона", "Microphone calibration files"), "muted")); self.cal, self.cal0 = label("", None, True), label("", None, True)
        for w, k, n, tip in ((self.cal, "cal_path", t("90°, на местах", "90°, at the seats"), t("Микрофон смотрит в потолок. Обычно в имени файла есть 90deg", "The microphone points at the ceiling. The file name usually has 90deg")), (self.cal0, "cal_path0", t("0°, вблизи", "0°, near field"), t("Микрофон смотрит на диффузор. Обычно это файл без 90deg в имени", "The microphone points at the cone. Usually the file without 90deg in its name"))):
            w.setToolTip(f"<p>{tip}</p>"); a.addLayout(row(label(n, "muted"), w, None, button(t("Выбрать", "Choose"), lambda k=k: self.pick_cal(k), tip=tip), button("✕", lambda k=k: self.set_cal("", k), tip=t("Убрать", "Remove"))))
        self.excl = check(t("Монопольный режим WASAPI", "WASAPI exclusive mode"), hw["exclusive"], lambda _=0: self.save(), t("Звук идёт мимо микшера и «улучшений» Windows, другие программы в это время молчат. Для устройств, у которых в названии WASAPI. С Equalizer APO не работает: звук прошёл бы мимо его фильтров.", "Sound bypasses the Windows mixer and enhancements; other programs stay silent meanwhile. For devices with WASAPI in the name. Not with Equalizer APO: the sound would bypass its filters.")); a.addWidget(self.excl)
        a.addWidget(label(t("Уровень в дБ SPL", "Level in dB SPL"), "muted")); self.spl = label("", None, True); a.addWidget(self.spl); a.addLayout(row(button(t("Калибровать в SPL-метре", "Calibrate in the SPL meter"), lambda: (app.close_settings(), app.open_spl())), button(t("Сбросить", "Reset"), self.drop_spl), None)); a.addStretch(1)
        # --- equalizer
        f, a = frame(t("Чем управляем сабами", "What controls the subs")); g.addWidget(f, 0, 1); self.eq = Segments([("mini", "miniDSP"), ("apo", "Equalizer APO"), ("own", t("Свой эквалайзер", "Own equalizer"))], "mini"); self.eq.changed.connect(self.pick_eq); a.addLayout(row(self.eq, None))
        self.mini = W.QWidget(); m = W.QVBoxLayout(self.mini); m.setContentsMargins(0, 0, 0, 0); m.setSpacing(8); a.addWidget(self.mini)
        self.dm = Segments([("cli", t("Сама по USB", "By itself over USB")), ("manual", t("Вручную, файлами", "Manually, with files"))], hw["dsp_mode"]); self.dm.changed.connect(lambda _k: self.save()); m.addLayout(row(self.dm, None))
        self.cli = W.QWidget(); k = W.QVBoxLayout(self.cli); k.setContentsMargins(0, 0, 0, 0); m.addWidget(self.cli); self.link = Segments([("rs", "minidsp-rs"), ("usb", t("Встроенная, 2x4 HD", "Built-in, 2x4 HD"))], hw["link"]); self.link.changed.connect(lambda _k: self.save()); self.link.setToolTip("<p>" + t("minidsp-rs: отдельная программа, знает много моделей. Встроенная связь: ничего ставить не надо, но только miniDSP 2x4 HD.", "minidsp-rs: a separate program that knows many models. Built-in link: nothing to install, but only the miniDSP 2x4 HD.") + "</p>"); k.addLayout(row(label(t("Связь", "Link"), "muted"), self.link, None))
        self.exe = label("", "muted", True); k.addWidget(self.exe); self.xb = button(t("Указать minidsp-rs", "Locate minidsp-rs"), self.pick_exe, tip=t("Бесплатная открытая программа minidsp. С USB работает она, Lime Align лишь запускает её.", "The free open-source minidsp program. It talks to USB; Lime Align only runs it.")); k.addLayout(row(self.xb, button(t("Найти устройство", "Find the device"), self.probe), None))
        self.linkn = label(t("Встроенная связь новая и на настоящем miniDSP ещё не проверена. Первую запись сделайте в свободный пресет с выключенными усилителями.", "The built-in link is new and has not been tested on a real miniDSP yet. Make the first write to a spare preset with the amplifiers off."), None, True); self.linkn.setStyleSheet(f"color: {B.WARN};"); k.addWidget(self.linkn)
        self.idx = W.QLineEdit(str(hw["dev_index"])); self.idx.setMaximumWidth(60); self.idx.setPlaceholderText("0"); self.idx.editingFinished.connect(self.save); self.pr = combo(["1", "2", "3", "4"], int(hw["preset"]) - 1, self.save)
        from subopt.minidsp_cli import FS_LIST
        self.fsl = [str(x) for x in FS_LIST]; self.fs = combo(self.fsl, self.fsl.index(str(hw["dsp_fs"])) if str(hw["dsp_fs"]) in self.fsl else 0, self.save, t("Под неё считаются биквады. miniDSP 2x4 HD — 96000, 2x4 и 10x10 HD — 48000. С неверной частотой фильтры сдвинутся вдвое.", "Biquads are computed for it. miniDSP 2x4 HD is 96000, 2x4 and 10x10 HD are 48000. With a wrong rate the filters shift by a factor of two."))
        m.addLayout(row(label(t("Пресет", "Preset"), "muted"), self.pr, label(t("Частота DSP", "DSP rate"), "muted"), self.fs, label(t("Устройство №", "Device no."), "muted"), self.idx, None))
        self.sub = check(t("Записывать сабсоник в кроссовер выхода", "Write subsonic to the output crossover"), hw["subsonic"], lambda _=0: self.save()); m.addWidget(self.sub); self.rt = check(t("Задавать, с какого входа играет каждый саб", "Set which input feeds each sub"), hw["routing_on"], lambda _=0: self.save()); m.addWidget(self.rt); self.rb = W.QVBoxLayout(); m.addLayout(self.rb); m.addLayout(self.shared_row())
        self.zero = label("", None, True); m.addWidget(self.zero); self.zb = button(t("Сбросить выровненный gain", "Reset the matched gain"), self.reset_zero, tip=t("Записать 0 дБ на выходы сабов и забыть выравнивание в этом пресете", "Write 0 dB to the sub outputs and forget the matching in this preset")); m.addLayout(row(self.zb, button(t("Показать команды", "Show commands"), self.preview, tip=t("Что будет отправлено для выбранного сценария. Ничего не пишется.", "What would be sent for the selected scenario. Nothing is written.")), None))
        w = label(t("Перед первой записью сохраните конфигурацию в программе miniDSP и закройте её: с устройством работает только одна программа.", "Before the first write, save the configuration in the miniDSP app and close it: only one program can use the device."), None, True); w.setStyleSheet(f"color: {B.WARN};"); m.addWidget(w)
        self.apo = W.QWidget(); m = W.QVBoxLayout(self.apo); m.setContentsMargins(0, 0, 0, 0); m.setSpacing(8); a.addWidget(self.apo); m.addWidget(label(t("Для сабов, подключённых к звуковой карте компьютера. Программа пишет настройки сама, применяются они сразу.", "For subs connected to the computer's sound card. The program writes the settings itself and they apply at once."), "muted", True))
        self.adir = label("", None, True); m.addWidget(self.adir); m.addLayout(row(button(t("Выбрать папку config", "Choose the config folder"), self.pick_apo), button(t("Показать файл", "Show the file"), self.show_apo), button(t("Отключить", "Turn off"), self.off_apo, tip=t("Equalizer APO перестанет обрабатывать сабы, пока вы не загрузите сценарий снова", "Equalizer APO stops processing the subs until you upload a scenario again")), None))
        self.asrc = combo(CHANNELS, CHANNELS.index(hw["apo_src"]), self.save, t("С какого канала брать бас. Проигрыватель и свип отправляют его сюда, обычно это LFE", "Which channel carries the bass. The player and the sweep send it here, usually LFE")); m.addLayout(row(label(t("Бас берётся с канала", "Bass comes from channel"), "muted"), self.asrc, None)); self.ash = check(t("Разрешить общий PEQ для всех сабов", "Allow a shared PEQ for all subs"), hw["shared"] != "off", self.pick_ash, t("Сначала сабы сводятся своими фильтрами, потом общий PEQ выравнивает сумму", "The subs are aligned with their own filters first, then the shared PEQ evens out the sum")); m.addWidget(self.ash); self.azero = label("", None, True); m.addWidget(self.azero); self.azb = button(t("Сбросить выровненный gain", "Reset the matched gain"), self.reset_zero); m.addLayout(row(self.azb, None)); self.awarn = label("", None, True); self.awarn.setStyleSheet(f"color: {B.WARN};"); m.addWidget(self.awarn)
        self.own = W.QWidget(); o = W.QVBoxLayout(self.own); o.setContentsMargins(0, 0, 0, 0); a.addWidget(self.own); self.own_form(o); a.addStretch(1)
        # --- sweep
        f, a = frame(t("Свип", "Sweep")); g.addWidget(f, 1, 1); q2 = W.QGridLayout(); a.addLayout(q2); s = hw["sweep"]; self.sv = {}; hz, sec = t(" Гц", " Hz"), t(" с", " s")
        for i, (k_, n, lo, hi, dec, suf, st) in enumerate((("level_dbfs", t("Уровень", "Level"), -60, M.MAX_LEVEL_DBFS, 1, " dBFS", 1), ("length_s", t("Длительность", "Length"), 1, 60, 1, sec, 1), ("f1", t("От", "From"), 5, 200, 0, hz, 1), ("f2", t("До", "To"), 50, 2000, 0, hz, 10), ("tail_s", t("Хвост", "Tail"), 0.2, 10, 1, sec, 0.5), ("lead_s", t("Тон перед замером", "Tone before measuring"), 0, 15, 1, sec, 0.5), ("noise_s", t("Замер шума", "Noise time"), 1, 30, 0, sec, 1), ("ir_right_ms", t("Окно импульса", "Impulse window"), 100, 5000, 0, t(" мс", " ms"), 100), ("fs", t("Дискретизация", "Sample rate"), 8000, 192000, 0, hz, 100))):
            x = self.sv[k_] = num(s[k_], lo, hi, dec, suf, st); x.valueChanged.connect(lambda _v: self.save()); q2.addWidget(label(n, "muted"), i // 2, i % 2 * 2); q2.addWidget(x, i // 2, i % 2 * 2 + 1)
        self.sv["lead_s"].setToolTip("<p>" + t("Негромкий низкий тон перед каждым замером. Он будит ресивер и сабы, а программа по нему проверяет, что саб играет с самого начала. Если саб просыпается дольше, увеличьте время. 0 — без тона.", "A low tone before every measurement. It wakes the receiver and the subs, and shows the program that the sub plays from the very start. If a sub takes longer to wake up, make it longer. 0: no tone.") + "</p>")
        g.setColumnStretch(0, 1); g.setColumnStretch(1, 1); self.log = LogBox(); self.log.setFixedHeight(110); self.log.hide(); v.addWidget(self.log); self.rst = button(t("Сбросить настройки оборудования", "Reset the hardware settings"), self.reset_all, tip=t("Вернуть всё в этом окне к начальным значениям. Сначала спросит.", "Return everything in this window to its initial state. It asks first.")); v.addLayout(row(None, self.rst)); self.lock = False

    def shared_row(self):
        """Shared PEQ on the miniDSP input: the program cannot find out what goes through the input."""
        self.shk = ["off", "subs", "all"]; self.sh = combo([t("не использовать", "not used"), t("через вход идут только сабы", "only subs use the input"), t("через вход идут сабы и колонки", "subs and speakers use the input")], 0, self.pick_shared, t("Общий PEQ на входе одинаково действует на все сабы: их свои фильтры освобождаются для сведения, и результат точнее.", "A shared PEQ on the input acts on all subs equally: their own filters are freed for alignment, and the result is better.")); self.shi = combo([t("вход 1", "input 1"), t("вход 2", "input 2"), t("входы 1 и 2", "inputs 1 and 2")], 0, self.save, t("Вход miniDSP, на который приходит бас", "The miniDSP input that carries the bass")); self.shn = label("", None, True)
        v = W.QVBoxLayout(); v.setSpacing(4); v.addLayout(row(label(t("Общий PEQ на входе", "Shared input PEQ"), "muted"), self.sh, self.shi, None)); v.addWidget(self.shn); return v

    def pick_shared(self):
        k = self.shk[self.sh.currentIndex()]; old = self.hw["shared"]
        if k != "off" and old == "off" and not self.app.yes(t("Программа будет записывать и стирать фильтры PEQ на входе сабов. То, что стоит там сейчас, пропадёт при первой записи, вернуть его можно только из файла конфигурации miniDSP. Включить?", "The program will write and erase the PEQ filters on the subs' input. Whatever is there now is lost at the first write and can only be restored from a miniDSP configuration file. Turn on?")):
            self.sh.setCurrentIndex(0); return
        self.hw["shared"] = k; self.app.hw_changed()

    def pick_ash(self, on):
        if not self.lock:
            self.hw["shared"] = "subs" if on else "off"; self.app.hw_changed()

    def n(self, k, a, b):
        x = self.f[k] = num(self.hw[k], a, b, 0, w=90); x.valueChanged.connect(lambda _v: self.save()); return x

    def own_form(self, o):
        self.o = {}; g = W.QGridLayout(); o.addLayout(g); d = device.DEFAULT; T = t
        self.tpl = combo([T("Заготовка…", "Template…")] + [tr(x) for x in device.PRESETS], 0, self.own_tpl); self.on = W.QLineEdit(); self.on.editingFinished.connect(self.own_save); g.addWidget(label(T("Название", "Name"), "muted"), 0, 0); g.addWidget(self.on, 0, 1, 1, 2); g.addWidget(self.tpl, 0, 3)
        L = [(T("Полос PEQ / all-pass", "PEQ / all-pass bands"), (("n_peq", 0, 20, 0), ("n_ap", 0, 4, 0))), (T("Общих полос PEQ на все сабы", "Shared PEQ bands for all subs"), (("n_shared", 0, 20, 0),)), (T("Частота от, до, шаг, Гц", "Frequency from, to, step, Hz"), (("f_min", 1, 1000, 1), ("f_max", 1, 1000, 1), ("f_step", 0, 100, 2))), (T("Усиление от, до, шаг, дБ", "Gain from, to, step, dB"), (("g_min", -40, 0, 1), ("g_max", 0, 24, 1), ("g_step", 0, 6, 2))),
             (T("Q или ширина от, до, шаг", "Q or width from, to, step"), (("q_min", 0.01, 100, 2), ("q_max", 0.01, 100, 2), ("q_step", 0, 10, 2))), (T("Задержка до, шаг, мс", "Delay up to, step, ms"), (("delay_max", 0, 200, 2), ("delay_step", 0, 10, 3))), (T("Уровень саба от, до, шаг, дБ", "Sub level from, to, step, dB"), (("trim_min", -60, 0, 1), ("trim_max", 0, 24, 1), ("trim_step", 0, 6, 2)))]
        for r, (n, ks) in enumerate(L, 1):
            g.addWidget(label(n, "muted"), r, 0)
            for c, (k, a, b, dec) in enumerate(ks, 1):
                x = self.o[k] = num(d[k], a, b, dec, w=92); x.valueChanged.connect(lambda _v: self.own_save()); g.addWidget(x, r, c)
        self.ow = combo([T("добротность Q", "Q factor"), T("ширина в октавах", "width in octaves")], 0, self.own_width); self.ofl = W.QLineEdit(); self.ofl.setPlaceholderText("20 25 31.5 40 …"); self.ofl.editingFinished.connect(self.own_save)
        g.addWidget(label(T("Ширина задаётся как", "Width is set as"), "muted"), 8, 0); g.addWidget(self.ow, 8, 1, 1, 3); g.addWidget(label(T("Фиксированные частоты, если есть", "Fixed frequencies, if any"), "muted"), 9, 0); g.addWidget(self.ofl, 9, 1, 1, 3)
        self.opol, self.ohp = check(T("Есть полярность", "Has polarity"), fn=lambda _=0: self.own_save()), check(T("Есть сабсоник", "Has subsonic"), fn=lambda _=0: self.own_save()); self.olt = check("Linkwitz transform", fn=lambda _=0: self.own_save(), tip=T("Устройство умеет Linkwitz transform или принимает готовые биквады", "The device has a Linkwitz transform or accepts raw biquads")); o.addLayout(row(self.opol, self.ohp, self.olt, None)); o.addWidget(label(T("Шаг 0 — плавная регулировка. Расчёт сразу ищет значения, которые можно набрать на устройстве.", "Step 0 means continuous. The run searches only values you can dial in."), "muted", True))

    def own_fill(self):
        d = {**device.DEFAULT, **(self.p.settings.device or {})}; self.lock = True; self.on.setText(d["name"]); self.ofl.setText(str(d["f_list"])); self.ow.setCurrentIndex(d["width"] != "Q"); self.opol.setChecked(d["polarity"]); self.ohp.setChecked(d["hpf"]); self.olt.setChecked(bool(d["lt"]))
        for k, x in self.o.items():
            x.setValue(float(d[k]))
        self.lock = False

    def own_save(self):
        if self.lock:
            return
        d = {**device.DEFAULT, **(self.p.settings.device or {})}; d.update({k: int(x.value()) if k in ("n_peq", "n_ap", "n_shared") else x.value() for k, x in self.o.items()}); d.update(name=self.on.text().strip() or "EQ", f_list=self.ofl.text().strip(), width="BW" if self.ow.currentIndex() else "Q", polarity=self.opol.isChecked(), hpf=self.ohp.isChecked(), lt=self.olt.isChecked())
        try:
            device.check(d)
        except ValueError as e:
            return self.app.say(tr(str(e)))
        self.p.settings.device = d; self.app.touch(); self.app.stale_all("hw")

    def own_width(self):
        if not self.lock:
            self.lock = True
            for k, x in zip(("q_min", "q_max", "q_step"), (0.1, 2, 0.05) if self.ow.currentIndex() else (0.5, 10, 0.1)):
                self.o[k].setValue(x)
            self.lock = False; self.own_save()

    def own_tpl(self):
        i = self.tpl.currentIndex()
        if i:
            self.p.settings.device = {**device.DEFAULT, **list(device.PRESETS.values())[i - 1], "name": self.on.text().strip() or "EQ", "enabled": True}; self.tpl.setCurrentIndex(0); self.own_fill(); self.app.touch(); self.app.stale_all("hw")

    def pick_eq(self, k):
        if self.lock:
            return
        self.p.settings.device = {**device.DEFAULT, **(self.p.settings.device or {}), "enabled": k == "own"}; self.app.cfg.own_eq = k == "own"; self.hw["dsp_kind"] = "apo" if k == "apo" else "mini" if k == "mini" else self.hw["dsp_kind"]; self.guess_apo(); self.app.cfg.save(); self.app.hw_changed(); self.app.touch()

    # ---- common
    def refresh(self):
        hw = self.hw; self.lock = True; own = H.own_eq(self.p); apo = hw["dsp_kind"] == "apo" and not own; self.eq.set("own" if own else "apo" if apo else "mini"); self.mini.setVisible(not own and not apo); self.apo.setVisible(apo); self.fill_apo() if apo else None; self.own.setVisible(own); sim = hw["backend"] == "sim"; self.back.set(hw["backend"]); self.dm.set(hw["dsp_mode"]); self.en.setChecked(hw["enabled"]); self.real.setVisible(not sim); self.simnote.setVisible(sim); self.cli.setVisible(hw["dsp_mode"] == "cli" and not sim)
        for k, x in self.f.items():
            x.setValue(int(hw[k]))
        for k, x in self.sv.items():
            x.setValue(float(hw["sweep"][k]))
        self.pr.setCurrentIndex(int(hw["preset"]) - 1); self.idx.setText(str(hw["dev_index"])); self.sub.setChecked(hw["subsonic"]); self.rt.setChecked(hw["routing_on"]); self.exe.setText("minidsp-rs: " + (hw["exe"] or t("не указан", "not set"))); usb = hw["link"] == "usb"; self.link.set(hw["link"]); self.exe.setVisible(not usb); self.xb.setVisible(not usb); self.linkn.setVisible(usb); self.fs.setEnabled(not (usb and hw["dsp_mode"] == "cli"))
        if str(hw["dsp_fs"]) in self.fsl:
            self.fs.setCurrentIndex(self.fsl.index(str(hw["dsp_fs"])))
        for x, k in ((self.ind, "in_dev"), (self.outd, "out_dev")):
            if x.count() == 0 or hw[k] and x.findText(hw[k]) < 0:
                n = [x.itemText(i) for i in range(1, x.count())]; x.clear(); x.addItems([t("по умолчанию", "default")] + ([hw[k]] if hw[k] and hw[k] not in n else []) + n)
            x.setCurrentIndex(max(0, x.findText(hw[k])) if hw[k] else 0)
        self.cal.setText(os.path.basename(hw["cal_path"]) or t("не выбран", "not chosen")); self.cal0.setText(os.path.basename(hw["cal_path0"]) or t("не выбран", "not chosen")); wx = "WASAPI" in hw["in_dev"] or "WASAPI" in hw["out_dev"]; self.excl.setVisible(sys.platform == "win32" or hw["exclusive"]); self.excl.setEnabled(not apo and (wx or hw["exclusive"])); self.excl.setChecked(hw["exclusive"] and not apo)
        self.sh.setCurrentIndex(self.shk.index(hw["shared"]) if hw["shared"] in self.shk else 0); self.shi.setVisible(hw["shared"] != "off" and not hw["routing_on"]); self.shi.setCurrentIndex(["1", "2", "12"].index(str(hw["shared_in"])) if str(hw["shared_in"]) in ("1", "2", "12") else 0); self.ash.setChecked(hw["shared"] != "off"); fc = H.MM.options(self.p.settings)["fc"]
        self.shn.setVisible(hw["shared"] == "all"); self.shn.setStyleSheet(f"color: {B.WARN};"); self.shn.setText(t(f"Общий PEQ ставится только ниже раздела ({fc:g} Гц, страница «Колонки»). Бас самих колонок он тоже немного изменит: после загрузки перемерьте колонки и стык.", f"The shared PEQ is used only below the crossover ({fc:g} Hz, Speakers page). It also changes the speakers' own bass a little: measure the speakers and the blend again after uploading.")); c = self.app.cfg.mic.get(hw["in_dev"] or "default") or self.app.cfg.mic.get(hw["in_dev"].rsplit(" · ", 1)[0]); _o, how = H.mic_offset(self.app.cfg, H.load_cal(hw))
        self.spl.setText(t(f"По внешнему прибору, {c['date']}", f"Matched to a meter, {c['date']}") if c else t("Примерно, по файлу микрофона", "Approximate, from the microphone file") if how else t("Нет: уровни относительные", "None: levels are relative"))
        z = self.app.cfg.zero.get(self.app.cfg.key()); self.zero.setText(t(f"Выровненный gain в пресете {hw['preset']}: ", f"Matched gain in preset {hw['preset']}: ") + (", ".join(f"{t('выход', 'output')} {int(k) + 1} {v:+.1f}" for k, v in sorted(z.items())) + t(" дБ", " dB") if z else t("ещё не задан", "not set yet"))); self.zb.setEnabled(bool(z) and H.auto_dsp(self.app)); clear_layout(self.rb)
        if hw["routing_on"]:
            K = ["1", "2", "12"]
            for s in self.p.subs:
                w = combo([t("вход 1", "input 1"), t("вход 2", "input 2"), t("входы 1 и 2", "inputs 1 and 2")], K.index(str(s.get("dsp_in", "1"))) if str(s.get("dsp_in", "1")) in K else 0); w.activated.connect(lambda i, s=s: (s.update(dsp_in=K[i]), self.app.touch())); self.rb.addLayout(row(label(s["name"]), w, None))
        self.lock = False
        if own:
            self.own_fill()

    def save(self):
        if self.lock:
            return
        hw = self.hw; hw.update(apo_src=CHANNELS[self.asrc.currentIndex()], enabled=self.en.isChecked(), backend=self.back.value, dsp_mode=self.dm.value, link=self.link.value, preset=self.pr.currentIndex() + 1, dsp_fs=self.fs.currentText(), subsonic=self.sub.isChecked(), exclusive=self.excl.isChecked() if self.excl.isEnabled() else hw["exclusive"], shared_in=("1", "2", "12")[self.shi.currentIndex()], routing_on=self.rt.isChecked(), in_dev=self.ind.currentText() if self.ind.currentIndex() > 0 else "", out_dev=self.outd.currentText() if self.outd.currentIndex() > 0 else "")
        i = self.idx.text().strip(); hw["dev_index"] = i if i.isdigit() else ""
        if hw["link"] == "usb" and hw["dsp_mode"] == "cli":
            hw["dsp_fs"] = "96000"              # the only rate of a 2x4 HD
        for k, x in self.f.items():
            hw[k] = int(x.value())
        for k, x in self.sv.items():
            hw["sweep"][k] = int(x.value()) if k == "fs" else x.value()
        need = max(hw["sub_ch"], hw["ref_ch"]); few = hw["n_out"] < need; hw["n_out"] = max(hw["n_out"], need); hw["sweep"]["f2"] = max(hw["sweep"]["f2"], hw["sweep"]["f1"] + 20); self.app.hw_changed()
        if few:                                 # otherwise the number jumps back without a word
            self.app.say(t("«Каналов выхода» не может быть меньше, чем «Канал саба» и «Канал опоры». Сначала уменьшите их.", "Output channels cannot be fewer than Sub channel and Reference channel. Lower those first."))

    def say(self, x):
        self.log.show(); self.log.add(x)

    def devices(self):
        if not self.hw["enabled"]:
            return self.app.say(t("Сначала разрешите доступ наверху «Настроек».", "Allow access at the top of Settings first."))
        try:
            from subopt.audio_io import SoundCard, label as dev_name
            ds = SoundCard.devices()
        except Exception as e:                  # noqa: BLE001
            trouble.show(self.app, e); return
        self.lock = True
        for x, k, m in ((self.ind, "in_dev", "max_in"), (self.outd, "out_dev", "max_out")):
            x.clear(); x.addItems([t("по умолчанию", "default")] + list(dict.fromkeys(dev_name(d, ds) for d in ds if d[m] > 0)))
        self.lock = False; self.refresh(); [self.say(f"{d['name']} ({d['api']}) · " + t(f"вход {d['max_in']}, выход {d['max_out']}, {d['sr']:g} Гц", f"in {d['max_in']}, out {d['max_out']}, {d['sr']:g} Hz")) for d in ds]

    def pick_cal(self, k="cal_path"):
        fn, _ = W.QFileDialog.getOpenFileName(self, t("Файл калибровки", "Calibration file"), "", "(*.txt *.cal *.frd);;(*)")
        if fn:
            try:
                M.Calibration.load(fn)
            except Exception as e:              # noqa: BLE001
                trouble.show(self.app, e, "cal", fn); return
            other = "cal_path0" if k == "cal_path" else "cal_path"; d, n = os.path.split(fn); a, e = os.path.splitext(n)
            if not self.hw[other]:                  # UMIK files come in pairs: 7012345.txt and 7012345_90deg.txt
                n2 = a.replace("_90deg", "") + e if k == "cal_path" else a + "_90deg" + e
                if n2 != n and os.path.isfile(os.path.join(d, n2)):
                    self.hw[other] = os.path.join(d, n2); self.app.say(t(f"Рядом нашёлся и второй файл: {n2}", f"The second file was found next to it: {n2}"))
            self.set_cal(fn, k)

    def set_cal(self, fn, k="cal_path"):
        self.hw[k] = fn; self.app.hw_changed()

    def drop_spl(self):
        self.app.cfg.mic.pop(self.hw["in_dev"] or "default", None); self.app.hw_changed()

    # ---- Equalizer APO
    def guess_apo(self):
        if self.hw["dsp_kind"] == "apo" and not self.hw["apo_dir"] and os.path.isfile(os.path.join(A.DEFAULT_DIR, "config.txt")):
            self.hw["apo_dir"] = A.DEFAULT_DIR

    def fill_apo(self):
        hw = self.hw; ok = H.apo_ready(hw); sim = hw["backend"] == "sim"; self.asrc.setCurrentIndex(CHANNELS.index(hw["apo_src"])); self.adir.setText(t("Симулятор: файлы не пишутся", "Simulator: no files are written") if sim else (hw["apo_dir"] or t("Папка не указана", "The folder is not set"))); w = []
        if hw["apo_dir"] and not ok:
            w.append(t("В этой папке нет config.txt. Обычно она здесь: ", "There is no config.txt in this folder. Usually it is here: ") + A.DEFAULT_DIR)
        if ok and not sim:
            try:
                n = A.ApoEQ(hw["apo_dir"]).foreign()
            except Exception:                   # noqa: BLE001 — only a hint
                n = 0
            if n:
                w.append(t(f"В config.txt есть другие действующие строки: {n}. Они работают вместе с фильтрами сабов, на время замеров их лучше отключить.", f"config.txt has other active lines: {n}. They work together with the sub filters; better turn them off while measuring."))
        w.append(t("Назначьте сабам каналы на шаге «Подготовка». Не выбирайте каналы, на которых играют колонки.", "Assign channels to the subs on the Preparation step. Do not choose channels used by speakers.")); self.awarn.setText("\n".join(w))
        z = self.app.cfg.zero.get(self.app.cfg.key()); self.azero.setText(t("Выровненный gain: ", "Matched gain: ") + (", ".join(f"{CHANNELS[int(k)]} {v:+.1f}" for k, v in sorted(z.items())) + t(" дБ", " dB") if z else t("ещё не задан", "not set yet"))); self.azb.setEnabled(bool(z) and H.auto_dsp(self.app))

    def pick_apo(self):
        d = W.QFileDialog.getExistingDirectory(self, t("Папка config программы Equalizer APO", "The config folder of Equalizer APO"), self.hw["apo_dir"] or A.DEFAULT_DIR)
        if d:
            if not os.path.isfile(os.path.join(d, "config.txt")) and os.path.isfile(os.path.join(d, "config", "config.txt")):
                d = os.path.join(d, "config")
            self.hw["apo_dir"] = d; self.app.hw_changed()

    def show_apo(self):
        self.say(A.FILE + "\n" + (A.ApoEQ(self.hw["apo_dir"]).text() or t("Файла ещё нет.", "No file yet.")) if self.hw["apo_dir"] else t("Папка не указана.", "The folder is not set."))

    def off_apo(self):
        if H.apo_ready(self.hw) and self.app.idle() and self.app.yes(t("Убрать обработку сабов из Equalizer APO? Сабы на других каналах замолчат: копирование баса тоже выключится.", "Remove the sub processing from Equalizer APO? Subs on other channels go silent: the bass copy is turned off too.")):
            try:
                A.ApoEQ(self.hw["apo_dir"]).remove()
            except Exception as e:              # noqa: BLE001
                trouble.show(self.app, e, "apo"); return
            self.app.cfg.state.pop(self.app.cfg.key(), None); self.app.cfg.save(); self.app.hw_changed()

    def pick_exe(self):
        fn, _ = W.QFileDialog.getOpenFileName(self, "minidsp-rs", "", "minidsp (minidsp*);;(*)")
        if fn:
            self.hw["exe"] = fn; self.app.hw_changed()

    def probe(self):
        if self.app.need_hw():
            who = "minidsp-rs: " if self.hw["link"] == "rs" else "USB: "; dsp = H.mini_link({**self.hw, "dev_index": ""})
            self.app.job.start(dsp.probe, lambda r: self.say(who + (str(r).strip() or t("пустой ответ", "empty answer"))), mic=False)

    def reset_all(self):
        """Everything in this window back to the defaults. Projects, levels, SPL calibration and the record of what is in the presets stay."""
        app = self.app
        if not app.idle():
            return
        txt = t("Сбросить настройки оборудования?\n\nСбросятся: микрофон, выход и каналы, свип, пути к файлам калибровки, выбор эквалайзера, пресет, папки и доступ к оборудованию.\n\nОстанутся: проекты и замеры, язык и тема, калибровка SPL, выровненные уровни сабов и память о том, что записано в пресеты. В сам эквалайзер ничего не пишется.",
                "Reset the hardware settings?\n\nReset: microphone, output and channels, sweep, paths to the calibration files, choice of equalizer, preset, folders and access to the hardware.\n\nKept: projects and measurements, language and theme, SPL calibration, matched sub levels and the record of what is in the presets. Nothing is written to the equalizer itself.")
        if app.choose(txt, t("Сбросить", "Reset"), t("Отмена", "Cancel"), default=1) == 0:
            app.cfg.reset_hw(); self.devs = None; [x.clear() for x in (self.ind, self.outd)]
            if self.p.settings.device and self.p.settings.device.get("enabled"):
                self.p.settings.device = {**self.p.settings.device, "enabled": False}; app.cfg.own_eq = False; app.cfg.save(); app.touch()
            app.hw_changed(); app.say(t("Настройки оборудования сброшены. Прежние лежат рядом в файле .limealign_qt.json.bak.", "Hardware settings are reset. The old ones are kept next to them in .limealign_qt.json.bak."))

    def reset_zero(self):
        from subopt import gainmatch as G
        app = self.app; p = self.p
        if app.need_hw() and app.yes(t(f"Записать gain 0 дБ на выходы сабов {H.in_place(self.app)} и забыть выравнивание? Фильтры не трогаются.", f"Write 0 dB gain to the sub outputs {H.in_place(self.app)} and forget the matching? Filters are untouched.")):
            def done(_r):
                p.snapshot(t("Перед сбросом gain", "Before resetting the gain")); G.commit(p, {s["id"]: 0.0 for s in p.subs}, "mlp", True, True); p.matched = None; app.cfg.zero.pop(app.cfg.key(), None); app.cfg.save(); app.changed()
            app.job.start(lambda: H.make_rig(app).set_gains({}) or True, done, mic=False)

    def preview(self):
        s = next((x for x in self.p.scenarios if x["name"] == self.p.selected and not x.get("pending")), None)
        if not s or len(s["params"]) != len(self.p.subs):
            return self.app.say(t("Сначала рассчитайте сценарий.", "Compute a scenario first."))
        from subopt.minidsp_cli import preview
        try:
            rt = {H.out_of(self.p, x): H.INPUTS.get(str(x.get("dsp_in", "1")), [0]) for x in self.p.subs} if self.hw["routing_on"] else None
            self.say(s["name"] + "\n" + preview(int(self.hw["preset"]), [(H.out_of(self.p, x), q, c) for x, q, c in zip(self.p.subs, self.p.with_trim(s["params"]), self.p.cons_list())], self.hw["subsonic"], rt, int(self.hw["dsp_fs"]), H.shared_inputs(self.app)))
        except Exception as e:                  # noqa: BLE001
            trouble.show(self.app, e)


class SettingsWindow(W.QDialog):
    """The settings over the program. While they are open, the program waits; every change is saved at once."""

    def __init__(self, app, page):
        super().__init__(app); self.app = app; self.page = page; self.setObjectName("page"); self.setWindowTitle(t("Настройки · ", "Settings · ") + B.APP); self.setWindowModality(Qt.WindowModality.ApplicationModal); v = W.QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0); v.addWidget(page, 1); page.show()
        foot = W.QWidget(); foot.setObjectName("foot"); foot.setAttribute(Qt.WidgetAttribute.WA_StyledBackground); h = W.QHBoxLayout(foot); h.setContentsMargins(24, 10, 24, 10); h.setSpacing(12); v.addWidget(foot)
        self.status = label("", "muted", True); self.status.setMinimumWidth(60); self.status.setSizePolicy(W.QSizePolicy.Policy.Ignored, W.QSizePolicy.Policy.Preferred); self.prog = W.QProgressBar(); self.prog.setTextVisible(False); self.prog.setFixedSize(130, 6); self.stop_b = button(t("Остановить", "Stop"), app.stop, "act"); self.shut = button(t("Закрыть", "Close"), self.close, "go"); self.shut.setMinimumWidth(110)
        h.addWidget(self.status, 1); h.addWidget(self.prog); h.addWidget(self.stop_b); h.addWidget(self.shut); j = app.job; j.statused.connect(self.working); j.progressed.connect(self.working); j.busy_changed.connect(self.busy); app.prog.valueChanged.connect(self.prog.setValue); self.late = QtCore.QTimer(self, singleShot=True, interval=9000); self.late.timeout.connect(lambda: self.busy(j.busy())); self.busy(j.busy())
        for b in self.findChildren(W.QPushButton):
            b.setAutoDefault(False)

    def start(self, place=None):
        """Open over the middle of the program, not larger than the screen."""
        g = self.app.frameGeometry(); a = self.app.screen().availableGeometry(); w, h = min(1120, a.width() - 40), min(900, a.height() - 70)
        if place:
            self.setGeometry(place[0])
        elif not self.isVisible():
            self.resize(w, h); self.move(max(a.left() + 10, min(g.center().x() - w // 2, a.right() - w - 10)), max(a.top() + 10, min(g.center().y() - h // 2, a.bottom() - h - 40)))
        self.busy(self.app.job.busy()); B.front(self) if not self.isVisible() else None; self.show(); self.raise_(); self.activateWindow(); self.shut.setFocus()
        if place:
            W.QApplication.processEvents(QtCore.QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents); self.page.sc.verticalScrollBar().setValue(place[1])

    def place(self):
        return self.geometry(), self.page.sc.verticalScrollBar().value()

    def say(self, text):
        self.status.setText(text); self.status.setToolTip(text); self.late.start()

    def working(self, text, x):
        """A job says what it does. The bar repeats the one in the main window."""
        self.late.stop(); self.status.setText(text); self.prog.setVisible(x > 0)

    def busy(self, on):
        self.stop_b.setVisible(on); self.prog.setVisible(on and not self.app.prog.isHidden()); self.prog.setValue(self.app.prog.value())
        if on:
            self.late.stop(); self.status.setText(self.app.status.text())
        elif not self.late.isActive():
            self.status.setText(t("Изменения сохраняются сразу.", "Changes are saved at once."))

    def keyPressEvent(self, e):
        """Enter finishes a number in a field, it does not close the window."""
        e.accept() if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) else super().keyPressEvent(e)

    def hideEvent(self, e):
        super().hideEvent(e)
        if not e.spontaneous():                  # closed, not minimised
            QtCore.QTimer.singleShot(0, self.app.settings_closed)
