"""Settings of this computer and access to the hardware: microphone, output, miniDSP. Plus the background worker."""
from __future__ import annotations

import copy
import json
import os
import threading
import time
from dataclasses import asdict, fields

import numpy as np
from PySide6 import QtCore, QtWidgets as W

from subopt import device, mains as MM, measure as M
from subopt.apo import CHANNELS
from subopt.i18n import tr
from subopt.minidsp_cli import PEQ_SLOTS
from . import trouble
from .base import APP, over, t

HOME = os.path.expanduser("~")
CONFIG = os.path.join(HOME, ".limealign_qt.json")
OLD_CONFIG = os.path.join(HOME, ".subopt.json")          # the previous program: hardware settings are taken from there once
HW_DEFAULT = dict(enabled=False, backend="soundcard", in_dev="", out_dev="", in_ch=1, n_out=8, sub_ch=4, ref_ch=3, cal_path="", cal_path0="", exclusive=False, shared="off", shared_in="1",
                  sweep=asdict(M.SweepSettings()), dsp_mode="manual", link="rs", exe="", dev_index="", preset=1, subsonic=True, fb_folder="",
                  routing_on=False, dsp_fs="96000", dsp_kind="mini", apo_dir="", apo_src="LFE")
APO = False                     # the subs are controlled by Equalizer APO; updated from the settings
INPUTS = {"1": [0], "2": [1], "12": [0, 1]}


def _read(path):
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def system_lang():
    """First start: Russian if the system interface is in Russian, otherwise English."""
    ui = QtCore.QLocale.system().uiLanguages()
    return "ru" if ui and ui[0].lower().replace("_", "-").split("-")[0] == "ru" else "en"


class Config:
    """One file in the home folder: theme, language, hardware, microphone calibration, matched levels per preset."""

    def __init__(self):
        d = _read(CONFIG)
        self.theme = "light" if d.get("theme") == "light" else "dark"
        self.lang = d["lang"] if d.get("lang") in ("ru", "en") else system_lang()
        self.hw = copy.deepcopy(HW_DEFAULT); src = d.get("hardware") or _read(OLD_CONFIG).get("hardware") or {}
        self.hw.update({k: v for k, v in src.items() if k in HW_DEFAULT})
        sw = asdict(M.SweepSettings()); sw.update({k: v for k, v in (src.get("sweep") or {}).items() if k in sw}); self.hw["sweep"] = sw
        self.mic = d.get("mic", {})             # microphone -> dict(offset, date, weight)
        self.zero = d.get("zero", {})           # preset -> {output: dB}: matched levels, the program's "zero"
        self.state = d.get("state", {})         # preset -> dict(clean, scenario, time): what the program wrote there
        self.flags = d.get("flags", {}); self.recent = d.get("recent", ""); self.own_eq = bool(d.get("own_eq")); self.sync()

    def sync(self):
        global APO
        APO = self.hw["dsp_kind"] == "apo"
        if self.hw["apo_src"] not in CHANNELS:
            self.hw["apo_src"] = "LFE"
        if self.hw["link"] not in ("rs", "usb"):
            self.hw["link"] = "rs"

    def save(self):
        self.sync(); d = dict(theme=self.theme, lang=self.lang, hardware=self.hw, mic=self.mic, zero=self.zero, state=self.state, flags=self.flags,
                 recent=self.recent, own_eq=self.own_eq)
        try:
            tmp = CONFIG + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(d, fh, ensure_ascii=False, indent=1)
            os.replace(tmp, CONFIG)
        except OSError:
            pass                                # it will not be remembered, but work goes on

    def reset_hw(self):
        """Hardware settings back to the defaults, in place: other pages hold the same dictionary. The old file is kept as .bak."""
        self.save()
        try:
            with open(CONFIG, encoding="utf-8") as a, open(CONFIG + ".bak", "w", encoding="utf-8") as b:
                b.write(a.read())
        except OSError:
            pass
        self.hw.clear(); self.hw.update(copy.deepcopy(HW_DEFAULT)); self.save()

    # ---- miniDSP preset
    def key(self):
        if self.hw["dsp_kind"] == "apo":
            return ("sim/" if self.hw["backend"] == "sim" else "") + "apo/" + self.hw["apo_src"]
        if self.hw["backend"] == "sim":
            return f"sim/{self.hw['preset']}"
        return f"{str(self.hw['dev_index']).strip() or '0'}/{self.hw['preset']}"


def own_eq(project):
    return device.active(project.settings) is not None


def apo_ready(hw):
    return bool(hw["apo_dir"]) and os.path.isfile(os.path.join(hw["apo_dir"], "config.txt"))


def dsp_name():
    return "Equalizer APO" if APO else "miniDSP"


def place(app):
    """Where we write: "miniDSP preset 1" or "Equalizer APO"."""
    pr = app.cfg.hw["preset"]; return "Equalizer APO" if APO else t(f"пресет {pr} miniDSP", f"miniDSP preset {pr}")


def in_place(app):
    pr = app.cfg.hw["preset"]; return t("в Equalizer APO", "in Equalizer APO") if APO else t(f"в пресете {pr} miniDSP", f"in miniDSP preset {pr}")


def clash_text():
    return t("Два саба назначены на один канал. Исправьте это на шаге «Подготовка».", "Two subs share one channel. Fix it on the Preparation step.") if APO else t("Два саба назначены на один выход miniDSP. Исправьте это на шаге «Подготовка».", "Two subs share one miniDSP output. Fix it on the Preparation step.")


def auto_dsp(app):
    """The program controls the miniDSP (or the simulator). Never with an own equalizer."""
    hw = app.cfg.hw
    return bool(hw["enabled"]) and not own_eq(app.project) and (hw["backend"] == "sim" or (apo_ready(hw) if hw["dsp_kind"] == "apo" else hw["dsp_mode"] == "cli"))


def out_of(project, s):
    if APO:                                     # 7.1 channel number: LFE first, then sides and rears
        c = s.get("apo_ch"); return CHANNELS.index(c) if c in CHANNELS else [3, 6, 7, 4, 5][min(4, project.subs.index(s))]
    txt = str(s.get("output") or "").strip().split()
    try:
        o = int(txt[-1]) - 1
    except (ValueError, IndexError):
        o = project.subs.index(s)
    return max(0, min(3, o))


def outputs_clash(project):
    """Two subs on one output: different filters cannot be written."""
    o = [out_of(project, s) for s in project.subs]
    return len(set(o)) != len(o)


def sync_zero(app):
    """Matched levels of a preset hold for any project: take them from the program settings."""
    p = app.project; z = app.cfg.zero.get(app.cfg.key())
    if z is None or not auto_dsp(app):
        return False
    new = {s["id"]: float(z[str(out_of(p, s))]) for s in p.subs if abs(float(z.get(str(out_of(p, s)), 0.0))) > 1e-6}
    if new == p.trim:
        return False
    for m in p.measurements:                    # remember the level at which the old measurements were made
        if m.source and m.source.startswith("sub:"):
            m.meta.setdefault("trim", p.trim.get(m.source.split(":", 1)[1], 0.0))
    p.trim = new; p.matched = p.matched or dict(mode="", gains=dict(new), in_dsp=True)
    return True


def store_zero(app):
    p = app.project
    app.cfg.zero[app.cfg.key()] = {str(out_of(p, s)): p.trim.get(s["id"], 0.0) for s in p.subs}; app.cfg.save()


def sweep_settings(hw):
    names = {f.name for f in fields(M.SweepSettings)}
    return M.SweepSettings(**{k: v for k, v in hw["sweep"].items() if k in names})


def shared(app):
    """Is there a place for the shared PEQ: dict(n, f_max) or None. f_max when the speakers use the same input."""
    dev = device.active(app.project.settings); hw = app.cfg.hw
    if dev:
        return dict(n=int(dev["n_shared"]), f_max=0.0) if dev["n_shared"] else None
    if hw["shared"] == "off":
        return None
    return dict(n=10, f_max=float(MM.options(app.project.settings)["fc"]) if hw["shared"] == "all" and hw["dsp_kind"] != "apo" else 0.0)


def places(app, s):
    """Tell the settings of a run what the hardware has room for: the shared PEQ and the filters of one output."""
    s.common = shared(app); s.slots = 0 if own_eq(app.project) or APO else PEQ_SLOTS


def shared_inputs(app):
    """miniDSP inputs that get the shared PEQ; None: leave the inputs alone."""
    hw = app.cfg.hw; p = app.project
    if own_eq(p) or APO or hw["shared"] == "off":
        return None
    if hw["routing_on"]:
        return sorted({i for s in p.subs for i in INPUTS.get(str(s.get("dsp_in", "1")), [0])})
    return INPUTS.get(str(hw["shared_in"]), [0])


def shared_ap(app):
    """Whether the shared all-pass (blend with the speakers) may go there too: the speakers themselves must not use the input."""
    dev = device.active(app.project.settings)
    return bool(shared(app)) and (dev["n_ap"] > 0 if dev else app.cfg.hw["shared"] == "subs" or APO)


def cal_file(hw, near=False):
    """Close up the microphone points at the cone (0°), at the seats at the ceiling (90°). If the right file is missing, the other one is used."""
    a, b = hw.get("cal_path", ""), hw.get("cal_path0", ""); return (b or a) if near else (a or b)


def load_cal(hw, near=False):
    fn = cal_file(hw, near)
    if not fn:
        return None
    try:
        return M.Calibration.load(fn)
    except (OSError, ValueError):
        return None


def mic_offset(cfg, cal):
    """(dB, how it was obtained): dB SPL = dBFS + offset. 'meter': matched to a meter, 'file': approximate, None: none."""
    n = cfg.hw["in_dev"] or "default"; c = cfg.mic.get(n) or cfg.mic.get(n.rsplit(" · ", 1)[0])      # earlier the name was stored without the audio API
    if c:
        return float(c["offset"]), "meter"
    corr = float(cfg.hw["sweep"].get("mic_correction_db", 0.0))
    if cal is not None and cal.sens is not None:
        return 94.0 - cal.sens + corr, "file"
    if cfg.hw["sweep"].get("spl_manual"):
        return 94.0 + corr, "file"
    return 0.0, None


class DemoRoom:
    """Simulator: answers with the measurements of the current project at the position where the microphone "stands"."""
    OWN = ("builtin", "feedback", "feedback-corrected")

    def __init__(self, project, rig_ref, sim):
        from subopt.audio_io import SimRoom
        self.p, self.rig_ref = project, rig_ref
        self.room = SimRoom(n_out=8); self.room.dsp = sim
        self.src = [m for m in project.measurements if m.source and m.source.startswith("sub:") and m.meta.get("origin") not in self.OWN]
        lv = [np.median(m.db[(m.freq > 30) & (m.freq < 100)]) for m in self.src]
        self.g = 10 ** (-max(lv) / 20) * 0.1 if lv else 1.0

    def abort(self):
        pass

    def playrec(self, stim, fs, extra_s=1.5):
        rig = self.rig_ref(); pid = rig.cur_pos or self.p.mlp_id(); self.room.routes = {}
        for s in self.p.subs:
            m = next((x for x in self.src if x.pos == pid and x.source == f"sub:{s['id']}"), None) or \
                next((x for x in self.src if x.source == f"sub:{s['id']}"), None)
            if m is not None:
                self.room.add_sub(rig.sub_channel, rig.out_of(s["id"]), m.freq, m.H * self.g * 10 ** (-m.meta.get("trim", 0.0) / 20))
        if rig.ref_channel is not None:
            self.room.add_ref(rig.ref_channel)
        f = np.arange(0, 24001, 2.0); s = 1j * f / 45          # speakers: roll-off below 45 Hz, the right one slightly closer and louder
        for k, (dt, g) in dict(L=(0.35, 1.0), R=(-0.12, 1.15), C=(0.0, 1.0)).items():
            if MM.SPEAKERS[k] - 1 not in (rig.ref_channel, rig.sub_channel):
                self.room.add_speaker(MM.SPEAKERS[k] - 1, f, 0.05 * g * s ** 2 / (s ** 2 + 1.41 * s + 1) * np.exp(-2j * np.pi * f * dt / 1000))
        return self.room.playrec(stim, fs, extra_s)


SIM = {}                                        # the state of the simulated miniDSP outlives single operations


def mini_link(hw):
    """The miniDSP over USB: through the built-in link or through minidsp-rs."""
    i = int(hw["dev_index"]) if str(hw["dev_index"]).strip() else None; fs = int(hw["dsp_fs"])
    if hw["link"] == "usb":
        from subopt.minidsp_usb import MiniDSPUsb
        return MiniDSPUsb(i, fs)
    from subopt.minidsp_cli import MiniDSPCli
    return MiniDSPCli(hw["exe"], i, fs=fs)


def make_rig(app, folder=None, near=False):
    from subopt.rig import Rig
    cfg, hw, job, p = app.cfg, app.cfg.hw, app.job, app.project
    if not hw["enabled"]:
        raise RuntimeError(t("доступ к оборудованию выключен: включите его в «Настройках»", "hardware access is off: turn it on in Settings"))
    st = sweep_settings(hw); fn = cal_file(hw, near); cal = M.Calibration.load(fn) if fn else None
    if near and fn and not hw["cal_path0"]:
        job.log(t("Файл калибровки 0° не задан, взят 90°. На басу разница между ними мала.", "The 0° calibration file is not set; the 90° one is used. In the bass they hardly differ."))
    off, how = mic_offset(cfg, cal)
    if how == "meter":                          # calibration with a sound level meter applies to the sweeps too
        if cal is not None and cal.sens is not None:
            st.mic_correction_db = off - 94.0 + cal.sens
        else:
            st.mic_correction_db = off - 94.0; st.spl_manual = True
    ref = int(hw["ref_ch"]) - 1 if int(hw["ref_ch"]) > 0 else None
    if ref is None:
        st.ref_mode = "none"
    dsp_ctrl = None; holder = {}
    if hw["backend"] == "sim":
        from subopt.minidsp_cli import SimMiniDSP
        dsp_ctrl = None if own_eq(p) else SIM.setdefault(cfg.key(), SimMiniDSP(8))
        card = DemoRoom(p, lambda: holder["rig"], dsp_ctrl); n_out = 8
    else:
        from subopt import audio_io
        from subopt.audio_io import SoundCard
        devs = SoundCard.devices()

        def find(name, need):
            i = audio_io.find(devs, name, need) if name else None
            if name and i is None:
                raise RuntimeError(t(f"устройство «{name}» не найдено: обновите список в «Настройках»", f"device “{name}” not found: refresh the list in Settings"))
            return i
        n_out = int(hw["n_out"])
        card = SoundCard(find(hw["in_dev"], "max_in"), find(hw["out_dev"], "max_out"), int(hw["in_ch"]) - 1, n_out, exclusive=bool(hw["exclusive"]) and not (APO and not own_eq(p)), ask=job.ask)
        if auto_dsp(app) and APO:
            from subopt.apo import ApoEQ
            dsp_ctrl = ApoEQ(hw["apo_dir"], hw["apo_src"]); dsp_ctrl.check()
        elif auto_dsp(app):
            dsp_ctrl = mini_link(hw); dsp_ctrl.check_exe()
    routing = {out_of(p, s): INPUTS.get(str(s.get("dsp_in", "1")), [0]) for s in p.subs} if hw["routing_on"] else None
    apo = APO and not own_eq(p); sub_ch = CHANNELS.index(hw["apo_src"]) if apo else int(hw["sub_ch"]) - 1
    if sub_ch >= n_out:
        raise RuntimeError(t(f"у выхода {n_out} кан., а бас идёт в канал {sub_ch + 1}: проверьте «Каналов выхода»", f"the output has {n_out} channels but the bass uses channel {sub_ch + 1}: check “Output channels”"))
    rig = Rig(p, card, st, n_out, sub_ch, ref, cal=cal, dsp=dsp_ctrl, preset=int(hw["preset"]), ask=job.ask, log=job.log,
              folder=folder or hw["fb_folder"], write_subsonic=bool(hw["subsonic"]), status=job.status, routing=None if apo else routing, retry=job.retry, outs={s["id"]: out_of(p, s) for s in p.subs} if apo else None, shared=shared_inputs(app))
    rig.fs = int(hw["dsp_fs"]); holder["rig"] = rig; job.rig = rig
    return rig


class Job(QtCore.QObject):
    """One background job for the whole program: the microphone and the miniDSP are shared. Questions are asked in the main window."""
    logged = QtCore.Signal(str); statused = QtCore.Signal(str, float); progressed = QtCore.Signal(str, float)
    busy_changed = QtCore.Signal(bool); data = QtCore.Signal(object)
    _ask = QtCore.Signal(str, object, object, object); _end = QtCore.Signal(object, object, object)

    def __init__(self, win):
        super().__init__(win)
        self.win = win; self.th = None; self.stop_ev = threading.Event(); self.rig = None; self._on = False
        self._ask.connect(self._show); self._end.connect(self._finish)

    def busy(self):
        return self._on

    def start(self, fn, done=None, fail=None, mic=True):
        """mic=False: the job does not touch the microphone, and the SPL meter keeps listening by itself."""
        if self._on:
            self.win.say(t("Сначала дождитесь конца текущей работы.", "Wait for the current job to finish.")); return False
        self._on = True; self.mic = mic; self.stop_ev.clear(); self.rig = None

        def run():
            res = err = None
            try:
                res = fn()
            except Exception as e:              # noqa: BLE001 — the reason is shown to the person
                err = e
            finally:
                if self.rig is not None:
                    self.rig.release()          # the subs must not stay muted
            self._end.emit((done, fail), res, err)
        self.th = threading.Thread(target=run, daemon=True); self.busy_changed.emit(True); self.th.start(); return True          # first everybody lets go of the microphone

    def _finish(self, cb, res, err):
        self._on = False; self.busy_changed.emit(False)
        if err is not None:
            self.logged.emit(t("Ошибка: ", "Error: ") + tr(str(err) or type(err).__name__))
            if cb[1]:
                cb[1](err)
            if not self.stop_ev.is_set():
                trouble.show(self.win, err)
        elif cb[0]:
            cb[0](res)

    def stop(self):
        self.stop_ev.set()
        if self.rig is not None:
            try:
                self.rig.card.abort()
            except Exception:                   # noqa: BLE001
                pass

    # ---- from the background thread
    def _q(self, text, err=None):
        ev, box = threading.Event(), {}
        self._ask.emit(text, err, ev, box)
        while not ev.wait(0.1):
            if self.stop_ev.is_set():
                return False
        return box.get("ok", False)

    def ask(self, text):
        return self._q(text)

    def retry(self, err):
        """The equalizer did not take a command: explain the error and ask whether to try again."""
        return self._q("", err)

    def _show(self, text, err, ev, box):
        b = W.QMessageBox.StandardButton
        try:
            box["ok"] = trouble.show(self.win, err, again=True) if err is not None else W.QMessageBox.question(over(self.win), APP, tr(text), b.Ok | b.Cancel, b.Ok) == b.Ok
        finally:
            ev.set()                            # the job waits for the answer

    def log(self, text):
        self.logged.emit(tr(text))

    def status(self, text, seconds=0.0):
        self.statused.emit(tr(text), float(seconds))

    def progress(self, text, frac):
        self.progressed.emit(tr(text), float(frac))


def store_measurement(app, res, pid, source, near=False):
    """Sweep → project measurement; the previous one of the same place is excluded, not deleted."""
    fo, H, st, r = res; p = app.project; p._n += 1
    name = f"{p.pos(pid)['name']}-{app.source_title(source)} ({t('встроенный', 'built-in')})"
    rig = app.job.rig
    m = M.to_measurement(f"m{p._n}", name, fo, H, st, None if near else r.ref_time_s,
                         dict(snr=r.snr_db, units="dB SPL" if rig is not None and rig.has_spl else "dBFS"))
    m.pos, m.source = pid, source
    if not near and getattr(r, "ref_db", None) is not None:
        m.meta["ref_db"] = round(r.ref_db, 2)
    if getattr(r, "harm", None):
        h = r.harm; rd = lambda a: [None if not np.isfinite(v) else round(float(v), 1) for v in a]
        m.meta["harm"] = dict(f=[round(float(v), 2) for v in h["f"]], L={str(k): rd(v) for k, v in h["L"].items()}, noise={str(k): rd(v) for k, v in h["noise"].items()})
    if source.startswith(("sub:", "nf_cone:")):
        m.meta["trim"] = p.trim.get(source.split(":", 1)[1], 0.0)
    elif source in ("sum",) or source.startswith("chk:"):
        m.meta["trims"] = dict(p.trim)
    for o in p.measurements:
        if not o.excluded and o.source == source and o.pos == pid:
            o.excluded = True
    p.measurements.append(m)
    return m


def stamp():
    return time.strftime("%d.%m %H:%M")
