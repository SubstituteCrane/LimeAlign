"""Built-in USB link to a miniDSP 2x4 HD: nothing has to be installed and no other program is started.

The protocol (packet format, command numbers, addresses in the DSP, order of the steps) comes from minidsp-rs
by Mathieu Rene, https://github.com/mrene/minidsp-rs, Apache License 2.0. This file is a changed version of it:
rewritten in Python and reduced to the commands Lime Align uses. The license text is in release/licenses/minidsp-rs.txt.

How it works:
* The input is the same command list that minidsp-rs gets from Lime Align (the Show commands button), so all limits
  of minidsp_cli.py apply here too, and the bytes sent are the same as those of minidsp-rs.
* The whole list is turned into packets first. A command that cannot be understood stops the job before anything is sent.
* The device is asked what it is. Nothing is written unless it says it is a 2x4 HD.
* Every packet waits for its answer. After a failure the link is opened again and the whole list is repeated:
  it sets values and does not add to them.
* There are no firmware commands here: only the preset, gain, mute, delay, polarity, routing, biquads and bypass switches.
* Filters cannot be read back from the device, so the program knows only that the device accepted them.
"""
from __future__ import annotations

import glob
import math
import os
import struct
import sys
import time

from .i18n import t2
from .minidsp_cli import FS_DEVICE, PEQ_SLOTS, XOVER_SLOTS, MiniDSPCli, MiniDSPError

USB_ID = (0x2752, 0x0011)       # only the 2x4 HD: a UMIK microphone has the same vendor number and must be left alone
MODEL = (10, 100)               # hardware id and DSP version of the 2x4 HD
REPORT = 64                     # bytes in one USB packet
REPLY = 10.0                    # s, how long to wait for an answer
VERSION, SERIAL, PRESET = 0xFFA1, 0xFFFE, 0xFFD8        # addresses in the memory of the device
RULE = "70-limealign-minidsp.rules"


# ---------------------------------------------------------------- packets
def _peq(first):                # the slots go backwards: slot 0 is the last one in the memory
    return [first + 5 * k for k in range(PEQ_SLOTS - 1, -1, -1)]


INPUT = [dict(mute=i, gain=26 + i, route=6 + 4 * i, peq=_peq(8280 + 50 * i)) for i in range(2)]
OUTPUT = [dict(mute=2 + i, gain=28 + i, fir=14 + i, comp=22 + i, delay=64 + i, invert=80 + i, peq=_peq(8380 + 50 * i), xover=(8580 + 40 * i, 8600 + 40 * i)) for i in range(4)]
FLAT = (1.0, 0.0, 0.0, 0.0, 0.0)
OFF, ON, BYPASSED = 1, 2, 3     # states of a switch in the DSP


def _f32(v):
    v = float(v)
    if not math.isfinite(v):
        raise MiniDSPError("недопустимое число в команде")
    return struct.pack("<f", v)


def _addr(a, bit=True):
    return struct.pack(">I", a | (0x800000 if bit else 0))[1:]


def _write(a, value):
    return b"\x13" + _addr(a) + value


def _switch(a, n):
    return _write(a, struct.pack("<HH", n, 0))


def _biquad(a, c):
    return b"\x30" + _addr(a) + b"\0\0" + b"".join(_f32(x) for x in c)


def _bypass(a, on):
    return b"\x19" + _addr(a, on)


def _samples(ms):
    """Delay in samples, rounded in the same steps as in minidsp-rs: 32-bit seconds, whole microseconds, samples."""
    ms = float(ms)
    if not 0 <= ms <= 80:
        raise MiniDSPError("задержка вне допустимого диапазона")
    s = struct.unpack("<f", _f32(struct.unpack("<f", _f32(ms))[0] / 1000))[0]
    return round(round(s * 1e9) // 1000 * FS_DEVICE / 1e6)


def _coeffs(path, most):
    """Biquads from the file written for minidsp-rs: a line "biquadN," and five lines "b0=…,"."""
    with open(path, encoding="utf-8") as fh:
        x = [s.strip().rstrip(",") for s in fh if s.strip()]
    out = [[v.partition("=") for v in x[i + 1:i + 6]] for i in range(0, len(x), 6)]
    if len(out) > most or any(not x[i].startswith("biquad") for i in range(0, len(x), 6)) or any([v[0] for v in q] != ["b0", "b1", "b2", "a1", "a2"] for q in out):
        raise MiniDSPError("не удалось прочитать файл с биквадами")
    return [tuple(float(v[2]) for v in q) for q in out]


def _command(line):
    """One line of the command list -> packets."""
    q = line.split('"'); w = q[0].split(); path = q[1] if len(q) == 3 else None; last = w[-1]
    onoff = {"on": True, "off": False}
    if w[0] == "config" and len(w) == 2 and w[1] in ("0", "1", "2", "3"):
        return [bytes((0x25, int(w[1]), 1))]
    if not w[1].isdigit():                      # -1 would silently become the last output
        raise ValueError(line)
    c = {"input": INPUT, "output": OUTPUT}[w[0]][int(w[1])]; k = w[2]
    if k == "gain" and float(last) <= 6:
        return [_write(c["gain"], _f32(last))]
    if k == "mute":
        return [_switch(c["mute"], OFF if onoff[last] else ON)]
    if k == "delay":
        return [_switch(c["delay"], _samples(last))]
    if k == "invert":
        return [_switch(c["invert"], int(onoff[last]))]
    if k == "routing" and w[3] in ("0", "1", "2", "3") and w[4] == "enable":
        return [_switch(c["route"] + int(w[3]), ON if onoff[last] else OFF)]
    if k == "fir" and w[3] == "bypass":
        return [_switch(c["fir"], BYPASSED if onoff[last] else ON)]
    if k == "compressor" and w[3] == "-b":
        return [_switch(c["comp"], BYPASSED if onoff[last] else ON)]
    if k == "peq" and w[3] == "all":
        if w[4] == "bypass":
            return [_bypass(a, onoff[last]) for a in c["peq"]]
        if last == "clear" or last == "import" and path:
            f = _coeffs(path, PEQ_SLOTS) if path else []; f += [FLAT] * (PEQ_SLOTS - len(f))
            return [x for a, z in zip(c["peq"], f) for x in (_biquad(a, z), _bypass(a, False))]
    if k == "crossover" and w[3] in ("all", "0", "1") and w[4] == "all":
        g = c["xover"] if w[3] == "all" else [c["xover"][int(w[3])]]
        if w[5] == "bypass":
            return [_bypass(a, onoff[last]) for a in g]
        if last == "clear" or last == "import" and path and len(g) == 1:
            f = _coeffs(path, XOVER_SLOTS) if path else []; f += [FLAT] * (XOVER_SLOTS - len(f))
            return [_biquad(a + 5 * i, z) for a in g for i, z in enumerate(f)] + ([_bypass(g[0], False)] if path else [])
    raise ValueError(line)


def packets(lines):
    """The whole command list -> packets. Fails before anything is sent if a single line is not understood."""
    out = []
    for s in lines:
        if s.strip() and not s.startswith("#"):
            try:
                out += _command(s)
            except (ValueError, KeyError, IndexError, OSError) as e:
                raise MiniDSPError(f"встроенная связь не знает команду: {s}") from e
    return out


def frame(p):
    """Length, command, checksum."""
    b = bytes((len(p) + 1,)) + p
    return b + bytes((sum(b) & 255,))


def answers(p, r):
    """Is r the answer to the command p? The device also sends news on its own (a turn of the volume knob), in the same stream."""
    if p[0] == 0x05:
        return r[:3] == p[:3] and len(r) == 3 + p[3]
    if p[0] == 0x31:
        return r[:1] == b"\x31" and len(r) >= 4
    if p[0] == 0x25:
        return r[:1] == b"\xab"
    return r == b""


# ---------------------------------------------------------------- USB
class _Lost(Exception):
    """The link failed; the job may be repeated."""


class _Raw:
    """Linux: the kernel gives every HID device as a file, no library is needed."""
    SYS, DEV = "/sys/class/hidraw", "/dev"

    @classmethod
    def paths(cls):
        out = []
        for d in sorted(glob.glob(os.path.join(cls.SYS, "*"))):
            try:
                with open(os.path.join(d, "device", "uevent"), encoding="ascii", errors="replace") as fh:
                    if f"HID_ID=0003:{USB_ID[0]:08X}:{USB_ID[1]:08X}" in fh.read().upper():
                        out.append(os.path.join(cls.DEV, os.path.basename(d)))
            except OSError:
                pass                            # unplugged just now
        return out

    def __init__(self, path):
        try:
            self.fd = os.open(path, os.O_RDWR)
        except PermissionError as e:
            raise MiniDSPError(f"нет прав на USB-устройство miniDSP. Скопируйте файл {RULE} из папки программы в /etc/udev/rules.d и подключите miniDSP заново") from e

    def write(self, b):
        os.write(self.fd, b)

    def read(self, seconds):
        import select
        if not select.select([self.fd], [], [], max(0.0, seconds))[0]:
            return b""
        b = os.read(self.fd, REPORT)
        if not b:
            raise OSError("read")
        return b

    def close(self):
        os.close(self.fd)


class _Hidapi:
    """Windows and others: through hidapi, the library minidsp-rs uses as well."""
    @staticmethod
    def _hid():
        try:
            import hid
        except ImportError as e:
            raise MiniDSPError("не установлен модуль hidapi (pip install hidapi)") from e
        return hid

    @classmethod
    def paths(cls):
        return sorted({d["path"] for d in cls._hid().enumerate(*USB_ID)})

    def __init__(self, path):
        self.d = self._hid().device(); self.d.open_path(path)

    def write(self, b):
        if self.d.write(b) < 0:
            raise OSError(self.d.error() or "write")

    def read(self, seconds):
        return bytes(self.d.read(REPORT, max(1, int(seconds * 1000))))      # 0 would mean "wait forever"

    def close(self):
        self.d.close()


PORT = _Raw if sys.platform.startswith("linux") else _Hidapi


class Link:
    """One open device: a command, then its answer."""

    def __init__(self, path):
        try:
            self.port = PORT(path)
        except OSError as e:
            raise _Lost(f"не удалось открыть устройство: {e}") from e

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        try:
            self.port.close()
        except OSError:
            pass                                # already unplugged

    def ask(self, p):
        try:
            self.port.write(b"\0" + frame(p).ljust(REPORT, b"\xff")); end = time.monotonic() + REPLY
            while (left := end - time.monotonic()) > 0:
                r = self.port.read(left)
                if r and 0 < r[0] <= len(r) and answers(p, r[1:r[0]]):
                    return r[1:r[0]]
        except OSError as e:
            raise _Lost(f"сбой USB: {e}") from e
        raise _Lost("устройство не ответило")

    def quiet(self):
        """Throw away answers left from an earlier, broken job."""
        try:
            for _ in range(200):
                if not self.port.read(0.001):
                    return
        except OSError as e:
            raise _Lost(f"сбой USB: {e}") from e

    def memory(self, a, n=1):
        return int.from_bytes(self.ask(struct.pack(">BHB", 0x05, a, n))[3:], "big")

    def about(self):
        """(hardware id, DSP version), serial number."""
        self.quiet(); hw = self.ask(b"\x31")[3]
        return (hw, self.memory(VERSION)), 900000 + self.memory(SERIAL, 2)

    def preset(self):
        return self.memory(PRESET)

    def send(self, p):
        self.ask(p)
        if p[0] == 0x25:                        # the preset is loaded for a while: go on only when the device reports the new one
            end = time.monotonic() + REPLY
            while self.preset() != p[1]:
                if time.monotonic() > end:
                    raise _Lost("пресет не переключился")
                time.sleep(0.5)


# ---------------------------------------------------------------- the same methods as with minidsp-rs
class MiniDSPUsb(MiniDSPCli):
    """Takes the place of MiniDSPCli: everything is the same except the last step, where that one starts minidsp-rs."""

    def __init__(self, device_index=None, fs=FS_DEVICE):
        super().__init__("", device_index, fs=fs)

    def check_exe(self):
        if self.fs != FS_DEVICE:
            raise MiniDSPError("встроенная связь работает только с miniDSP 2x4 HD: частота DSP должна быть 96000")

    def _devices(self):
        """[(serial number, path)] of all 2x4 HD, sorted by the serial number like in minidsp-rs."""
        out, bad = {}, None
        for path in PORT.paths():
            try:
                with Link(path) as d:
                    model, serial = d.about()
            except _Lost as e:
                bad = e; continue
            if model == MODEL:
                out.setdefault(serial, path)
            else:
                bad = MiniDSPError(f"это не miniDSP 2x4 HD (код устройства {model[0]}/{model[1]}). Выберите связь через minidsp-rs")
        if not out:
            raise bad or _Lost("miniDSP 2x4 HD не найден")
        return sorted(out.items())

    def _job(self, extra, todo):
        ds = self._devices()
        if extra == ["probe"]:
            out = []
            for i, (serial, path) in enumerate(ds):
                with Link(path) as d:
                    d.quiet(); n = d.preset() + 1
                out.append(t2(f"{i}: miniDSP 2x4 HD, серийный номер {serial}, пресет {n}", f"{i}: miniDSP 2x4 HD, serial number {serial}, preset {n}"))
            return "\n".join(out)
        i = int(self.device_index or 0)
        if i >= len(ds):
            raise MiniDSPError(f"нет устройства № {i}: найдено miniDSP 2x4 HD: {len(ds)}")
        with Link(ds[i][1]) as d:
            d.quiet()
            if todo is None:
                return f"preset: {d.preset()}"
            for p in todo:
                d.send(p)
        return ""

    def _run(self, extra, attempts=3):
        self.check_exe(); todo = None
        if extra[:1] == ["-f"]:
            with open(extra[1], encoding="utf-8") as fh:
                todo = packets(fh.read().splitlines())
        for k in range(attempts):
            if k:
                time.sleep(1.0)
            try:
                return self._job(extra, todo)
            except _Lost as e:
                last = str(e); self.log.append(("usb " + " ".join(extra), 1, last))
        raise MiniDSPError(f"встроенная связь с miniDSP: {last}. Проверьте USB и питание, закройте программу miniDSP и minidsp-rs")
