"""Sound card: playing the stimulus and recording the microphone.

The sounddevice module (PortAudio) is loaded only when access to the hardware is allowed.
It does not use the network and needs no administrator rights: Windows lets programs
open the microphone (Settings → Privacy → Microphone).

The room simulator is here too: it is used to check measurements and feedback without hardware.
"""
from __future__ import annotations

import threading
import time

import numpy as np

from .measure import MAX_LEVEL_DBFS
from .levels import METER


TAP = None      # a function (samples, rate): the SPL meter listens to the microphone during a sweep too


def _tap(x, fs):
    if TAP is not None:
        try:
            TAP(x, fs)
        except Exception:      # noqa: BLE001 — the readings must not disturb the recording
            pass


class AudioError(Exception):
    """facts: what was asked of the device and what it has. The window with the error explains them to the person."""

    def __init__(self, text, **facts):
        super().__init__(text); self.facts = facts


def _facts(sd, dev, out, channels, fs):
    """What the device that did not open is able to do. None for a number that cannot be found out."""
    f = dict(out=out, channels=int(channels), fs=int(fs), name="", has=None, rate=None)
    try:
        d = sd.query_devices(dev, "output" if out else "input"); f.update(name=d["name"], has=int(d["max_output_channels" if out else "max_input_channels"]), rate=int(d["default_samplerate"]))
    except Exception:              # noqa: BLE001 — there is no such device at all
        pass
    return f


def _sd():
    try:
        import sounddevice as sd       # noqa: PLC0415 — loaded only on demand
    except Exception as e:             # noqa: BLE001
        raise AudioError("не установлен модуль sounddevice (pip install sounddevice) "
                         f"или в системе нет PortAudio: {e}") from e
    return sd


def wasapi(sd, dev, exclusive=False, out=False):
    """Stream settings for WASAPI; None for the other audio APIs. Exclusive mode exists only here."""
    try:
        d = sd.query_devices(dev, "output" if out else "input"); is_w = "WASAPI" in sd.query_hostapis(d["hostapi"])["name"]
        if not is_w:
            return None
        return sd.WasapiSettings(exclusive=True) if exclusive else sd.WasapiSettings(auto_convert=True)      # shared mode: Windows adjusts the rate itself
    except Exception:              # noqa: BLE001 — an old PortAudio or not Windows
        return None


def label(d, devs):
    """Device name for the list. Windows shows one card several times, once for each audio API."""
    return f"{d['name']} · {d['api']}" if len({x["api"] for x in devs}) > 1 else d["name"]


def find(devs, text, need):
    """Device number from a line of the list; old settings keep the name without the audio API."""
    return next((d["index"] for d in devs if d[need] > 0 and label(d, devs) == text), next((d["index"] for d in devs if d[need] > 0 and d["name"] in (text, text.rsplit(" · ", 1)[0])), None))


EXCLUSIVE_FAIL = "монопольный режим не включился: устройство занято другой программой или не поддерживает эту частоту и число каналов"


class SoundCard:
    """Input and output may be different devices (a UMIK is a separate USB card).
    Two independent streams: they do not start at the same moment, but that does not matter,
    because time is counted from the acoustic reference inside the same recording."""

    name = "soundcard"

    def __init__(self, in_dev=None, out_dev=None, in_channel=0, n_out=2, exclusive=False, ask=None):
        self.exclusive, self.ask = exclusive, ask
        self.in_dev, self.out_dev, self.in_channel, self.n_out = in_dev, out_dev, in_channel, n_out
        self._abort = threading.Event()
        self.progress = 0.0

    @staticmethod
    def devices():
        sd = _sd()
        out = []
        try:
            apis = sd.query_hostapis()
            for i, d in enumerate(sd.query_devices()):
                out.append(dict(index=i, name=d["name"], api=apis[d["hostapi"]]["name"],
                                max_in=d["max_input_channels"], max_out=d["max_output_channels"],
                                sr=d["default_samplerate"]))
        except Exception as e:     # noqa: BLE001 — PortAudio could not ask the system
            raise AudioError(f"ошибка звуковой карты: {e}") from e
        return out

    def abort(self):
        self._abort.set()

    def playrec(self, stim: np.ndarray, fs: int, extra_s=1.5) -> np.ndarray:
        sd = _sd()
        stim = np.asarray(stim, np.float32)
        if stim.ndim == 1:
            stim = stim[:, None]
        peak = float(np.max(np.abs(stim))) if stim.size else 0.0
        if peak > 10 ** (MAX_LEVEL_DBFS / 20) + 1e-6:
            raise AudioError("уровень стимула выше допустимого предела")
        if stim.shape[1] != self.n_out:
            raise AudioError("число каналов стимула не совпадает с настройкой выхода")
        self._abort.clear()
        n_rec = len(stim) + int((extra_s + 0.3) * fs)
        rec = np.zeros(n_rec, np.float32)
        st = dict(i=0, o=0, err=None)
        ch = self.in_channel

        acc = dict(n=0, e=0.0, k=0.0)
        blk = max(1, int(0.05 * fs))

        def cb_in(indata, frames, _t, status):
            i = st["i"]; k = min(frames, n_rec - i)
            if k > 0:
                rec[i:i + k] = indata[:k, ch]
            _tap(indata[:, ch].copy(), fs)
            acc["e"] += float(np.sum(indata[:, ch].astype(np.float64) ** 2)); acc["n"] += frames; acc["k"] = max(acc["k"], float(np.abs(indata[:, ch]).max()) if frames else 0.0)
            if acc["n"] >= blk:
                METER.push(10 * np.log10(acc["e"] / acc["n"] + 1e-14), peak=20 * np.log10(acc["k"] + 1e-9)); acc.update(n=0, e=0.0, k=0.0)
            st["i"] = i + frames
            if status and status.input_overflow:
                st["err"] = "переполнение входного буфера (пропущены отсчёты)"

        def cb_out(outdata, frames, _t, status):
            o = st["o"]; k = max(0, min(frames, len(stim) - o))
            outdata[:k] = stim[o:o + k]
            outdata[k:] = 0
            st["o"] = o + frames
            self.progress = min(1.0, st["o"] / max(1, len(stim) + int(extra_s * fs)))
            if status and status.output_underflow:
                st["err"] = "недогрузка выходного буфера (щелчки в сигнале)"

        n_in = max(ch + 1, 1); xi, xo = wasapi(sd, self.in_dev, self.exclusive), wasapi(sd, self.out_dev, self.exclusive, True); started = False
        if self.exclusive and xi:                    # in exclusive mode a device opens only with its own number of channels
            n_in = max(n_in, int(sd.query_devices(self.in_dev, "input")["max_input_channels"]))
        try:
            with sd.InputStream(device=self.in_dev, channels=n_in, samplerate=fs, dtype="float32", callback=cb_in, extra_settings=xi):
                time.sleep(0.3)
                with sd.OutputStream(device=self.out_dev, channels=self.n_out, samplerate=fs, dtype="float32",
                                     callback=cb_out, extra_settings=xo):
                    started = True
                    while st["o"] < len(stim) + int(extra_s * fs):
                        if self._abort.is_set():
                            raise AudioError("замер остановлен")
                        time.sleep(0.05)
                while st["i"] < n_rec and not self._abort.is_set():
                    time.sleep(0.05)
        except AudioError:
            raise
        except Exception as e:          # noqa: BLE001 — PortAudio errors are shown to the user
            if self.exclusive and (xi or xo) and not started:
                if self.ask is not None and self.ask(f"{EXCLUSIVE_FAIL}.\n\nПродолжить в общем режиме? Звук пойдёт через микшер Windows, замеру это обычно не мешает."):
                    self.exclusive = False; return self.playrec(stim, fs, extra_s)
                raise AudioError(EXCLUSIVE_FAIL) from e
            out = "OutputStream" in str(e); raise AudioError(f"ошибка звуковой карты: {e}", **_facts(sd, self.out_dev if out else self.in_dev, out, self.n_out if out else n_in, fs)) from e
        self.progress = 1.0
        if st["err"]:
            raise AudioError(st["err"] + " — повторите замер, закройте другие аудиопрограммы")
        return rec[int(0.3 * fs):]      # drop the recording made before the output started (approximately)


class MicStream:
    """Continuous reading of the microphone for the SPL meter. Writes nothing to disk."""

    def __init__(self, dev=None, channel=0, fs=48000, exclusive=False):
        import collections
        self.q = collections.deque(maxlen=400); self.fs = fs; self.stream = None
        sd = _sd()

        def cb(indata, _n, _t, _s):
            self.q.append(indata[:, channel].copy())
        try:
            self.stream = sd.InputStream(device=dev, channels=channel + 1, samplerate=fs, dtype="float32", blocksize=int(fs * 0.02), callback=cb, extra_settings=wasapi(sd, dev, exclusive))
            self.stream.start()
        except Exception as e:      # noqa: BLE001
            raise AudioError(EXCLUSIVE_FAIL if exclusive else f"ошибка звуковой карты: {e}", **_facts(sd, dev, False, channel + 1, fs)) from e

    def read(self):
        out = []
        while self.q:
            out.append(self.q.popleft())
        return np.concatenate(out) if out else np.zeros(0, np.float32)

    def close(self):
        if self.stream is not None:
            try:
                self.stream.stop(); self.stream.close()
            except Exception:       # noqa: BLE001
                pass
            self.stream = None


class Generator:
    """A continuous signal on one channel: a tone, pink noise or a looping sweep. Level and frequency change smoothly, without clicks."""

    def __init__(self, out_dev, n_out, channel, fs=48000, sim=False, exclusive=False):
        self.fs, self.ch, self.n_out = fs, channel, n_out
        self.kind, self.freq, self.f1, self.f2, self.T = "tone", 40.0, 15.0, 120.0, 10.0
        self.level = -30.0; self.on = False                    # on=False: smooth silence, the stream keeps running
        self.g = 0.0; self.fc = None; self.ph = 0.0; self.pos = 0.0; self.rng = np.random.default_rng(); self.err = None; self.stream = None
        if sim:
            return
        sd = _sd()

        def cb(out, n, _t, _s):
            out[:] = 0
            out[:, self.ch] = self.block(n)
        try:
            self.stream = sd.OutputStream(device=out_dev, channels=n_out, samplerate=fs, dtype="float32", blocksize=1024, callback=cb, extra_settings=wasapi(sd, out_dev, exclusive, True))
            self.stream.start()
        except Exception as e:      # noqa: BLE001
            raise AudioError(EXCLUSIVE_FAIL if exclusive else f"ошибка звуковой карты: {e}", **_facts(sd, out_dev, True, n_out, fs)) from e

    def now(self):
        """The frequency playing now (for a tone and a sweep)."""
        return self.f1 * (self.f2 / self.f1) ** (self.pos / self.T) if self.kind == "sweep" else self.freq

    def block(self, n):
        t = np.arange(1, n + 1) / self.fs
        if self.kind == "noise":
            y = self._pink(n)
        else:
            if self.kind == "sweep":
                p = (self.pos + t) % self.T; f = self.f1 * (self.f2 / self.f1) ** (p / self.T); self.pos = float(p[-1])
                edge = np.clip(np.minimum(p, self.T - p) / 0.05, 0, 1)
            else:
                f1 = self.fc or self.freq; f = np.linspace(f1, self.freq, n); self.fc = self.freq; edge = 1.0
            ph = self.ph + 2 * np.pi * np.cumsum(f) / self.fs; self.ph = float(ph[-1] % (2 * np.pi)); y = np.sin(ph) * edge
        target = 10 ** (min(self.level, MAX_LEVEL_DBFS) / 20) if self.on else 0.0
        k = 1 - np.exp(-t / 0.06); g = self.g + (target - self.g) * k; self.g = float(g[-1])
        return (y * g).astype(np.float32)

    def _pink(self, n):
        if getattr(self, "_nb", None) is None or self._nk != (self.f1, self.f2):
            N = 1 << 19; f = np.fft.rfftfreq(N, 1 / self.fs); z = np.where((f >= self.f1) & (f <= self.f2), 1 / np.sqrt(np.maximum(f, 1)), 0)
            y = np.fft.irfft(np.fft.rfft(self.rng.standard_normal(N)) * z, N)      # an 11 s piece, looped without a seam
            self._nb = y / (np.max(np.abs(y)) + 1e-12); self._nk = (self.f1, self.f2); self._ni = 0
        i = (self._ni + np.arange(n)) % len(self._nb); self._ni = int(i[-1]) + 1
        return self._nb[i]

    def close(self):
        if self.stream is not None:
            self.on = False; time.sleep(0.35)
            try:
                self.stream.stop(); self.stream.close()
            except Exception:       # noqa: BLE001
                pass
            self.stream = None


# ---------------------------------------------------------------- simulator
class SimRoom:
    """A room "inside the computer": output channel → (miniDSP) → sub → microphone.
    routes: channel -> list of (H(f) function, miniDSP output or None)."""

    name = "sim"

    def __init__(self, fs=48000, latency_ms=37.0, ref_delay_ms=4.0, noise_dbfs=-85.0, n_out=8, seed=3):
        self.fs, self.latency, self.ref_delay, self.noise, self.n_out = fs, latency_ms, ref_delay_ms, noise_dbfs, n_out
        self.routes = {}
        self.dsp = None                # SimMiniDSP
        self.progress = 0.0
        self.rng = np.random.default_rng(seed)
        self.calls = 0

    def add_sub(self, channel, out_index, freq, H):
        self.routes.setdefault(channel, []).append(("sub", out_index, freq, H))

    def add_ref(self, channel):
        self.routes.setdefault(channel, []).append(("ref", None, None, None))

    def add_speaker(self, channel, freq, H):
        self.routes.setdefault(channel, []).append(("spk", None, freq, H))

    def abort(self):
        pass

    def playrec(self, stim, fs, extra_s=1.5):
        self.calls += 1
        stim = np.asarray(stim, float)
        n = len(stim) + int(extra_s * fs)
        N = 1 << int(np.ceil(np.log2(n + fs)))
        f = np.fft.rfftfreq(N, 1 / fs)
        Y = np.zeros(len(f), complex)
        # the latency of the card drifts a little from run to run; the reference compensates for it
        lat = (self.latency + self.rng.uniform(-3, 3)) / 1000
        for ch, routes in self.routes.items():
            X = np.fft.rfft(stim[:, ch], N)
            for kind, out_i, fr, H in routes:
                base = np.exp(-1j * 2 * np.pi * f * (lat + self.ref_delay / 1000))
                if kind == "ref":
                    G = base
                else:
                    G = np.interp(f, fr, H.real, left=0, right=0) + 1j * np.interp(f, fr, H.imag, left=0, right=0)
                    G = G * base
                    if self.dsp is not None and kind == "sub":
                        G = G * self.dsp.response(out_i, f)
                Y += X * G
        y = np.fft.irfft(Y, N)[:n]
        y += self.rng.standard_normal(n) * 10 ** (self.noise / 20)
        # level indicator: "play" the recording into the past as if it went in real time
        blk = int(0.05 * fs); nb = n // blk; now = time.time(); METER.cut(now - nb * 0.05 / 8)
        for b in range(0, nb, 2):
            seg = y[b * blk:(b + 1) * blk]
            METER.block(seg, now - (nb - b) * 0.05 / 8)
        _tap(y, fs)
        self.progress = 1.0
        return y.astype(np.float32)
