"""Errors in plain words. Every error of the program goes through show(): what happened, why, what to do; the technical text is kept under Details."""
from __future__ import annotations

import errno
import gzip
import json
import os
import platform
import re
import sys
import traceback
import zlib

from PySide6 import QtCore, QtWidgets as W
from PySide6.QtCore import Qt

from subopt.i18n import tr
from . import base as B
from .base import t, label, button, row
from .icons import pix

MAC, WIN = sys.platform == "darwin", sys.platform == "win32"
SETTINGS, REW, FILES, MIC, RUN, PREP, LEVELS, PROJECT = "settings", "rew", "files", "mic", "run", "prep", "levels", "project"        # where a button of the window may lead


class Words:
    """title: what happened. why: the reason. do: steps, the most likely cure first. go: where the button leads. bug: the program itself is to blame."""

    def __init__(self, title, why="", *do, go=None, bug=False):
        self.title, self.why, self.do, self.go, self.bug = title, why, [x for x in do if x], go, bug


class Case:
    """An error and what is known about it. what: what the program was doing ("project", "save", "cal", "target", "template", "measure", "run", "apo"); file: with which file; again: the program asks whether to repeat."""

    def __init__(self, e, what="", file="", again=False):
        self.again = again
        self.e, self.what, self.file = e, what, file; self.text = str(e) or type(e).__name__; self.facts = getattr(e, "facts", {}); self.name = os.path.basename(file)


# ------------------------------------------------------------------ words used more than once
def _mic_right():
    if MAC:
        return t("Проверьте, что Mac разрешил доступ: «Системные настройки» → «Конфиденциальность и безопасность» → «Микрофон». Включите Lime Align или программу, из которой вы его запускаете, и откройте Lime Align заново.",
                 "Check that the Mac allows access: System Settings → Privacy & Security → Microphone. Turn on Lime Align, or the program you start it from, and open Lime Align again.")
    if WIN:
        return t("Проверьте, что Windows разрешает доступ: «Параметры» → «Конфиденциальность и защита» → «Микрофон», пункт про классические приложения.", "Check that Windows allows access: Settings → Privacy & security → Microphone, the line about desktop apps.")
    return ""


def _free():
    return t("Закройте программы, которые могут держать устройство: REW, Dirac Live, miniDSP, браузер со звонком.", "Close the programs that may hold the device: REW, Dirac Live, the miniDSP app, a browser with a call.")


def _replug():
    return t("Отключите устройство, подключите снова и нажмите в «Настройках» «Обновить устройства».", "Unplug the device, plug it in again and press Refresh devices in Settings.")


def _sim():
    return t("Если нужно просто посмотреть программу, включите в «Настройках» «Симулятор»: звук и железо не понадобятся.", "If you only want to look around, turn on the Simulator in Settings: no sound or hardware is needed.")


def _usb():
    return t("Проверьте, что miniDSP включён и подключён по USB прямо к компьютеру, без разветвителя.", "Check that the miniDSP is on and connected by USB straight to the computer, without a hub.")


def _one_app():
    return t("Закройте программу miniDSP: с устройством может работать только одна программа.", "Close the miniDSP app: only one program can use the device.")


def _rew():
    return t("В REW: File → Export → Export measurement as text. Фаза включена, сглаживание выключено.", "In REW: File → Export → Export measurement as text. Phase on, smoothing off.")


def _quote(x):
    x = x if len(x) <= 46 else x[:26] + "…" + x[-18:]; return f"«{x}»" if B.LANG == "ru" else f"“{x}”"


def _dev(c):
    n = c.facts.get("name"); return " " + _quote(n) if n else ""


def _end(x):
    """One sentence with a capital letter and a full stop."""
    x = x.strip(); return x[:1].upper() + x[1:] + ("" if x[-1:] in ".!?…" else ".") if x else ""


# ------------------------------------------------------------------ files
def sniff(path):
    """What a file really is, if it is clearly not a table of numbers."""
    try:
        with open(path, "rb") as fh:
            b = fh.read(512)
    except OSError:
        return ""
    low = b.lstrip(b"\xef\xbb\xbf \r\n\t").lower()
    if not b:
        return t("пустой файл", "an empty file")
    for head, name in ((b"%PDF", t("документ PDF", "a PDF document")), (b"{\\rtf", t("документ RTF, такие сохраняет TextEdit", "an RTF document, the kind TextEdit saves")), (b"PK", t("архив ZIP или документ Word либо Excel", "a ZIP archive or a Word or Excel document")), (b"\x89PNG", t("картинка", "a picture")), (b"\xff\xd8\xff", t("картинка", "a picture")),
                       (b"RIFF", t("звуковой файл WAV", "a WAV sound file")), (b"\x1f\x8b", t("сжатый файл, например проект Lime Align", "a compressed file, for example a Lime Align project")), (b"\xac\xed", t("файл замеров REW (.mdat)", "a REW measurement file (.mdat)"))):
        if b.startswith(head):
            return name
    return t("страница сайта, а не сам файл", "a web page, not the file itself") if low.startswith((b"<!doctype", b"<html", b"<?xml", b"<head")) else ""


def _is(c):
    """"The file … is a PDF document." or nothing."""
    k = sniff(c.file) if c.file else ""; return t(f"{_quote(c.name)}: это {k}. ", f"{_quote(c.name)} is {k}. ") if k else ""


def _in(c):
    return " " + _quote(c.name) if c.name else ""


def _cal(c):
    page = _is(c); return Words(t("Это не файл калибровки микрофона", "This is not a microphone calibration file"),
                 (page or t(f"В файле{_in(c)} программа не нашла таблицу поправок. ", f"The program found no table of corrections in the file{_in(c)}. ")) + t("Нужен текстовый файл, где в каждой строке частота и поправка в дБ, например «20.0  -0.5».", "It needs a text file with a frequency and a correction in dB on every line, for example “20.0  -0.5”."),
                 t("Скачайте файл для своего микрофона на сайте производителя по серийному номеру. Для UMIK-1 и UMIK-2 это сайт miniDSP, имя файла вида 7012345.txt или 7012345_90deg.txt.", "Download the file for your microphone from the maker's site by its serial number. For a UMIK-1 or UMIK-2 that is the miniDSP site, and the name looks like 7012345.txt or 7012345_90deg.txt."),
                 t("Сохраняйте сам файл, а не страницу сайта, и не пересохраняйте его в Word или TextEdit.", "Save the file itself, not the web page, and do not save it again in Word or TextEdit."),
                 t("Файла нет? Мерить можно и без него: на басу поправка обычно мала, а сравнению сабов между собой она не мешает.", "No file? You can measure without it: in the bass the correction is usually small, and comparing the subs with each other does not need it."))


def _no_data(c):
    return Words(t("В файле нет замера", "There is no measurement in the file"), (_is(c) or "") + t("Нужен текст с колонками: частота, уровень в дБ, фаза.", "It needs text with columns: frequency, level in dB, phase."), _rew(), t("Файл .mdat программа не читает: откройте его в REW и экспортируйте каждый замер.", "The program does not read .mdat files: open it in REW and export every measurement."), go=REW)


def _wav(c):
    return Words(t("Этот WAV не подходит", "This WAV file does not fit"), _end(tr(c.text)) + " " + t("Нужен импульс из REW: PCM 16, 24, 32 бита или 32 бита с плавающей точкой.", "It needs an impulse response from REW: 16, 24 or 32-bit PCM, or 32-bit float."), t("В REW: File → Export → Export impulse response as WAV.", "In REW: File → Export → Export impulse response as WAV."), t("Надёжнее экспортировать замер текстом: Export measurement as text.", "Text is more reliable: Export measurement as text."), go=REW)


def _not_project(c):
    return Words(t("Это не проект Lime Align", "This is not a Lime Align project"), _is(c) + t("Проект хранится в файле .limealign. Открываются и старые .sublime и .subopt.", "A project is a .limealign file. The older .sublime and .subopt files open too."), t("Замеры REW добавляются иначе: «Замеры» → «Файлы и кривые» → «Добавить файлы».", "REW measurements are added elsewhere: Measurements → Files and curves → Add files."))


def _damaged(c):
    return Words(t("Файл проекта повреждён", "The project file is damaged"), t(f"Файл{_in(c)} читается не до конца. Так бывает, если файл скопировался не полностью или ещё не догрузился из облака.", f"The file{_in(c)} cannot be read to the end. This happens when a file was not copied completely or is still being downloaded from the cloud."),
                 t("Если файл лежит в облаке (OneDrive, iCloud, Google Диск), дождитесь загрузки и откройте ещё раз.", "If the file is in the cloud (OneDrive, iCloud, Google Drive), wait for the download and open it again."), t("Скопируйте файл заново из того места, откуда он взят, или откройте другую копию.", "Copy the file again from where it came, or open another copy."), t("Если проект сделан в более новой версии Lime Align, обновите программу.", "If the project was made in a newer version of Lime Align, update the program."))


def _template(c):
    return Words(t("Это не шаблон Lime Align", "This is not a Lime Align template"), _is(c) + t("Шаблон хранится в файле .limealign-template, его сохраняет страница «Экспорт».", "A template is a .limealign-template file saved on the Export page."), t("Целый проект открывается через меню проекта слева вверху, «Открыть».", "A whole project opens from the project menu at the top left, Open."))


def _target(c):
    return Words(t("В этом файле нет целевой кривой", "There is no target curve in this file"), _is(c) + t("Нужны строки «частота, дБ», начиная с баса (ниже 120 Гц).", "It needs lines of “frequency, dB” that start in the bass (below 120 Hz)."), t("Подходят .targetcurve и .txt из Dirac Live, текст из REW, .frd и .csv.", "Dirac Live .targetcurve and .txt files, REW text, .frd and .csv all work."), t("Кривую можно и нарисовать: «Расчёт» → цель «Своя, по точкам».", "You can also draw a curve: Run → target, Own, by points."))


def _os(c):
    """The system did not let the program read or write a file."""
    e = c.e; n = e.errno; save = c.what == "save"; who = c.file or getattr(e, "filename", "") or ""; q = _quote(os.path.basename(str(who))) if who else t("файл", "the file"); other = t("Сохраните в другую папку, например в «Документы».", "Save to another folder, for example Documents.")
    if n == errno.ENOSPC or getattr(e, "winerror", 0) in (39, 112):
        return Words(t("На диске нет места", "The disk is full"), t("Файл не записался. То, что было в нём раньше, осталось как было.", "The file was not written. What was in it before is still there.") if c.what == "save" else "", t("Освободите место и повторите.", "Free some space and try again."), other if save else "")
    if isinstance(e, FileNotFoundError):
        if save:
            return Words(t("Папки больше нет", "The folder is gone"), t("Папку переименовали, удалили или отключили диск, на котором она лежит.", "The folder was renamed or deleted, or its drive was disconnected."), other)
        return Words(t(f"Не нашёлся файл {q}", f"{q} was not found"), t("Его переместили, переименовали или отключили диск, на котором он лежит.", "It was moved or renamed, or its drive was disconnected."), t("Найдите файл и выберите его заново.", "Find the file and choose it again."))
    if isinstance(e, PermissionError) or n in (errno.EROFS, errno.EACCES, errno.EPERM):
        if save:
            return Words(t("Система не разрешила записать сюда", "The system did not allow writing here"), t("У вас нет права записи в эту папку, или файл открыт в другой программе.", "You may not write to this folder, or the file is open in another program."), t("Закройте файл в других программах и повторите.", "Close the file in other programs and try again."), other, t("Если папку защищает Windows («Контролируемый доступ к папкам»), разрешите в ней Lime Align.", "If Windows protects the folder (Controlled folder access), allow Lime Align there.") if WIN else "")
        return Words(t(f"Система не разрешила прочитать {q}", f"The system did not allow reading {q}"), t("У вас нет прав на этот файл, или его держит другая программа.", "You have no rights to this file, or another program holds it."), t("Закройте файл в других программах.", "Close the file in other programs."), t("Скопируйте его в «Документы» и откройте оттуда.", "Copy it to Documents and open it from there."))
    if save:
        return Words(t("Файл не записался", "The file was not written"), t("Система вернула ошибку при записи. Так бывает с отключённым сетевым диском или флешкой.", "The system returned an error while writing. A disconnected network drive or USB stick does this."), other)
    return Words(t(f"Не удалось прочитать {q}", f"Cannot read {q}"), t("Система вернула ошибку при чтении.", "The system returned an error while reading."), t("Скопируйте файл на диск компьютера и откройте оттуда.", "Copy the file to the computer's own drive and open it from there."))


# ------------------------------------------------------------------ sound
def _sound(c):
    """PortAudio says it with a code. What was asked of the device and what it has is in facts."""
    f = c.facts; out = f.get("out", "OutputStream" in c.text); m = re.search(r"PaErrorCode (-\d+)", c.text); code = int(m.group(1)) if m else -9996 if re.search(r"Error querying device|No (input|output)? ?device|Invalid device|device -1", c.text, re.I) else 0; d = _dev(c); has, want, rate, fs = f.get("has"), f.get("channels"), f.get("rate"), f.get("fs")
    if code == -9998 and out:
        n = t(f"У выхода{d} каналов: {has}, а в «Настройках» задано {want}. ", f"The output{d} has {has} channels, and Settings asks for {want}. ") if has is not None and want else t(f"У выхода{d} нет столько каналов, сколько задано в «Настройках». ", f"The output{d} does not have as many channels as Settings asks for. ")
        return Words(t("У звукового выхода меньше каналов, чем нужно", "The audio output has fewer channels than needed"), n + t("Обычные колонки и наушники имеют 2 канала, а ресивер по HDMI — 8.", "Ordinary speakers and headphones have 2 channels, a receiver over HDMI has 8."),
                     t("Сабы подключены к ресиверу по HDMI? Выберите ресивер в «Настройках», поле «Выход».", "Are the subs connected to a receiver over HDMI? Choose the receiver in Settings, Output.") + (" " + t("Если каналов у него всё равно 2, откройте программу «Настройка Audio-MIDI», выберите ресивер, нажмите «Настроить динамики» и в поле «Конфигурация» выберите объёмный звук 7.1.", "If it still has 2 channels, open Audio MIDI Setup, choose the receiver, press Configure Speakers and choose 7.1 in Configuration.") if MAC else " " + t("Если каналов у него всё равно 2, настройте его в Windows как 7.1: «Панель управления» → «Звук» → «Настроить».", "If it still has 2 channels, set it up as 7.1 in Windows: Control Panel → Sound → Configure.") if WIN else ""),
                     t("Выход обычный, на 2 канала? Поставьте по порядку: «Канал саба» 1 или 2, «Канал опоры» тот, где играет колонка, или 0, и только потом «Каналов выхода» 2.", "Is it an ordinary output with 2 channels? Set in this order: Sub channel 1 or 2, Reference channel the one with a speaker, or 0, and only then Output channels 2."), _sim(), go=SETTINGS)
    if code == -9998:
        n = t(f"У микрофона{d} каналов: {has}, а в «Настройках» выбран канал {want}.", f"The microphone{d} has {has} channels, and Settings asks for channel {want}.") if has is not None and want else t("В «Настройках» выбран канал, которого у микрофона нет.", "Settings asks for a channel the microphone does not have.")
        return Words(t("У микрофона нет такого канала", "The microphone has no such channel"), n, t("Поставьте в «Настройках» «Канал микрофона» 1: у измерительных микрофонов он один.", "Set Microphone channel to 1 in Settings: measuring microphones have just one."), t("Проверьте, что в поле «Микрофон» выбран измерительный микрофон, а не другой вход.", "Check that Microphone is set to the measuring microphone and not to another input."), go=SETTINGS)
    if code == -9997:
        x = t(f"Программа просит {fs} Гц, а устройство{d} настроено на {rate} Гц.", f"The program asks for {fs} Hz, and the device{d} is set to {rate} Hz.") if fs and rate and fs != rate else t(f"Устройство{d} не работает на частоте {fs} Гц.", f"The device{d} does not work at {fs} Hz.") if fs else ""
        return Words(t("Устройство не работает на этой частоте", "The device does not work at this sample rate"), x, t(f"Поставьте в «Настройках», раздел «Свип», «Дискретизация» {rate if rate and rate != fs else 48000} Гц.", f"Set Sample rate to {rate if rate and rate != fs else 48000} Hz in Settings, under Sweep."),
                     t("Или поменяйте частоту самого устройства: программа «Настройка Audio-MIDI», поле «Формат».", "Or change the rate of the device itself: Audio MIDI Setup, Format.") if MAC else t("Или поменяйте частоту самого устройства: «Панель управления» → «Звук» → свойства устройства → «Дополнительно».", "Or change the rate of the device itself: Control Panel → Sound → device properties → Advanced.") if WIN else "", go=SETTINGS)
    if code == -9996 or has == 0:
        return Words(t("Звуковой выход не найден", "No audio output was found") if out else t("Микрофон не найден", "No microphone was found"), t("Выбранное устройство отключено, или в системе такого нет вообще.", "The chosen device is disconnected, or the system has none at all."), _replug(), t("Выберите его в поле «Выход».", "Choose it in Output.") if out else t("Выберите его в поле «Микрофон».", "Choose it in Microphone."), "" if out else _mic_right(), _sim(), go=SETTINGS)
    if code == -9985:
        return Words(t("Звуковое устройство занято или отключено", "The audio device is busy or disconnected"), t(f"Система не отдала программе {'выход' if out else 'микрофон'}{d}.", f"The system did not give the program the {'output' if out else 'microphone'}{d}."), _free(), _replug(), "" if out else _mic_right(), go=SETTINGS)
    return Words(t("Звуковое устройство не запустилось", "The audio device did not start"), (t(f"Не открылся выход{d}.", f"The output{d} did not open.") if out else t(f"Не открылся микрофон{d}.", f"The microphone{d} did not open.")) if f or "Stream" in c.text else t("Система не смогла ответить на запрос о звуке.", "The system could not answer a request about sound."), _free(), _replug(), "" if out else _mic_right(),
                 t("Выберите в «Настройках» то же устройство с другой припиской, например WASAPI вместо MME.", "In Settings choose the same device with another ending, for example WASAPI instead of MME.") if WIN else t("Проверьте, что число каналов и частота в «Настройках» подходят этому устройству.", "Check that the number of channels and the sample rate in Settings suit this device."), go=SETTINGS)


def _lost_dev(c):
    return Words(t(f"Устройство {_quote(c.m.group(1))} не найдено", f"{_quote(c.m.group(1))} was not found"), t("Оно выбрано в «Настройках», но сейчас система его не видит: отключено, выключено или называется иначе (например, после другого порта USB).", "It is chosen in Settings, but the system does not see it now: it is unplugged, off or has another name (for example after another USB port)."), _replug(), t("Выберите устройство в списке заново.", "Choose the device in the list again."), go=SETTINGS)


def _too_loud(c):
    return Words(t("Слишком громко: вход микрофона перегружен", "Too loud: the microphone input is overloaded"), t("Верхушки сигнала срезало, такой замер неточен и не сохранён.", "The peaks were cut off. Such a measurement is wrong and was not kept."), t("Убавьте громкость ресивера или уровень свипа в «Настройках» на 6–10 дБ и повторите.", "Turn the receiver or the sweep level in Settings down by 6–10 dB and repeat."), t("Если у микрофона есть регулятор усиления, убавьте и его.", "If the microphone has a gain control, turn it down too."), go=SETTINGS)


def _no_ref(c):
    return Words(t("Программа не услышала опорный сигнал", "The program did not hear the reference signal"), t("Перед каждым свипом колонка играет короткий писк: по нему программа отсчитывает задержки сабов. Микрофон его не поймал, и замер не сохранён.", "Before every sweep a speaker plays a short chirp: the program counts the delays of the subs from it. The microphone did not catch it, and the measurement was not kept."),
                 t("Послушайте: писк должен звучать из колонки перед низким свипом. Если его нет, проверьте «Канал опоры» в «Настройках»: обычно это центр, 3. При стерео это 1 или 2.", "Listen: the chirp must come from a speaker before the low sweep. If it does not, check Reference channel in Settings: usually it is the center, 3. In stereo it is 1 or 2."),
                 t("Если писк слышно, проверьте микрофон: откройте SPL-метр и хлопните в ладоши, уровень должен подскочить.", "If you hear it, check the microphone: open the SPL meter and clap your hands, the level must jump."), _mic_right() if MAC else "", t("Канал опоры 0 отключает писк, но тогда задержки между сабами не сравнить.", "Reference channel 0 turns the chirp off, but then the delays between the subs cannot be compared."), go=SETTINGS)


def _asleep(c):
    return Words(t("Саб проснулся слишком поздно", "The sub woke up too late"), t("Перед свипом играет тихий тон, который будит сабы и ресивер. Его не было слышно дважды, значит, и начало свипа могло пропасть. Замер не сохранён.", "A quiet tone before the sweep wakes the subs and the receiver. It was not heard twice, so the start of the sweep may be missing too. The measurement was not kept."), t("Переключите сабы из Auto в On.", "Switch the subs from Auto to On."), t("Увеличьте «Тон перед замером» в «Настройках», например до 5 секунд.", "Make Tone before measuring in Settings longer, for example 5 seconds."), go=SETTINGS)


def _glitch(c):
    return Words(t("Компьютер не успел за звуком", "The computer could not keep up with the sound"), t("Часть сигнала потерялась, в записи остались щелчки или пропуски. Замер не сохранён.", "A part of the signal was lost, and the recording has clicks or gaps. The measurement was not kept."), t("Повторите замер.", "Repeat the measurement."), t("Если это повторяется, закройте другие программы со звуком и тяжёлые программы, подключите ноутбук к сети.", "If it happens again, close other audio programs and heavy programs, and plug the laptop in."), t("Подключите микрофон к другому порту USB, без разветвителя. Bluetooth для замеров не подходит.", "Plug the microphone into another USB port, without a hub. Bluetooth does not suit measuring."))


def _exclusive(c):
    return Words(t("Монопольный режим не включился", "Exclusive mode did not start"), t("Устройство занято другой программой или не умеет эту частоту и число каналов.", "The device is used by another program or does not support this rate and number of channels."), _free(), t("Снимите в «Настройках» галочку «Монопольный режим WASAPI»: для замеров он не обязателен.", "Clear WASAPI exclusive mode in Settings: measuring does not require it."), go=SETTINGS)


def _few_outputs(c):
    n = [x for x in c.m.groups() if x]; has, ch = (n + ["?", "?"])[:2] if "канал " not in c.text[:7] else (n + ["?", "?"])[1::-1]
    return Words(t("Бас идёт в канал, которого нет у выхода", "The bass goes to a channel the output does not have"), t(f"В «Настройках» каналов выхода {has}, а нужен канал {ch}.", f"Settings has {has} output channels, and channel {ch} is needed."), t("Поставьте «Каналов выхода» не меньше этого номера. HDMI на ресивер это 8.", "Set Output channels to at least this number. HDMI to a receiver is 8."), t("Если у выхода 2 канала, поставьте «Канал саба» 1 или 2.", "If the output has 2 channels, set Sub channel to 1 or 2."), go=SETTINGS)


# ------------------------------------------------------------------ miniDSP and Equalizer APO
def _no_exe(c):
    return Words(t("Не найдена программа minidsp-rs", "The minidsp-rs program was not found"), t("Через неё Lime Align управляет miniDSP. Это отдельная бесплатная программа, путь к ней указывают один раз.", "Lime Align controls the miniDSP through it. It is a separate free program, and its path is set once."), t("Скачайте её: github.com/mrene/minidsp-rs, раздел Releases. Распакуйте и нажмите в «Настройках» «Указать minidsp-rs».", "Download it: github.com/mrene/minidsp-rs, Releases. Unpack it and press Locate minidsp-rs in Settings."), t("Если у вас miniDSP 2x4 HD, можно обойтись без неё: «Настройки» → «Связь» → «Встроенная, 2x4 HD».", "With a miniDSP 2x4 HD you can do without it: Settings → Link → Built-in, 2x4 HD."), t("Или выберите «Вручную, файлами»: фильтры загрузите сами в программе miniDSP.", "Or choose Manually, with files: you load the filters yourself in the miniDSP app."), go=SETTINGS)


def _wrong_exe(c):
    return Words(t("Это не minidsp-rs", "This is not minidsp-rs"), t("Файл программы называется minidsp или minidsp.exe. Программа самого miniDSP (Device Console) не подходит.", "The program file is called minidsp or minidsp.exe. The miniDSP company's own app (Device Console) does not fit."), t("Нажмите в «Настройках» «Указать minidsp-rs» и выберите нужный файл.", "Press Locate minidsp-rs in Settings and choose the right file."), go=SETTINGS)


def _exe_start(c):
    return Words(t("minidsp-rs не запустилась", "minidsp-rs did not start"), t("Система не дала запустить эту программу.", "The system did not let this program start."), t("Проверьте, что скачана версия для вашей системы.", "Check that you downloaded the version for your system."), t("Mac блокирует программы из интернета: «Системные настройки» → «Конфиденциальность и безопасность» → «Все равно открыть».", "A Mac blocks programs from the internet: System Settings → Privacy & Security → Open Anyway.") if MAC else t("Проверьте, что её не удалил или не заблокировал антивирус.", "Check that the antivirus did not remove or block it.") if WIN else t("Проверьте, что файлу разрешён запуск: chmod +x minidsp.", "Check that the file may be started: chmod +x minidsp."), go=SETTINGS)


def _no_answer(c):
    return Words(t("miniDSP не отвечает", "The miniDSP does not answer"), t("Команда не дошла до устройства, хотя программа пробовала несколько раз.", "The command did not reach the device, although the program tried several times."), _usb(), _one_app(), t("Выключите miniDSP из розетки на 10 секунд и включите снова.", "Unplug the miniDSP from power for 10 seconds and turn it on again."), "" if c.again else t("Проверьте связь в «Настройках» кнопкой «Найти устройство».", "Check the link in Settings with Find the device."), t("Потом нажмите «Повторить»: работа продолжится с того же места.", "Then press Try again: the work goes on from the same step.") if c.again else "", go=SETTINGS)


def _no_mini(c):
    return Words(t("miniDSP не найден", "No miniDSP was found"), t("Компьютер не видит по USB miniDSP 2x4 HD.", "The computer sees no miniDSP 2x4 HD on USB."), _usb(), _one_app(), t("Другая модель miniDSP? Выберите в «Настройках» связь через minidsp-rs: встроенная знает только 2x4 HD.", "Another miniDSP model? Choose the minidsp-rs link in Settings: the built-in one knows only the 2x4 HD."), go=SETTINGS)


def _udev(c):
    return Words(t("Нет прав на USB-устройство miniDSP", "No rights to the miniDSP USB device"), t("Linux не пускает обычного пользователя к устройству без отдельного правила.", "Linux does not let an ordinary user reach the device without a rule."), t("Скопируйте файл 70-limealign-minidsp.rules из папки программы в /etc/udev/rules.d.", "Copy 70-limealign-minidsp.rules from the program folder to /etc/udev/rules.d."), t("Отключите miniDSP от USB и подключите снова.", "Unplug the miniDSP from USB and plug it in again."))


def _which(c):
    return Words(t("miniDSP с таким номером нет", "There is no miniDSP with this number"), _end(tr(c.text)), t("Оставьте в «Настройках» поле «Устройство №» пустым: тогда берётся первое найденное.", "Leave Device no. empty in Settings: the first one found is used then."), go=SETTINGS)


def _other_model(c):
    return Words(t("Это не miniDSP 2x4 HD", "This is not a miniDSP 2x4 HD"), t("Встроенная связь работает только с этой моделью.", "The built-in link works only with this model."), t("Выберите в «Настройках» → «Связь» minidsp-rs: она знает и другие модели.", "Choose minidsp-rs in Settings → Link: it knows other models too."), go=SETTINGS)


def _rate96(c):
    return Words(t("Частота DSP не подходит для 2x4 HD", "The DSP rate does not suit a 2x4 HD"), t("Встроенная связь работает только с miniDSP 2x4 HD, а у него всегда 96000 Гц.", "The built-in link works only with the miniDSP 2x4 HD, which always runs at 96000 Hz."), t("Поставьте в «Настройках» «Частота DSP» 96000.", "Set DSP rate to 96000 in Settings."), go=SETTINGS)


def _too_many(c):
    return Words(t("Фильтров больше, чем помещается в miniDSP", "More filters than the miniDSP can hold"), _end(tr(c.text)), t("Уменьшите на «Расчёте» в пределах сабов число PEQ или all-pass и пересчитайте.", "Lower the number of PEQ or all-pass filters in the sub limits on the Run step and run again."), t("Если включён Linkwitz transform, он тоже занимает место.", "If a Linkwitz transform is on, it takes a place too."), go=RUN)


def _mini_limit(c):
    return Words(t("miniDSP не может принять такие настройки", "The miniDSP cannot take these settings"), _end(tr(c.text)) + " " + t("Программа ничего не записала.", "The program wrote nothing."), t("Проверьте пределы сабов на «Расчёте» и «Пресет», «Выход» сабов в «Настройках» и на «Подготовке», потом пересчитайте.", "Check the sub limits on the Run step, and the preset and the sub outputs in Settings and on the Preparation step, then run again."), go=RUN)


def _hid(c):
    return Words(t("Не хватает модуля для связи с miniDSP", "The module for the miniDSP link is missing"), t("Встроенной связи нужен модуль hidapi, а в этом Python его нет.", "The built-in link needs the hidapi module, and this Python does not have it."), t("Выполните в папке программы:", "Run in the program folder:") + " python -m pip install -r requirements.txt", t("Готовым сборкам с GitHub это не нужно: в них всё внутри.", "The ready builds from GitHub do not need this: everything is inside."))


def _portaudio(c):
    return Words(t("Не хватает модуля для звука", "The sound module is missing"), t("Программе нужен sounddevice вместе с PortAudio, а в этом Python его нет.", "The program needs sounddevice with PortAudio, and this Python does not have it."), t("Выполните в папке программы:", "Run in the program folder:") + " python -m pip install -r requirements.txt", "" if MAC or WIN else t("В Linux нужен ещё системный пакет libportaudio2.", "Linux also needs the libportaudio2 system package."), t("Готовым сборкам с GitHub это не нужно: в них всё внутри.", "The ready builds from GitHub do not need this: everything is inside."))


def _apo_dir(c):
    return Words(t("Это не папка Equalizer APO", "This is not the Equalizer APO folder"), t("В ней нет файла config.txt, через который Equalizer APO получает настройки.", "It has no config.txt, the file Equalizer APO takes its settings from."), t("Нажмите в «Настройках» «Выбрать папку config». Обычно это C:\\Program Files\\EqualizerAPO\\config.", "Press Choose the config folder in Settings. Usually it is C:\\Program Files\\EqualizerAPO\\config."), t("Если Equalizer APO не установлен, поставьте его и отметьте в Configurator устройство, через которое идёт звук.", "If Equalizer APO is not installed, install it and tick the device that carries the sound in its Configurator."), go=SETTINGS)


def _apo_write(c):
    return Words(t("Настройки Equalizer APO не записались", "The Equalizer APO settings were not written"), t("Windows не дала изменить файл в его папке config.", "Windows did not let the program change a file in its config folder."), t("Закройте редактор Equalizer APO и другие программы, где открыт config.txt.", "Close the Equalizer APO editor and other programs that have config.txt open."), t("Проверьте права: свойства папки config → «Безопасность» → у вашего пользователя должна быть «Запись».", "Check the rights: properties of the config folder → Security → your user needs Write."), t("Если папку защищает антивирус или «Контролируемый доступ к папкам», разрешите там Lime Align.", "If the antivirus or Controlled folder access protects the folder, allow Lime Align there."), go=SETTINGS)


def _seq(c):
    return Words(t("Этот замер работает только с автоматическим управлением", "This measurement works only with automatic control"), t("Программа сама включает сабы по очереди, для этого ей нужна связь с эквалайзером.", "The program switches the subs on one by one itself, and for that it needs a link to the equalizer."), t("Включите связь в «Настройках»: miniDSP «Сама по USB» или Equalizer APO.", "Turn the link on in Settings: miniDSP By itself over USB, or Equalizer APO."), t("Или меряйте сабы по одному на шаге «Замеры».", "Or measure the subs one at a time on the Measurements step."), go=SETTINGS)


# ------------------------------------------------------------------ the run
def _no_mlp(c):
    return Words(t("На главном месте замерены не все сабы", "Not all subs are measured at the main seat"), t("Расчёт начинается с главного места (MLP): там нужен отдельный замер каждого саба.", "The run starts from the main seat (MLP): every sub must be measured there on its own."), t("Снимите недостающие замеры на шаге «Замеры».", "Take the missing measurements on the Measurements step."), t("Если замеры есть, проверьте разметку: «Замеры» → «Файлы и кривые», колонки «Точка» и «Источник».", "If you have them, check the labels: Measurements → Files and curves, the Position and Source columns."), go=MIC)


def _range_cover(c):
    return Words(t("Замер короче, чем диапазон расчёта", "A measurement is narrower than the range of the run"), _end(tr(c.text)), t("Сузьте диапазон расчёта на шаге «Расчёт», чтобы он поместился в замер.", "Narrow the range on the Run step so that it fits into the measurement."), t("Или снимите замер шире: «Настройки» → «Свип», поля «От» и «До».", "Or measure a wider range: Settings → Sweep, From and To."), go=RUN)


def _narrow(c):
    return Words(t("Диапазон расчёта слишком узкий", "The range of the run is too narrow"), t("Верхняя граница должна быть хотя бы в полтора раза выше нижней, например 20–80 Гц.", "The upper edge must be at least one and a half times the lower one, for example 20–80 Hz."), t("Раздвиньте границы на графике или в настройках шага «Расчёт».", "Move the edges apart on the chart or in the settings of the Run step."), go=RUN)


def _limits(c):
    return Words(t("Пределы сабов противоречат друг другу", "The limits of the subs contradict each other"), t("У одного из сабов «от» больше, чем «до»: для частот или добротности фильтров.", "One of the subs has “from” above “to” for the frequencies or Q of its filters."), t("Проверьте пределы сабов на шаге «Расчёт».", "Check the sub limits on the Run step."), t("Если диапазон расчёта сдвинут, верните его или поправьте пределы вслед за ним.", "If you moved the range of the run, move it back or change the limits to match."), go=RUN)


def _own_eq(c):
    return Words(t("Описание вашего эквалайзера не подходит", "The description of your equalizer does not fit"), _end(tr(c.text).replace("Generic EQ: ", "").replace("Generic EQ, ", "")), t("Поправьте поля в «Настройках», раздел «Свой эквалайзер». Можно начать с готовой заготовки.", "Correct the fields in Settings, Own equalizer. You can start from a template."), go=SETTINGS)


def _inner(c):
    return Words(t("Ошибка в самой программе", "An error in the program itself"), t("Это не ваша вина. Проект открыт и остаётся как был, можно продолжать работу.", "You did nothing wrong. The project is open and stays as it was, you can go on."), t("Сохраните проект (Ctrl+S)." if not MAC else "Сохраните проект (Cmd+S).", "Save the project (Ctrl+S)." if not MAC else "Save the project (Cmd+S)."), t("Если ошибка повторяется, откройте «Подробности», скопируйте их и пришлите автору на страницу проекта.", "If it happens again, open Details, copy them and send them to the author on the project page."), go=PROJECT, bug=True)


STOPPED = re.compile(r"^(остановлен|замер остановлен|stopped|FeedbackStopped)", re.I)
# the first line that fits wins. The engine speaks Russian, and where a text has two languages both are here
RULES = [(re.compile(a, re.I), fn) for a, fn in (
    (r"^(?:доступ к оборудованию выключен|hardware access is off)", lambda c: Words(t("Доступ к микрофону и miniDSP выключен", "Access to the microphone and miniDSP is off"), t("Пока он выключен, программа работает только с файлами.", "While it is off, the program works with files only."), t("Включите галочку доступа вверху «Настроек».", "Tick the access box at the top of Settings."), go=SETTINGS)),
    (r"^(?:устройство|микрофон|device|microphone) [«“](.+)[»”] (?:не найден|not found)", _lost_dev),
    (r"^у выхода (\d+) кан\., а бас идёт в канал (\d+)|^the output has (\d+) channels but the bass uses channel (\d+)", _few_outputs),
    (r"^канал (\d+) больше числа выходных каналов \((\d+)\)", _few_outputs),
    (r"не установлен модуль sounddevice", _portaudio), (r"не установлен модуль hidapi", _hid),
    (r"^монопольный режим не включился", _exclusive), (r"^ошибка звуковой карты|PaErrorCode", _sound),
    (r"переполнение входного буфера|недогрузка выходного буфера", _glitch),
    (r"^перегруз входа", _too_loud), (r"опорный сигнал не найден", _no_ref), (r"^(?:начальный тон опять|the wake-up tone was not heard again)", _asleep),
    (r"уровень стимула выше допустимого", lambda c: Words(t("Уровень свипа выше допустимого", "The sweep level is above the limit"), t("Программа не играет громче −3 dBFS, чтобы не повредить динамики.", "The program does not play louder than −3 dBFS, to keep the drivers safe."), t("Уменьшите «Уровень» свипа в «Настройках».", "Lower the sweep Level in Settings."), go=SETTINGS)),
    (r"^последовательный замер работает", _seq),
    (r"^не задана папка для файлов фильтров", lambda c: Words(t("Не выбрана папка для файлов фильтров", "No folder for the filter files"), t("При ручной загрузке программа кладёт файлы фильтров в папку, а вы загружаете их в miniDSP.", "With manual loading the program puts the filter files into a folder, and you load them into the miniDSP."), t("Выберите папку на шаге «Проверка».", "Choose the folder on the Verification step."))),
    (r"не найден файл minidsp-rs", _no_exe), (r"файл должен называться minidsp", _wrong_exe), (r"не удалось запустить minidsp-rs", _exe_start), (r"нет прав на USB-устройство miniDSP", _udev),
    (r"это не miniDSP 2x4 HD", _other_model), (r"встроенная связь работает только с miniDSP 2x4 HD", _rate96), (r"нет устройства № ", _which), (r"miniDSP 2x4 HD не найден", _no_mini), (r"minidsp-rs не ответил|minidsp-rs вернул ошибку|встроенная связь с miniDSP:", _no_answer),
    (r"биквадов, а (?:на входе|в) miniDSP|biquads, but", _too_many),
    (r"недопустимое число в команде|сабсоник не помещается|пресет должен быть от|выход miniDSP должен быть|задержка вне допустимого|усиление выше \+6|неверн(?:ая|ый) (?:маршрутизация|вход)|усиление на выходе должно|the output gain must be|the delay is out of range|не удалось прочитать файл с биквадами|встроенная связь не знает команду", _mini_limit),
    (r"в этой папке нет config\.txt|there is no config\.txt", _apo_dir), (r"не удалось записать файл Equalizer APO|cannot write the Equalizer APO", _apo_write), (r"неизвестный канал-источник|unknown source channel", lambda c: Words(t("Не выбран канал баса для Equalizer APO", "No bass channel is chosen for Equalizer APO"), "", t("Выберите в «Настройках» канал в поле «Бас берётся с канала», обычно LFE.", "Choose a channel in Settings, Bass comes from channel, usually LFE."), go=SETTINGS)),
    (r"файле калибровки не найдено", _cal), (r"^в файле не найдено строк с данными", _no_data), (r"не файл WAV|формат WAV|файле WAV нет данных", _wav), (r"это не файл проекта Lime Align", _not_project), (r"это не файл шаблона Lime Align", _template), (r"для целевой кривой|нет целевой кривой", _target),
    (r"^нет замеров всех сабов на главном месте|^главное место \(MLP\) не выбрано", _no_mlp),
    (r"^(?:нет точки, где замерены все сабы|no position has all subs)", lambda c: Words(t("Ни в одной точке не замерены все сабы", "No position has all subs measured"), t("Чтобы свести сабы, нужна хотя бы одна точка, где каждый саб замерен отдельно.", "To align the subs, at least one position needs every sub measured on its own."), t("Снимите замеры на шаге «Замеры» или добавьте файлы REW.", "Measure on the Measurements step or add REW files."), t("Если файлы уже добавлены, проверьте разметку: «Замеры» → «Файлы и кривые», колонки «Точка» и «Источник».", "If the files are already added, check the labels: Measurements → Files and curves, the Position and Source columns."), go=FILES)),
    (r"^замер .* не покрывает диапазон|does not cover the range", _range_cover), (r"^(?:диапазон слишком узкий|the range is too narrow|общий PEQ: диапазон слишком узкий)", _narrow), (r"^ограничения: ", _limits), (r"^Generic EQ", _own_eq),
    (r"^замеры не перекрывают область раздела|^the measurements do not cover the crossover", lambda c: Words(t("Замеры не захватывают область раздела", "The measurements do not reach the crossover"), t("Чтобы свести сабы с колонками, нужны данные минимум на октаву выше и ниже частоты раздела.", "To blend the subs with the speakers, data at least an octave above and below the crossover is needed."), t("Снимите сабы шире: «Настройки» → «Свип», «До» не меньше двух частот раздела.", "Measure the subs wider: Settings → Sweep, To at least twice the crossover."), go=SETTINGS)),
    (r"^(?:не удалось записать|cannot write) ", lambda c: _os(Case(OSError(c.text), "save", c.file))),
)]
BROKEN = (ValueError, KeyError, TypeError, AttributeError, IndexError, EOFError, zlib.error, gzip.BadGzipFile)        # what a spoiled file leads to


def explain(e, what="", file="", again=False):
    """An exception or its text → Words."""
    c = Case(e, what, file, again)
    if not isinstance(e, OSError) or not e.errno:
        for rx, fn in RULES:
            c.m = rx.search(c.text)
            if c.m:
                return fn(c)
    if what == "project" and isinstance(e, gzip.BadGzipFile):
        return _not_project(c)
    if isinstance(e, BROKEN) and what in ("project", "template", "cal", "target", "measure"):
        return {"project": _damaged, "template": _template, "cal": _cal, "target": _target, "measure": _no_data}[what](c)
    if isinstance(e, OSError):
        return _os(c)
    return _inner(c)


def stopped(e):
    """Not an error: the person stopped the work or refused a step."""
    return bool(STOPPED.search(str(e) or type(e).__name__))


def brief(e):
    """One line for a strip or a status."""
    return explain(e).title


def details(e, file="", deep=False):
    """For the author: the version, the system and the error as it is. The home folder is not shown: it has the person's name. deep: with the place in the code."""
    x = [f"{B.APP} {B.VERSION} · {platform.platform()} · Python {platform.python_version()}"]
    if file:
        x.append(file)
    x.append(f"{type(e).__name__}: {e}" if isinstance(e, BaseException) else str(e))
    if isinstance(e, BaseException) and getattr(e, "facts", None):
        x.append(json.dumps(e.facts, ensure_ascii=False))
    if isinstance(e, BaseException) and e.__traceback__ is not None and (deep or explain(e).bug):
        x.append("".join(traceback.format_exception(type(e), e, e.__traceback__)).rstrip())
    return "\n".join(x).replace(os.path.expanduser("~"), "~")


# ------------------------------------------------------------------ the window
class Trouble(W.QDialog):
    """What happened, why, what to do. again: a question "Try again?", exec() tells the answer."""

    def __init__(self, parent, words, tech="", go=None, again=False):
        super().__init__(parent); self.words = words; self.setObjectName("page"); self.setWindowTitle(B.APP); v = W.QVBoxLayout(self); v.setContentsMargins(22, 20, 22, 18); v.setSpacing(12); v.setSizeConstraint(W.QLayout.SizeConstraint.SetFixedSize); v.addStrut(540)
        sign = W.QLabel(); sign.setPixmap(pix("warn", B.WARN, 30, 1.2)); sign.setFixedSize(34, 34); head = label(words.title, "big2", True); h = W.QHBoxLayout(); h.setSpacing(12); h.addWidget(sign, 0, Qt.AlignmentFlag.AlignTop); h.addWidget(head, 1, Qt.AlignmentFlag.AlignVCenter); v.addLayout(h); body = W.QVBoxLayout(); body.setContentsMargins(46, 0, 0, 0); body.setSpacing(10); v.addLayout(body)
        if words.why:
            body.addWidget(self.text(words.why))
        if words.do:
            body.addWidget(label(t("Что сделать", "What to do"), "h")); g = W.QGridLayout(); g.setHorizontalSpacing(8); g.setVerticalSpacing(8); g.setColumnStretch(1, 1); body.addLayout(g)
            for i, x in enumerate(words.do):
                g.addWidget(label(f"{i + 1}." if len(words.do) > 1 else "•", "muted"), i, 0, Qt.AlignmentFlag.AlignTop); g.addWidget(self.text(x), i, 1)
        self.tech = B.LogBox(); self.tech.setPlainText(tech); self.tech.setFixedHeight(120); self.tech.hide(); v.addWidget(self.tech)
        self.more = button(t("Подробности", "Details"), self.unfold, "quiet"); self.copy = button(t("Скопировать", "Copy"), lambda: W.QApplication.clipboard().setText(self.tech.toPlainText()), "quiet"); self.copy.hide(); self.more.setVisible(bool(tech)); self.ok = button(t("Остановить", "Stop") if again else t("Понятно", "OK"), self.reject if again else self.accept); r = [self.more, self.copy, None]; self.went = False
        if go:
            self.go = button(go, self.leave); r.append(self.go)
        r.append(self.ok); main = self.go if go else self.ok
        if again:
            main = button(t("Повторить", "Try again"), self.accept); r.append(main)
        for b in (self.more, self.copy):
            b.setAutoDefault(False)
        main.setObjectName("go"); main.setDefault(True); v.addLayout(row(*r)); main.setFocus(); B.front(self)

    @staticmethod
    def text(x):
        q = label(x, None, True); q.setTextFormat(Qt.TextFormat.PlainText); q.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse); return q

    def unfold(self):
        on = self.tech.isHidden(); self.tech.setVisible(on); self.copy.setVisible(on)

    def leave(self):
        self.went = True; self.accept()

    def said(self):
        """The whole text in one piece: for the checks."""
        return " ".join([self.words.title + ".", self.words.why, *self.words.do]).strip()


def _places(app):
    """Where the button of the window may lead: words on it and what it does."""
    from .guide import open_page

    def page(k, kind=None):
        def go():
            if kind:
                app.pages[k].kind.set(kind)
            app.show_page(k, True)
        return go
    return {SETTINGS: (t("Открыть «Настройки»", "Open Settings"), page("hw")), REW: (t("Как экспортировать из REW", "How to export from REW"), page("help", "files")), FILES: (t("Открыть «Замеры»", "Open Measurements"), page("meas")), MIC: (t("Открыть «Замеры»", "Open Measurements"), page("mic")), RUN: (t("Открыть «Расчёт»", "Open Run"), page("opt")),
            PREP: (t("Открыть «Подготовку»", "Open Preparation"), page("prep")), LEVELS: (t("Открыть «Уровни»", "Open Levels"), page("levels")), PROJECT: (t("Страница проекта", "Project page"), lambda: open_page(B.REPO))}


def show(app, e, what="", file="", words=None, again=False, deep=False):
    """Explain an error. app is the main window. again: ask whether to repeat → True or False."""
    if not again and words is None and stopped(e):
        app.say(_end(tr(str(e))) if str(e) else t("Остановлено.", "Stopped.")); return False
    w = words or explain(e, what, file, again); go = _places(app).get(w.go); here = B.over(app)
    if go and not again and (w.go == SETTINGS and app.settings_open() or w.go == {"opt": RUN, "mic": MIC, "meas": FILES}.get(app.cur) and here is app):
        go = None                                # the place is already in front of the person
    d = Trouble(here, w, details(e, file, deep) if e is not None else "", go[0] if go and not again else None, again); B.close_popups(); d.exec(); d.deleteLater()
    if d.went:
        QtCore.QTimer.singleShot(0, go[1])
    return d.result() == W.QDialog.DialogCode.Accepted


def files(app, bad, added, places=False):
    """Some of the chosen files did not fit. bad: (path, error), or only a name if the name itself is wrong."""
    if len(bad) == 1 and not added and not isinstance(bad[0], str):
        return show(app, bad[0][1], "measure", bad[0][0])
    why, do = [], []; q = lambda x: [f"• {_quote(os.path.basename(n))}" for n in x[:8]] + (["…"] if len(x) > 8 else [])
    names = [x for x in bad if isinstance(x, str)]
    if names:
        why.append("\n".join([t("Не подошли имя или состав файла:", "The name or the contents do not fit:")] + q(names))); do.append(t("Имя должно быть вида PLACE1-POS1.txt: номер места и номер точки. Если сабы разные, ещё и номер саба: PLACE1-POS1-SUB1.txt.", "A name must look like PLACE1-POS1.txt: the number of the place and of the position. If the subs differ, the number of the sub too: PLACE1-POS1-SUB1.txt.") if places else ""); do.append(t("Нужны замеры с фазой.", "The measurements need phase."))
    for title in dict.fromkeys(explain(e, "measure", f).title for f, e in (x for x in bad if not isinstance(x, str))):
        mine = [(f, e) for f, e in (x for x in bad if not isinstance(x, str)) if explain(e, "measure", f).title == title]; why.append(title + "." if _quote(os.path.basename(mine[0][0])) in title else "\n".join([title + ":"] + q([f for f, _e in mine]))); do += explain(mine[0][1], "measure", mine[0][0]).do
    w = Words(t(f"Не подошли файлы: {len(bad)}", f"Files that did not fit: {len(bad)}"), (t(f"Остальные добавлены: {added}.", f"The others were added: {added}.") + "\n\n" if added else "") + "\n\n".join(why), *dict.fromkeys(x for x in do if x), go=REW)
    return show(app, "\n".join(x if isinstance(x, str) else f"{os.path.basename(x[0])}: {type(x[1]).__name__}: {x[1]}" for x in bad), words=w)


# ------------------------------------------------------------------ errors nobody caught
_seen = set()


def catch(tp, e, tb):
    """Goes in place of sys.excepthook: an error inside the program does not pass in silence, but the same one is shown once."""
    if sys.stderr is not None:                   # a windowed program in Windows does not have it
        sys.__excepthook__(tp, e, tb)
    if not issubclass(tp, Exception) or W.QApplication.instance() is None:
        return
    x = traceback.extract_tb(tb); k = (tp.__name__, x[-1].filename, x[-1].lineno) if x else tp.__name__
    if k not in _seen:
        _seen.add(k); QtCore.QTimer.singleShot(0, lambda: _late(e))          # not from inside a drawing


def _late(e):
    app = getattr(W.QApplication.instance(), "win", None)
    if app is not None and not isinstance(W.QApplication.activeModalWidget(), Trouble):
        show(app, e, deep=True)
