"""Загрузка фильтров в miniDSP через открытую программу minidsp-rs (команда `minidsp`).

Как это устроено:
* Lime Align не работает с USB сам. Он пишет текстовый файл команд minidsp-rs и запускает
  один исполняемый файл, путь к которому вы указали в настройках, с аргументом `-f <файл>`.
  Без командной оболочки (shell), без сети. Файл команд можно посмотреть заранее
  (кнопка «Показать команды») — там только числа и номера выходов.
* Пишется только выбранный пресет: каждая пачка команд начинается с `config <пресет>`.
  Остальные пресеты не трогаются. Входы — только если включён общий PEQ, и только их фильтры.
* Перед первой загрузкой сохраните конфигурацию в программе miniDSP (файл .xml):
  minidsp-rs не умеет делать полную резервную копию.
* Официальная программа miniDSP должна быть закрыта — устройство не может работать
  с двумя программами сразу. Её экран не покажет изменения, сделанные minidsp-rs.

Документация minidsp-rs: https://minidsp-rs.pages.dev/cli (ссылка для вас; программа её не открывает).
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time

import numpy as np

from . import dsp
from .export import biquads, minidsp_text
from .optimizer import common_of, fold, sub_filter

PEQ_SLOTS = 10       # PEQ на выход у 2x4 HD
XOVER_SLOTS = 4      # биквадов в группе кроссовера
FS_DEVICE = 96000    # 2x4 HD; для других устройств частота задаётся в настройках
FS_LIST = (44100, 48000, 88200, 96000, 176400, 192000)


class MiniDSPError(Exception):
    pass


def _num(v):
    v = float(v)
    if not np.isfinite(v):
        raise MiniDSPError("недопустимое число в команде")
    return f"{v:.3f}"


def hp_text(cons, fs=FS_DEVICE):
    secs = dsp.hp_sections(cons.subsonic_hz, cons.subsonic_kind, fs) if cons.subsonic_hz else []
    if len(secs) > XOVER_SLOTS:
        raise MiniDSPError("сабсоник не помещается в кроссовер")
    # всегда четыре биквада: на недостающий minidsp-rs отвечает очисткой всей группы и стирает уже записанные
    secs = list(secs) + [(np.array([1.0, 0, 0]), np.array([1.0, 0, 0]))] * (XOVER_SLOTS - len(secs))
    lines = []
    for i, (b, a) in enumerate(secs, 1):
        b, a = dsp.normalized(b, a)
        last = i == len(secs)
        lines += [f"biquad{i},", f"b0={b[0]:.15f},", f"b1={b[1]:.15f},", f"b2={b[2]:.15f},",
                  f"a1={-a[1]:.15f},", f"a2={-a[2]:.15f}" + ("" if last else ",")]
    return "\n".join(lines) + "\n"


def build_commands(preset: int, items, folder, write_subsonic=True, mute_others=None, routing=None, fs=FS_DEVICE, shared=None):
    """items: список (выход с 0, параметры, ограничения). Возвращает строки файла команд."""
    if not 1 <= int(preset) <= 4:
        raise MiniDSPError("пресет должен быть от 1 до 4")
    lines = ["# Lime Align -> minidsp-rs", f"config {int(preset) - 1}"]
    if shared is None:                          # входы трогать нельзя: общее раскладываем по выходам
        items = [(o, *fold([p]), c) for o, p, c in items]
    else:
        com = common_of([p for _o, p, _c in items]) or dict(allpass=[], peq=[]); n = len(biquads(com, fs))
        if n > PEQ_SLOTS:
            raise MiniDSPError(f"общий PEQ: {n} биквадов, а на входе miniDSP только {PEQ_SLOTS}")
        if n:
            f = os.path.join(folder, "input_shared.txt")
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(minidsp_text(com, fs))
        for i in _inputs(shared):               # одинаково на все входы сабов, иначе они разойдутся
            lines.append(f'input {i} peq all import "{f}"' if n else f"input {i} peq all clear")
    for out, p, c in items:
        out = int(out)
        if not 0 <= out <= 3:
            raise MiniDSPError("выход miniDSP должен быть от 1 до 4")
        n = len(biquads(p, fs, c))
        if n > PEQ_SLOTS:
            raise MiniDSPError(f"выход {out + 1}: {n} биквадов, а в miniDSP только {PEQ_SLOTS}")
        f = os.path.join(folder, f"out{out + 1}_peq.txt")
        with open(f, "w", encoding="utf-8") as fh:
            fh.write(minidsp_text(p, fs, c) if n else "")
        if n:
            lines.append(f'output {out} peq all import "{f}"')
        else:
            lines.append(f"output {out} peq all bypass on")
        if not 0 <= p["delay_ms"] <= 80:
            raise MiniDSPError("задержка вне допустимого диапазона")
        lines.append(f"output {out} delay {_num(p['delay_ms'])}")
        lines.append(f"output {out} invert {'on' if p['invert'] else 'off'}")
        g = float(p.get("gain_db", 0.0))
        if g > 6:
            raise MiniDSPError("усиление выше +6 дБ не загружается")
        lines.append(f"output {out} gain -- {_num(g)}")
        if write_subsonic and c.subsonic_hz:
            hf = os.path.join(folder, f"out{out + 1}_subsonic.txt")
            with open(hf, "w", encoding="utf-8") as fh:
                fh.write(hp_text(c, fs))
            lines.append(f'output {out} crossover 0 all import "{hf}"')
        lines.append(f"output {out} mute off")
    if routing:
        # маршрутизация: на какие входы miniDSP смотрит выход саба (input N routing OUT enable on/off)
        for out, inputs in routing.items():
            out = int(out)
            if not 0 <= out <= 3 or not inputs or any(i not in (0, 1) for i in inputs):
                raise MiniDSPError("неверная маршрутизация входов miniDSP")
            for inp in (0, 1):
                lines.append(f"input {inp} routing {out} enable {'on' if inp in inputs else 'off'}")
    for out in (mute_others or []):
        lines.append(f"output {int(out)} mute on")
    return lines


def _inputs(shared):
    x = sorted({int(i) for i in shared})
    if not x or any(i not in (0, 1) for i in x):
        raise MiniDSPError("неверный вход miniDSP")
    return x


def _gain(g):
    g = float(g)
    if not -60 <= g <= 6:
        raise MiniDSPError("усиление на выходе должно быть от -60 до +6 дБ")
    return _num(g)


def build_clear(preset: int, gains: dict, shared=None):
    """Выходы сабов в нейтраль: PEQ, кроссовер (в нём и сабсоник), задержка, инверсия, FIR, компрессор.
    gains: выход (с 0) -> какой gain записать; None — не трогать тот, что стоит. Входы, роутинг и остальные выходы не трогаются."""
    if not 1 <= int(preset) <= 4:
        raise MiniDSPError("пресет должен быть от 1 до 4")
    lines = ["# Lime Align -> minidsp-rs", f"config {int(preset) - 1}"]
    for out, g in gains.items():
        o = f"output {int(out)}"
        lines += [f"{o} peq all clear", f"{o} crossover all all clear", f"{o} crossover all all bypass off",
                  f"{o} fir bypass on", f"{o} compressor -b on",
                  f"{o} delay 0.000", f"{o} invert off"] + ([f"{o} gain -- {_gain(g)}"] if g is not None else []) + [f"{o} mute off"]
    return lines + [f"input {i} peq all clear" for i in (_inputs(shared) if shared else [])]


def _env():
    """Собранная программа подставляет свои библиотеки через LD_LIBRARY_PATH. Чужой программе они ни к чему."""
    e = dict(os.environ)
    if getattr(sys, "frozen", False) and "LD_LIBRARY_PATH" in e:
        old = e.pop("LD_LIBRARY_PATH_ORIG", None)
        if old:
            e["LD_LIBRARY_PATH"] = old
        else:
            del e["LD_LIBRARY_PATH"]
    return e


class MiniDSPCli:
    def __init__(self, exe, device_index=None, timeout=40, fs=FS_DEVICE):
        self.fs = fs
        self.exe, self.device_index, self.timeout = exe, device_index, timeout
        self.log = []

    def check_exe(self):
        if not self.exe or not os.path.isfile(self.exe):
            raise MiniDSPError("не найден файл minidsp-rs (minidsp.exe) — укажите путь в настройках оборудования")
        if not os.path.basename(self.exe).lower().startswith("minidsp"):
            raise MiniDSPError("файл должен называться minidsp или minidsp.exe")

    def _args(self, extra):
        a = [self.exe]
        if self.device_index is not None:
            a += ["--device-index", str(int(self.device_index))]
        return a + extra

    def _run(self, extra, attempts=2):
        """Запуск minidsp-rs. Сбой связи по USB (например, «hidapi error: WriteFile») бывает разовым,
        поэтому команда молча повторяется ещё раз через секунду. Пачка команд целиком повторяется
        безопасно: она задаёт значения, а не прибавляет их."""
        self.check_exe()
        args = self._args(extra)
        last = None
        for k in range(attempts):
            if k:
                time.sleep(1.0)
            try:
                r = subprocess.run(args, capture_output=True, text=True, timeout=self.timeout, shell=False,
                                   env=_env(), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except subprocess.TimeoutExpired:
                last = "minidsp-rs не ответил — устройство подключено? программа miniDSP закрыта?"
                continue
            except OSError as e:
                raise MiniDSPError(f"не удалось запустить minidsp-rs: {e}") from e
            self.log.append((" ".join(args), r.returncode, (r.stdout or "") + (r.stderr or "")))
            if r.returncode == 0:
                return r.stdout
            last = f"minidsp-rs вернул ошибку: {(r.stderr or r.stdout).strip()[:400]}"
        raise MiniDSPError(last)

    def probe(self):
        return self._run(["probe"])

    def status(self):
        return self._run([])

    def run_batch(self, lines):
        with tempfile.TemporaryDirectory(prefix="limealign_") as d:
            path = os.path.join(d, "commands.txt")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("\n".join(lines) + "\n")
            return self._run(["-f", path])

    def upload(self, preset, items, write_subsonic=True, mute_others=None, routing=None, shared=None):
        with tempfile.TemporaryDirectory(prefix="limealign_") as d:
            lines = build_commands(preset, items, d, write_subsonic, mute_others, routing, self.fs, shared)
            path = os.path.join(d, "commands.txt")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("\n".join(lines) + "\n")
            self._run(["-f", path])
        return lines

    def clear(self, preset, gains, shared=None):
        return self.run_batch(build_clear(preset, gains, shared))

    def gains(self, preset, gains):
        """Только gain на выходах, остальное не трогается."""
        return self.run_batch([f"config {int(preset) - 1}"] + [f"output {int(o)} gain -- {_gain(g)}" for o, g in gains.items()])

    def mute(self, preset, outputs_on, outputs_off):
        lines = [f"config {int(preset) - 1}"]
        lines += [f"output {int(o)} mute on" for o in outputs_on]
        lines += [f"output {int(o)} mute off" for o in outputs_off]
        return self.run_batch(lines)


def preview(preset, items, write_subsonic=True, routing=None, fs=FS_DEVICE, shared=None):
    """Текст команд без запуска (файлы фильтров пишутся во временную папку и сразу удаляются)."""
    with tempfile.TemporaryDirectory(prefix="limealign_") as d:
        lines = build_commands(preset, items, d, write_subsonic, routing=routing, fs=fs, shared=shared)
    return "\n".join(lines)


# ---------------------------------------------------------------- симулятор
class SimMiniDSP:
    """«miniDSP в компьютере» для проверки: хранит загруженное и применяет к сигналу.
    hidden — скрытые отличия реального тракта (для теста фидбэка): выход -> dict(delay_ms, gain_db, invert)."""

    def __init__(self, n_out=4, hidden=None):
        from .optimizer import identity_params, SubConstraint
        self.params = identity_params(n_out)
        self.cons = [SubConstraint() for _ in range(n_out)]
        self.mutes = [False] * n_out
        self.hidden = hidden or {}
        self.uploads = 0

    def upload(self, preset, items, write_subsonic=True, mute_others=None, routing=None, shared=None):
        self.routing, self.shared = routing, shared
        for out, p, c in items:
            self.params[out] = p; self.cons[out] = c; self.mutes[out] = False
        for o in mute_others or []:
            self.mutes[o] = True
        self.uploads += 1
        return []

    def clear(self, preset, gains, shared=None):
        from .optimizer import identity_params, SubConstraint
        for o, g in gains.items():
            self.params[o] = dict(identity_params(1)[0], gain_db=float(self.params[o].get("gain_db", 0.0) if g is None else g)); self.cons[o] = SubConstraint(); self.mutes[o] = False

    def gains(self, preset, gains):
        for o, g in gains.items():
            self.params[o] = dict(self.params[o], gain_db=float(g))

    def mute(self, preset, outputs_on, outputs_off):
        for o in outputs_on:
            self.mutes[o] = True
        for o in outputs_off:
            self.mutes[o] = False

    def response(self, out, f):
        if self.mutes[out]:
            return np.zeros(len(f), complex)
        fpos = np.maximum(f, 1e-3)
        H = sub_filter(self.params[out], self.cons[out], fpos, fs=FS_DEVICE)
        h = self.hidden.get(out)
        if h:
            H = H * 10 ** (h.get("gain_db", 0) / 20) * np.exp(-1j * 2 * np.pi * fpos * h.get("delay_ms", 0) / 1000)
            if h.get("invert"):
                H = -H
        H[f <= 0] = 0
        return H
