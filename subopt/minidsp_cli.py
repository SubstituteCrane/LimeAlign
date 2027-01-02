"""Uploading filters to the miniDSP through the open program minidsp-rs (the `minidsp` command).

How it works:
* Here Lime Align does not work with USB itself (the built-in link is in minidsp_usb.py). It writes a text file with minidsp-rs commands and starts
  one executable, whose path you gave in the settings, with the argument `-f <file>`.
  No command shell, no network. The command file can be looked at in advance
  (the Show commands button): it holds only numbers and output numbers.
* Only the chosen preset is written: every batch of commands starts with `config <preset>`.
  Other presets are not touched. Inputs only if the shared PEQ is on, and only their filters.
* Before the first upload save the configuration in the miniDSP app (an .xml file):
  minidsp-rs cannot make a full backup.
* The official miniDSP app must be closed, because the device cannot work
  with two programs at once. Its screen will not show changes made by minidsp-rs.

minidsp-rs documentation: https://minidsp-rs.pages.dev/cli (a link for you; the program does not open it).
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import time

import numpy as np

from . import dsp
from .i18n import t2
from .export import biquads, minidsp_text
from .optimizer import common_of, fold, sub_filter

PEQ_SLOTS = 10       # PEQ slots per output of a 2x4 HD
SETTLE = 6.0         # after a reset of the DSP its outputs were silent for about 4 s on a real 2x4 HD
_ready = {"at": 0.0}  # shared by all objects: a write in one window, a measurement in another
XOVER_SLOTS = 4      # biquads in a crossover group
FS_DEVICE = 96000    # 2x4 HD; for other devices the rate is set in the settings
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
    # always four biquads: if one is missing, minidsp-rs clears the whole group and erases those already written
    secs = list(secs) + [(np.array([1.0, 0, 0]), np.array([1.0, 0, 0]))] * (XOVER_SLOTS - len(secs))
    lines = []
    for i, (b, a) in enumerate(secs, 1):
        b, a = dsp.normalized(b, a)
        last = i == len(secs)
        lines += [f"biquad{i},", f"b0={b[0]:.15f},", f"b1={b[1]:.15f},", f"b2={b[2]:.15f},",
                  f"a1={-a[1]:.15f},", f"a2={-a[2]:.15f}" + ("" if last else ",")]
    return "\n".join(lines) + "\n"


def build_commands(preset: int, items, folder, write_subsonic=True, mute_others=None, routing=None, fs=FS_DEVICE, shared=None):
    """items: a list of (output from 0, parameters, limits). Returns the lines of the command file."""
    if not 1 <= int(preset) <= 4:
        raise MiniDSPError("пресет должен быть от 1 до 4")
    lines = ["# Lime Align -> minidsp-rs", f"config {int(preset) - 1}"]
    if shared is None:                          # the inputs must not be touched: spread the shared part over the outputs
        items = [(o, *fold([p]), c) for o, p, c in items]
    else:
        com = common_of([p for _o, p, _c in items]) or dict(allpass=[], peq=[]); n = len(biquads(com, fs))
        if n > PEQ_SLOTS:
            raise MiniDSPError(f"общий PEQ: {n} биквадов, а на входе miniDSP только {PEQ_SLOTS}")
        if n:
            f = os.path.join(folder, "input_shared.txt")
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(minidsp_text(com, fs))
        for i in _inputs(shared):               # the same on all inputs of the subs, otherwise they would drift apart
            lines.append(f'input {i} peq all import "{f}"' if n else f"input {i} peq all clear")
    for out, p, c in items:
        out = int(out)
        if not 0 <= out <= 3:
            raise MiniDSPError("выход miniDSP должен быть от 1 до 4")
        n = len(biquads(p, fs, c))
        if n > PEQ_SLOTS:
            raise MiniDSPError(t2(f"выход {out + 1}: {n} биквадов, а в miniDSP только {PEQ_SLOTS}", f"output {out + 1}: {n} biquads, but the miniDSP has only {PEQ_SLOTS}"))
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
        # routing: which miniDSP inputs feed the output of a sub (input N routing OUT enable on/off)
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
    """Sub outputs to neutral: PEQ, crossover (the subsonic is in it too), delay, inversion, FIR, compressor.
    gains: output (from 0) -> the gain to write; None: keep the one that is set. Inputs, routing and the other outputs are not touched."""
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
    """A built program substitutes its own libraries through LD_LIBRARY_PATH. Another program has no use for them."""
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

    active = None                # the preset this object has seen or set

    def is_on(self, preset):
        """Is this preset already on? Selecting a preset resets the DSP: its outputs stay silent for a few seconds, even if the preset is the same."""
        if self.active is None:
            try:
                m = re.search(r"preset\D{0,10}(\d)", self.status(), re.I); self.active = int(m.group(1)) + 1 if m else None
            except MiniDSPError:
                return False         # the command itself will report the failure
        return self.active == int(preset)

    def wait_left(self):
        """Seconds until the outputs can be trusted to play after the last reset."""
        return max(0.0, _ready["at"] - time.monotonic())

    def _sent(self, lines):
        k = [int(x.split()[1]) + 1 for x in lines if x.startswith("config ")]
        if k:
            self.active = k[-1]; _ready["at"] = time.monotonic() + SETTLE

    def _run(self, extra, attempts=2):
        """Runs minidsp-rs. A USB failure (for example "hidapi error: WriteFile") can be a one-off,
        so the command is silently repeated after a second. Repeating a whole batch of commands
        is safe: it sets values and does not add to them."""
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
            out = self._run(["-f", path]); self._sent(lines); return out

    def upload(self, preset, items, write_subsonic=True, mute_others=None, routing=None, shared=None):
        with tempfile.TemporaryDirectory(prefix="limealign_") as d:
            lines = build_commands(preset, items, d, write_subsonic, mute_others, routing, self.fs, shared)
            path = os.path.join(d, "commands.txt")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("\n".join(lines) + "\n")
            self._run(["-f", path]); self._sent(lines)
        return lines

    def clear(self, preset, gains, shared=None):
        return self.run_batch(build_clear(preset, gains, shared))

    def gains(self, preset, gains):
        """Only the gain at the outputs, the rest is not touched."""
        return self.run_batch(([] if self.is_on(preset) else [f"config {int(preset) - 1}"]) + [f"output {int(o)} gain -- {_gain(g)}" for o, g in gains.items()])

    def mute(self, preset, outputs_on, outputs_off):
        lines = [] if self.is_on(preset) else [f"config {int(preset) - 1}"]
        lines += [f"output {int(o)} mute on" for o in outputs_on]
        lines += [f"output {int(o)} mute off" for o in outputs_off]
        return self.run_batch(lines)


def preview(preset, items, write_subsonic=True, routing=None, fs=FS_DEVICE, shared=None):
    """Text of the commands without running them (filter files are written to a temporary folder and deleted at once)."""
    with tempfile.TemporaryDirectory(prefix="limealign_") as d:
        lines = build_commands(preset, items, d, write_subsonic, routing=routing, fs=fs, shared=shared)
    return "\n".join(lines)


# ---------------------------------------------------------------- simulator
class SimMiniDSP:
    """"A miniDSP inside the computer" for testing: keeps what was uploaded and applies it to the signal.
    hidden: hidden differences of a real path (to test feedback): output -> dict(delay_ms, gain_db, invert)."""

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
