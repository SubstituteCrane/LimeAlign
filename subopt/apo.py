"""Equalizer APO: the sub filters in one own file next to config.txt.

How it works:
* The program writes only LimeAlign.txt in the Equalizer APO settings folder and once adds an Include line
  to the end of config.txt (the old config.txt is kept next to it). Your other settings do not change.
* Equalizer APO notices the changed file and applies it at once. No administrator rights are needed.
* The bass is taken from one channel (usually LFE), copied to the sub channels and processed there separately for each.
* The interface is the same as for the miniDSP: rig.py does not know which one it works with.
"""
from __future__ import annotations

import json
import os
import time

from . import dsp
from .i18n import t2
from .minidsp_cli import MiniDSPError
from .optimizer import identity_params

CHANNELS = ["L", "R", "C", "LFE", "RL", "RR", "SL", "SR"]       # order of the 7.1 channels in Windows
FILE = "LimeAlign.txt"
BACKUP = "config-before-LimeAlign.txt"
INCLUDE = "Include: " + FILE
DEFAULT_DIR = r"C:\Program Files\EqualizerAPO\config"
HEAD = "# state: "


RATES = (44100, 48000, 88200, 96000, 176400, 192000)       # the Linkwitz transform is written for them: a ready biquad depends on the rate


def cons_dict(c, subsonic=True):
    d = dict(hz=float(c.subsonic_hz), kind=c.subsonic_kind) if subsonic and c.subsonic_hz else {}
    if c.lt:
        d["lt"] = [float(x) for x in c.lt]
    return d


def lt_text(lt):
    t = []
    for i, fs in enumerate(RATES):
        b, a = dsp.normalized(*dsp.lt_coeffs(lt, fs)); t += [f"{'If' if i == 0 else 'ElseIf'}: sampleRate == {fs}", "Filter: ON IIR Order 2 Coefficients " + " ".join(f"{float(x):.15f}" for x in (*b, *a))]
    return t + ["EndIf:"]


def _n(x, d=3):
    return f"{float(x):.{d}f}"


def channel_text(ch, p, c) -> list[str]:
    """Processing of one sub. Inversion goes through Copy: Preamp has no sign."""
    g = float(p.get("gain_db", 0.0))
    if not -60 <= g <= 6:
        raise MiniDSPError(t2("усиление на выходе должно быть от -60 до +6 дБ", "the output gain must be from -60 to +6 dB"))
    if not 0 <= p["delay_ms"] <= 200:
        raise MiniDSPError(t2("задержка вне допустимого диапазона", "the delay is out of range"))
    t = [f"Channel: {ch}", f"Preamp: {_n(g)} dB"]
    if c.get("lt"):
        t += lt_text(c["lt"])
    for e in (p, p.get("common") or {}):        # there is no limit on bands, so the shared PEQ is simply repeated for each sub
        t += [f"Filter: ON AP Fc {_n(f)} Hz Q {_n(q, 4)}" for f, q in e.get("allpass", ())]
        t += [f"Filter: ON PK Fc {_n(f)} Hz Gain {_n(a)} dB Q {_n(q, 4)}" for f, a, q in e.get("peq", ()) if abs(a) > 1e-6]
    if c.get("hz"):
        t += [f"Filter: ON HPQ Fc {_n(c['hz'])} Hz Q {_n(q, 6)}" for q in dsp.hp_qs(c["kind"])]
    if p["delay_ms"] > 0:
        t.append(f"Delay: {_n(p['delay_ms'])} ms")
    if p["invert"]:
        t.append(f"Copy: {ch}=-1.0*{ch}")
    return t


def render(state) -> str:
    src = state["src"]; outs = sorted(state["subs"], key=int); t = ["# Lime Align writes this file itself. Your changes here will be lost.", HEAD + json.dumps(state, separators=(",", ":"))]
    for o in outs:                              # copies first: the source is not processed yet
        if CHANNELS[int(o)] != src:
            t.append(f"Copy: {CHANNELS[int(o)]}={src}")
    for o in outs:
        s = state["subs"][o]; t += channel_text(CHANNELS[int(o)], s["p"], s["c"])
        if s.get("mute"):
            t.append(f"Copy: {CHANNELS[int(o)]}=0.0")
    return "\n".join(t + ["Channel: all"]) + "\n"


class ApoEQ:
    label = "Equalizer APO"

    def __init__(self, folder, src="LFE", settle=0.6):
        self.dir, self.src, self.settle = folder, src, settle
        self.path = os.path.join(folder or "", FILE); self.config = os.path.join(folder or "", "config.txt")

    # ---- files
    def check(self):
        if not self.dir or not os.path.isfile(self.config):
            raise MiniDSPError(t2("в этой папке нет config.txt: укажите папку config программы Equalizer APO", "there is no config.txt in this folder: choose the config folder of Equalizer APO"))

    def _config(self) -> bytes:
        self.check()
        with open(self.config, "rb") as fh:
            return fh.read()

    def installed(self) -> bool:
        return any(x.strip() == INCLUDE.encode() for x in self._config().splitlines())

    def foreign(self) -> int:
        """How many other active lines config.txt has: they keep working together with ours."""
        n = 0
        for x in self._config().decode("utf-8", "replace").splitlines():
            k = x.strip().split(":", 1)[0].strip().lower() if ":" in x and not x.strip().startswith("#") else ""
            n += x.strip() != INCLUDE and (k.startswith("filter") or k in ("preamp", "delay", "copy", "include", "graphiceq", "convolution", "vstplugin", "loudnesscorrection"))
        return n

    def install(self):
        """Connect our own file. The old config.txt is saved once."""
        old = self._config()
        if self.installed():
            return False
        self._try(lambda: self._install(old)); return True

    def _install(self, old):
        b = os.path.join(self.dir, BACKUP)
        if not os.path.exists(b):
            with open(b, "wb") as fh:
                fh.write(old)
        nl = b"" if not old or old.endswith(b"\n") else b"\r\n"
        with open(self.config, "ab") as fh:     # Device and Channel could have stayed selected higher up in the file
            fh.write(nl + b"\r\nDevice: all\r\nChannel: all\r\n" + INCLUDE.encode() + b"\r\n")

    @staticmethod
    def _try(fn):
        try:
            return fn()
        except OSError as e:
            raise MiniDSPError(t2(f"не удалось записать файл Equalizer APO: {e}", f"cannot write the Equalizer APO file: {e}")) from e

    def state(self) -> dict:
        try:
            with open(self.path, encoding="ascii") as fh:
                line = next(x for x in fh if x.startswith(HEAD))
            s = json.loads(line[len(HEAD):])
            if isinstance(s.get("subs"), dict) and all(k.isdigit() and int(k) < len(CHANNELS) for k in s["subs"]):
                s["src"] = self.src; return s
        except (OSError, StopIteration, ValueError, AttributeError):
            pass
        return dict(src=self.src, subs={})

    def _write(self, s):
        if self.src not in CHANNELS:
            raise MiniDSPError(t2("неизвестный канал-источник", "unknown source channel"))
        text = render(s); self.check()

        def put():
            with open(self.path, "w", encoding="ascii", newline="\r\n") as fh:
                fh.write(text)
        self._try(put); self.install(); time.sleep(self.settle)

    @staticmethod
    def _sub(s, o):
        return s["subs"].setdefault(str(int(o)), dict(p=identity_params(1)[0], c={}))

    # ---- the same abilities as the miniDSP
    def upload(self, preset, items, write_subsonic=True, mute_others=None, routing=None, shared=None):
        s = self.state(); s["subs"] = {k: v for k, v in s["subs"].items() if int(k) in [int(i[0]) for i in items]}
        for o, p, c in items:
            s["subs"][str(int(o))] = dict(p=dict(delay_ms=float(p["delay_ms"]), invert=bool(p["invert"]), gain_db=float(p.get("gain_db", 0.0)),
                                                allpass=[[float(x) for x in q] for q in p["allpass"]], peq=[[float(x) for x in q] for q in p["peq"]], **({"common": {k: [[float(x) for x in q] for q in v] for k, v in p["common"].items()}} if p.get("common") else {})),
                                          c=cons_dict(c, write_subsonic))
        for o in mute_others or []:
            self._sub(s, o)["mute"] = True
        self._write(s)

    def clear(self, preset, gains, shared=None):
        s = self.state(); old = s["subs"]; s["subs"] = {}
        for o, g in gains.items():
            was = old.get(str(int(o)), {}).get("p", {}).get("gain_db", 0.0)
            s["subs"][str(int(o))] = dict(p=dict(identity_params(1)[0], gain_db=float(was if g is None else g)), c={})
        self._write(s)

    def gains(self, preset, gains):
        s = self.state()
        for o, g in gains.items():
            self._sub(s, o)["p"]["gain_db"] = float(g)
        self._write(s)

    def mute(self, preset, on, off):
        s = self.state()
        for o in on:
            self._sub(s, o)["mute"] = True
        for o in off:
            self._sub(s, o).pop("mute", None)
        self._write(s)

    def remove(self):
        """Stop processing the sound: the file stays, but empty."""
        self.check(); self._try(lambda: open(self.path, "w", encoding="ascii").write("# Lime Align: off\n"))

    def text(self) -> str:
        try:
            with open(self.path, encoding="ascii") as fh:
                return "".join(x for x in fh if not x.startswith(HEAD))
        except (OSError, ValueError):
            return ""
