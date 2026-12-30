"""The rig: a sound card + (optionally) a miniDSP. Shared by built-in measurements and feedback.

If a miniDSP is not connected through minidsp-rs, everything that has to be done by hand
(load filters, switch a sub off, move the microphone) is requested through ask().
"""
from __future__ import annotations

import os
import time

import numpy as np

from . import device, measure as M
from .export import minidsp_text, summary_text
from .i18n import t2, tr
from .minidsp_cli import FS_DEVICE
from .optimizer import common_of, fold


class RigError(Exception):
    pass


class Rig:
    def __init__(self, project, card, st: M.SweepSettings, n_out: int, sub_channel: int, ref_channel,
                 cal=None, dsp=None, preset=1, ask=None, log=None, folder=None, write_subsonic=True,
                 status=None, routing=None, retry=None, outs=None, shared=None):
        self.shared = shared            # None: leave the miniDSP inputs alone; otherwise the inputs of the subs for the shared PEQ
        self.outs = outs                # sub -> output, when the program decides (Equalizer APO)
        self.p, self.card, self.st = project, card, st
        self.n_out, self.sub_channel, self.ref_channel = n_out, sub_channel, ref_channel
        self.cal, self.dsp, self.preset = cal, dsp, preset
        self.ask = ask or (lambda text: True)
        self.log = log or (lambda text: None)
        self.folder = folder
        self.write_subsonic = write_subsonic
        self.status = status or (lambda text, seconds=0.0: None)
        self.fs = FS_DEVICE            # rate of the biquads in files for manual upload
        self.routing = routing          # None: leave alone; otherwise output -> list of miniDSP inputs (from 0)
        self.retry = retry or (lambda text: False)
        self.spl, self.has_spl = M.spl_offset(st, cal)
        self.cur_pos = None
        self.cur_solo = "?"
        self.last = None

    # ---- miniDSP outputs
    def out_of(self, sid):
        if self.outs is not None:
            return self.outs[sid]
        s = self.p.sub(sid)
        txt = str(s.get("output", "")).strip().split()[-1] if s.get("output") else ""
        try:
            o = int(txt) - 1
        except ValueError:
            o = [x["id"] for x in self.p.subs].index(sid)
        return max(0, min(3, o))

    def clear(self, gains=None):
        """Sub outputs to neutral. gains: sub -> dB. None: keep the level matching, and if the program
        did not set it, leave the gain alone: it could have been set in the miniDSP itself."""
        g = gains
        if g is None:
            g = self.p.trim or {s["id"]: None for s in self.p.subs}
        self.status(f"Очистка выходов сабов, пресет {self.preset}")
        self._dsp(lambda: self.dsp.clear(self.preset, {self.out_of(s["id"]): g.get(s["id"], 0.0) for s in self.p.subs}, shared=self.shared),
                  "очистка пресета")
        self.cur_solo = None

    def set_gains(self, gains):
        self.status(f"Запись уровней, пресет {self.preset}")
        self._dsp(lambda: self.dsp.gains(self.preset, {self.out_of(s["id"]): gains.get(s["id"], 0.0) for s in self.p.subs}),
                  "запись уровней")

    def upload(self, params, cons):
        params = self.p.with_trim(params)       # the level matching of the subs is added to the scenario gain
        items = [(self.out_of(s["id"]), p, c) for s, p, c in zip(self.p.subs, params, cons)]
        if self.dsp is not None:
            apo = getattr(self.dsp, "label", "") == "Equalizer APO"
            self.status(t2("Запись фильтров в Equalizer APO", "Writing filters to Equalizer APO") if apo else f"Загрузка фильтров в miniDSP, пресет {self.preset}")
            self._dsp(lambda: self.dsp.upload(self.preset, items, self.write_subsonic, routing=self.routing, shared=self.shared),
                      "загрузка фильтров")
            self.cur_solo = None
            self.log(t2("Фильтры записаны в Equalizer APO.", "Filters written to Equalizer APO.") if apo else f"Фильтры загружены в miniDSP, пресет {self.preset}.")
            return
        folder = self.folder
        dev = device.active(self.p.settings)
        if dev:
            txt = device.table(self.p.subs, params, cons, dev)
            self.log("Настройки для ввода:\n" + txt)
            if folder:
                with open(os.path.join(folder, "feedback_settings.txt"), "w", encoding="utf-8") as fh:
                    fh.write(txt + "\n")
            if not self.ask(f"Введите настройки в «{dev['name']}»:\n\n{txt}\n\nГотово?"):
                raise RigError("остановлено пользователем")
            self.cur_solo = "?"
            return
        if not folder:
            raise RigError("не задана папка для файлов фильтров")
        com = common_of(params) if self.shared is not None else None; raw = params if com else fold(params)
        if com:
            with open(os.path.join(folder, "feedback_Input.txt"), "w", encoding="utf-8") as fh:
                fh.write(minidsp_text(com, self.fs))
        for s, p, c in zip(self.p.subs, raw, cons):
            name = f"feedback_Output{self.out_of(s['id']) + 1}.txt"
            with open(os.path.join(folder, name), "w", encoding="utf-8") as fh:
                fh.write(minidsp_text(p, self.fs, c))
        scn = dict(name="feedback", mode="feedback", params=raw,
                   metrics=dict(base_flat=0, flat=0, base_stsv=0, stsv=0, base_eff=0, eff=0))
        with open(os.path.join(folder, "feedback_settings.txt"), "w", encoding="utf-8") as fh:
            fh.write(summary_text(scn, self.p.subs, cons, self.fs))
        if not self.ask(f"Загрузите в miniDSP (пресет {self.preset}) файлы из папки\n{folder}:\n"
                        "feedback_Output*.txt" + (", feedback_Input.txt на вход сабов" if com else "") + " и задержки/полярность из feedback_settings.txt.\nГотово?"):
            raise RigError("остановлено пользователем")
        self.cur_solo = "?"

    def _dsp(self, fn, what):
        """A command to the device. One retry is already made inside; if it fails again, we ask "Retry?"
        and go on from the same step."""
        from .minidsp_cli import MiniDSPError
        apo = getattr(self.dsp, "label", "") == "Equalizer APO"
        while True:
            try:
                return fn()
            except MiniDSPError as e:
                self.log(tr(str(e)) if apo else f"miniDSP: сбой ({what}) — {e}")
                if not self.retry(t2(f"{e}\n\nПовторить с того же места?", f"{tr(str(e))}\n\nTry again from the same step?") if apo else
                                  f"miniDSP не принял команду ({what}) и после повторной попытки.\n\n{e}\n\n"
                                  "Проверьте USB и что программа miniDSP закрыта. Повторить с того же места?"):
                    raise RigError(t2("остановлено: Equalizer APO не принял настройки", "stopped: Equalizer APO did not take the settings") if apo else f"остановлено: miniDSP не принял команду ({what})") from e
                self.log(f"Повтор: {what}")

    def solo(self, sid):
        if sid == self.cur_solo:
            return
        others = [self.out_of(s["id"]) for s in self.p.subs if s["id"] != sid]
        if self.dsp is not None:
            self.status("Включение всех сабов" if sid is None else f"Выключение всех сабов, кроме «{self.p.sub(sid)['name']}»")
            self.cur_solo = "partial"
            if sid is None:
                self._dsp(lambda: self.dsp.mute(self.preset, [], [self.out_of(s["id"]) for s in self.p.subs]),
                          "включение сабов")
            else:
                self._dsp(lambda: self.dsp.mute(self.preset, others, [self.out_of(sid)]), "выключение лишних сабов")
        else:
            if sid is None:
                text = "Включите все сабы."
            else:
                text = f"Оставьте включённым только «{self.p.sub(sid)['name']}», остальные сабы выключите."
            if not self.ask(text):
                raise RigError("остановлено пользователем")
        self.cur_solo = sid

    def silence(self):
        """Mute all subs: speakers are being measured. release() switches them back on."""
        if self.dsp is not None:
            self.status(t2("Выключение всех сабов", "Muting all subs")); self.cur_solo = "partial"
            self._dsp(lambda: self.dsp.mute(self.preset, [self.out_of(s["id"]) for s in self.p.subs], []), t2("выключение сабов", "muting the subs"))
        elif self.cur_solo != "silent":
            if not self.ask(t2("Выключите все сабы.", "Switch all subs off.")):
                raise RigError("остановлено пользователем")
            self.cur_solo = "silent"

    def measure_speaker(self, ch, name, drop_db=10.0):
        """A full-range sweep on a speaker: the exact arrival time is needed. → (f, H, arrival relative to the reference in ms or None)."""
        from dataclasses import replace
        st = replace(self.st, f1=20.0, f2=min(20000.0, 0.45 * self.st.fs), level_dbfs=self.st.level_dbfs - drop_db)
        plan = M.build_plan(st, self.n_out, [(ch, "spk")], self.ref_channel)
        self.status(t2("Замер: ", "Measuring: ") + name, plan.total / st.fs + 1.5)
        rec = self._play(plan.stimulus(), st.fs)
        self.status("Расчёт отклика", 0.0); r = M.analyze(rec, plan, st, self.cal); self.last = r
        for n in r.notes:
            self.log("· " + n)
        bad = [n for n in r.notes if "перегруз" in n or "опорный" in n]
        if bad:
            raise RigError("; ".join(bad))
        fo, H = r.measurements["spk"]; off, _ = M.spl_offset(st, self.cal)
        return fo, H * 10 ** (off / 20), None if r.ref_time_s is None else (r.lat["spk"] - r.ref_time_s) * 1000, st

    def release(self):
        """Switch all subs back on (after a single measurement, a stop or an error)."""
        if self.dsp is None or self.cur_solo in (None, "?", "silent"):
            return
        try:
            self.solo(None)
        except Exception as e:      # noqa: BLE001 — the original error is not hidden, but we warn
            self.log(f"Внимание: не удалось включить сабы обратно ({e}). Проверьте mute на выходах miniDSP.")

    def move_to(self, pid):
        if pid != self.cur_pos:
            pos = self.p.pos(pid)
            if not self.ask(f"Поставьте микрофон в точку «{pos['name'] if pos else pid}»."):
                return False
            self.cur_pos = pid
        return True

    # ---- measurements
    def _play(self, stim, fs, **k):
        """Play and record, but not before the DSP is back after a reset."""
        left = getattr(self.dsp, "wait_left", lambda: 0.0)
        if left() > 0:
            self.status(t2("Ждём, пока miniDSP заиграет после записи", "Waiting for the miniDSP to play again after a write"), left())
            while left() > 0:
                ev = getattr(self.card, "_abort", None)
                if ev is not None and ev.is_set():
                    raise RigError("остановлено пользователем")
                time.sleep(0.05)
        return self.card.playrec(stim, fs, **k)

    def measure(self, pid, label):
        plan = M.build_plan(self.st, self.n_out, [(self.sub_channel, str(label))], self.ref_channel)
        who = "все вместе" if label == "sum" else (self.p.sub(label)["name"] if self.p.sub(label) else str(label))
        pos = self.p.pos(pid)
        self.status(f"Замер: {who}" + (f", точка {pos['name']}" if pos else ""), plan.total / self.st.fs + 1.5)
        for k in range(2):
            rec = self._play(plan.stimulus(), self.st.fs)
            self.status("Расчёт отклика", 0.0)
            r = M.analyze(rec, plan, self.st, self.cal)
            if r.late_s is None or r.late_s < np.inf:
                break
            if k == 0:                      # now the path is awake
                self.log(t2("Начальный тон не прозвучал: саб, miniDSP или ресивер проснулись позже. Повторяю замер.", "The wake-up tone was not heard: the sub, the miniDSP or the receiver woke up later. Measuring again."))
            else:
                raise RigError(t2("начальный тон опять не прозвучал, начало свипа могло пропасть. Включите сабы постоянно (не Auto) и увеличьте «Тон перед замером» в «Оборудовании»", "the wake-up tone was not heard again, so the start of the sweep may be missing. Switch the subs to On instead of Auto and make “Tone before measuring” on Hardware longer"))
        if r.late_s:
            if r.late_s > 0.7:
                self.log(t2(f"· звук появился через {r.late_s:.1f} с после начала тона; свип не пострадал", f"· the sound came {r.late_s:.1f} s after the tone started; the sweep is not affected"))
        self.last = r
        if label != "sum":
            r.harm = self._harmonics(rec, plan, str(label), r)
        for n in r.notes:
            self.log("· " + n)
        bad = [n for n in r.notes if "перегруз" in n or "опорный" in n]
        if bad:
            raise RigError("; ".join(bad))
        fo, H = r.measurements[str(label)]
        return fo, H * 10 ** (self.spl / 20)      # in dB SPL (or dBFS without level calibration)

    def _harmonics(self, rec, plan, tag, r):
        """Harmonics of the same sweep, in the same units as the measurement."""
        from . import harmonics as HM
        try:
            seg = next(s for s in plan.segments if s.kind == "sweep" and s.tag == tag)
            h = HM.track(rec, seg.start + int(round(r.lat.get(tag, 0.0) * self.st.fs)), self.st)
        except Exception:      # noqa: BLE001 — the measurement matters more than this extra
            return None
        k0 = self.spl - self.st.level_dbfs + 3.01
        fix = lambda f: k0 - (np.interp(f, self.cal.freq, self.cal.db) if self.cal is not None else 0.0)
        return dict(f=h["f"], L={k: v + fix(k * h["f"]) for k, v in h["L"].items()}, noise={k: v + fix(k * h["f"]) for k, v in h["noise"].items()})

    def measure_tone(self, freq, level_dbfs, seconds=3.0):
        """A pure tone on a sub: → harmonics.tone in the units of the measurement."""
        from . import harmonics as HM
        fs = self.st.fs; n = int((seconds + 1.0) * fs); t = np.arange(n) / fs; f = round(freq * seconds) / seconds
        x = np.sin(2 * np.pi * f * t) * 10 ** (M.clamp_level(level_dbfs) / 20); k = int(0.25 * fs)
        x[:k] *= 0.5 - 0.5 * np.cos(np.pi * np.arange(k) / k); x[-k:] *= 0.5 + 0.5 * np.cos(np.pi * np.arange(k) / k)
        stim = np.zeros((n, self.n_out), np.float32); stim[:, self.sub_channel] = x
        self.status(f"Тон {f:.0f} Гц", seconds + 2.0)
        rec = np.asarray(self._play(stim, fs, extra_s=0.5), float)
        if np.max(np.abs(rec)) > 0.985:
            raise RigError("перегруз входа: убавьте уровень")
        a = int(0.75 * fs); r = HM.tone(rec[a:a + int((seconds - 0.4) * fs)], fs, f)
        k0 = self.spl - self.st.level_dbfs + 3.01
        fix = lambda q: k0 - (np.interp(q, self.cal.freq, self.cal.db) if self.cal is not None else 0.0)
        r.update(f0=f, L=r["L"] + fix(np.maximum(r["f"], 1.0)), peaks={k: v + float(fix(k * f)) for k, v in r["peaks"].items()}, noise=r["noise"] + float(fix(3 * f)))
        return r

    def measure_noise(self):
        n = int(max(1.0, self.st.noise_s) * self.st.fs)
        self.status("Замер фонового шума", n / self.st.fs + 1.5)
        rec = self._play(np.zeros((n, self.n_out), np.float32), self.st.fs, extra_s=0.5)
        fo, H = M.noise_spectrum(np.asarray(rec)[int(0.2 * self.st.fs):], self.st, self.cal)
        return fo, H * 10 ** (self.spl / 20)

    def measure_sequence(self, pid, include_sum=True, on_each=None):
        """All subs in turn (the others are muted through the miniDSP), then all together."""
        if self.dsp is None:
            raise RigError("последовательный замер работает только с автоматическим управлением miniDSP")
        self.cur_pos = pid
        out = []
        order = [s["id"] for s in self.p.subs] + (["sum"] if include_sum else [])
        for k, sid in enumerate(order):
            self.solo(None if sid == "sum" else sid)
            fo, H = self.measure(pid, sid)
            out.append((sid, fo, H, self.last))
            if on_each:
                on_each(k + 1, len(order), sid, fo, H, self.last)
        self.solo(None)
        return out

    def level_check(self, seconds=2.0):
        """Pink noise in the band and at the level of the sweep: input peak, level, noise, margin."""
        st = self.st
        x = M.band_noise(st.fs, seconds, max(st.f1, 15), st.f2, st.level_dbfs - 3)
        self.status("Проверка уровня", seconds + 2.0)
        pre = int(0.5 * st.fs)
        stim = np.zeros((len(x) + pre, self.n_out), np.float32)
        stim[pre:, self.sub_channel] = x
        rec = np.asarray(self._play(stim, st.fs), float)
        sig = rec[pre + int(0.3 * st.fs): pre + len(x)]
        nz = rec[:int(0.4 * st.fs)]
        peak = 20 * np.log10(np.max(np.abs(rec)) + 1e-12)
        lvl = 20 * np.log10(np.sqrt(np.mean(sig ** 2)) + 1e-12)
        noise = 20 * np.log10(np.sqrt(np.mean(nz ** 2)) + 1e-12)
        # level of the noise signal in SPL: rms dBFS − Sens + 94 (+ correction); None without calibration
        spl = None
        if self.cal is not None and self.cal.sens is not None:
            spl = float(lvl - self.cal.sens + 94.0 + st.mic_correction_db)
        elif st.spl_manual:
            spl = float(lvl + 94.0 + st.mic_correction_db)
        return dict(peak=float(peak), level=float(lvl), noise=float(noise), snr=float(lvl - noise), spl=spl)


class SimRig(Rig):
    """A rig on the simulator: the SimRoom room + SimMiniDSP. For tests and demonstration."""

    def __init__(self, project, room, sim_dsp, st, sub_channel=3, ref_channel=2, n_out=8):
        super().__init__(project, room, st, n_out, sub_channel, ref_channel, dsp=sim_dsp)
        room.dsp = sim_dsp
