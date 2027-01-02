"""Built-in measurement: sweep, deconvolution, timing reference, microphone calibration.

Only mathematics here (numpy). Work with the sound card is in audio_io.py.

One measurement (a single playback/recording stream):
    [silence] [reference chirp on the reference channel] [pause] [sweep on the sub channel] ... [tail]
The reference chirp (high frequencies, through the center speaker) gives the arrival time of the reference.
The response of the sub is counted from it, just like the "acoustic timing reference" in REW.
This makes the delays of different measurements comparable even if the latency of the sound card changes
between runs.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field, asdict

import numpy as np

from .rew_io import Measurement, _read_text


@dataclass
class SweepSettings:
    fs: int = 48000
    f1: float = 10.0
    f2: float = 200.0
    length_s: float = 8.0
    level_dbfs: float = -12.0
    fft_len: int = 262144         # 256k at 48 kHz: a resolution of 0.18 Hz
    pre_s: float = 0.5            # silence at the beginning (to estimate the noise)
    lead_s: float = 2.5           # a tone before the measurement: wakes the receiver and the subs, and shows that the path plays from the start; 0: none
    tail_s: float = 3.0           # tail after the sweep (reverberation of the room)
    ref_mode: str = "acoustic"    # 'acoustic' | 'none'
    ref_f1: float = 500.0
    ref_f2: float = 8000.0
    ref_len_s: float = 0.5
    ref_level_dbfs: float = -18.0
    ir_left_ms: float = 100.0     # window of the impulse response before the peak
    ir_right_ms: float = 2500.0   # window of the impulse response after the peak
    noise_s: float = 3.0          # length of the background noise measurement
    mic_correction_db: float = 0.0  # correction of the microphone level (Windows recording volume below 100 %, calibration with a meter)
    spl_manual: bool = False      # the level is calibrated with a meter, without a Sens Factor


MAX_LEVEL_DBFS = -3.0             # hard limit of the output level


def clamp_level(db):
    return float(min(db, MAX_LEVEL_DBFS))


# ---------------------------------------------------------------- signals
def log_sweep(fs, f1, f2, T, level_dbfs, fade_ms=50.0):
    """Exponential sweep (Farina) with a smooth start and end."""
    n = int(round(T * fs))
    t = np.arange(n) / fs
    L = T / np.log(f2 / f1)
    x = np.sin(2 * np.pi * f1 * L * (np.exp(t / L) - 1))
    nf = max(1, int(fade_ms / 1000 * fs))
    w = np.ones(n)
    w[:nf] = 0.5 - 0.5 * np.cos(np.pi * np.arange(nf) / nf)
    w[-nf:] = w[:nf][::-1]
    return (x * w * 10 ** (clamp_level(level_dbfs) / 20)).astype(np.float64)


def band_noise(fs, T, f1, f2, level_dbfs, seed=0):
    """Pink noise in the band f1..f2 (to check the level)."""
    n = int(T * fs)
    rng = np.random.default_rng(seed)
    X = np.fft.rfft(rng.standard_normal(n))
    f = np.fft.rfftfreq(n, 1 / fs)
    g = np.where((f >= f1) & (f <= f2), 1 / np.sqrt(np.maximum(f, 1)), 0)
    x = np.fft.irfft(X * g, n)
    x /= np.max(np.abs(x)) + 1e-12
    nf = int(0.05 * fs)
    x[:nf] *= np.linspace(0, 1, nf); x[-nf:] *= np.linspace(1, 0, nf)
    return x * 10 ** (clamp_level(level_dbfs) / 20)


@dataclass
class Segment:
    kind: str           # 'lead' | 'ref' | 'sweep'
    channel: int        # output channel (from 0)
    start: int          # first sample in the stream
    signal: np.ndarray = field(repr=False)
    tag: str = ""       # id of a sub or another label


@dataclass
class Plan:
    fs: int
    n_out: int
    total: int
    segments: list

    def stimulus(self) -> np.ndarray:
        y = np.zeros((self.total, self.n_out), np.float32)
        for s in self.segments:
            y[s.start:s.start + len(s.signal), s.channel] += s.signal.astype(np.float32)
        return y


def lead_freq(st):
    return float(np.clip(np.sqrt(st.f1 * st.f2), 30.0, 60.0))


def heard_after(rec, seg, st, gain, lat):
    """How late the lead tone was heard, s: 0 = from its start, inf = the path was silent all along. None: it cannot be told (too much noise).
    gain: how loud the path is at this frequency according to the sweep."""
    fs = st.fs; n = int(0.15 * fs); z = rec * np.exp(-2j * np.pi * lead_freq(st) * np.arange(len(rec)) / fs)
    c = np.concatenate([[0], np.cumsum(z)]); env = 2 * np.abs(c[n:] - c[:-n]) / n         # env[i]: mean over n samples from i
    want = gain * 10 ** (clamp_level(st.level_dbfs) / 20); noise = float(np.max(env[:max(1, int(st.pre_s * fs) - n)]))
    if want < 5 * noise:
        return None
    a = seg.start + int(lat * fs); b = min(len(env), a + len(seg.signal) - n); hit = np.nonzero(env[a:b] > 0.5 * want)[0]
    return float(hit[0]) / fs if len(hit) else np.inf


def build_plan(st: SweepSettings, n_out: int, sweep_channels: list[tuple[int, str]], ref_channel: int | None) -> Plan:
    """sweep_channels: a list of (channel, label), several sweeps in a row in one stream."""
    fs = st.fs
    pos = int(st.pre_s * fs)
    segs = []
    if st.lead_s > 0 and sweep_channels:
        n = int(max(1.0, st.lead_s) * fs); k = int(0.2 * fs); w = np.ones(n); w[:k] = 0.5 - 0.5 * np.cos(np.pi * np.arange(k) / k); w[-k:] = w[:k][::-1]
        x = w * np.sin(2 * np.pi * lead_freq(st) * np.arange(n) / fs) * 10 ** (clamp_level(st.level_dbfs) / 20)
        for ch in dict(sweep_channels):
            segs.append(Segment("lead", ch, pos, x, "lead"))
        pos += n + fs
    if st.ref_mode == "acoustic" and ref_channel is not None:
        r = log_sweep(fs, st.ref_f1, st.ref_f2, st.ref_len_s, st.ref_level_dbfs, fade_ms=10)
        segs.append(Segment("ref", ref_channel, pos, r, "ref"))
        pos += len(r) + int(0.5 * fs)
    sw = log_sweep(fs, st.f1, st.f2, st.length_s, st.level_dbfs)
    for ch, tag in sweep_channels:
        segs.append(Segment("sweep", ch, pos, sw, tag))
        pos += len(sw) + int(st.tail_s * fs)
    pos += int(0.5 * fs)
    for s in segs:
        if s.channel >= n_out:
            raise ValueError(f"канал {s.channel + 1} больше числа выходных каналов ({n_out})")
    return Plan(fs, n_out, pos, segs)


# ---------------------------------------------------------------- deconvolution
def _deconv(rec, seg: Segment, n_fft, f_lo, f_hi, fs):
    """Impulse response: sample 0 = the start of the segment in the stream."""
    y = np.zeros(n_fft)
    chunk = rec[seg.start:seg.start + n_fft]
    y[:len(chunk)] = chunk
    X = np.fft.rfft(seg.signal, n_fft)
    Y = np.fft.rfft(y)
    f = np.fft.rfftfreq(n_fft, 1 / fs)
    band = (f >= f_lo) & (f <= f_hi)
    eps = 1e-6 * np.max(np.abs(X)) ** 2
    H = np.zeros_like(Y)
    H[band] = Y[band] * np.conj(X[band]) / (np.abs(X[band]) ** 2 + eps)
    return f, H


def _peak_time(f, H, fs, n_fft):
    """Time of the impulse peak (s) with subsample precision."""
    ir = np.fft.irfft(H, n_fft)
    k = int(np.argmax(np.abs(ir)))
    if 0 < k < n_fft - 1:
        a, b, c = np.abs(ir[k - 1:k + 2])
        den = a - 2 * b + c
        k = k + (0.5 * (a - c) / den if den else 0.0)
    return k / fs, float(np.max(np.abs(ir)))


def _window(f, H, n_fft, fs, t0, left_ms, right_ms):
    """Window around the moment t0 (s): half-Hann on the left and on the right."""
    ir = np.fft.irfft(H, n_fft)
    k0 = int(round(t0 * fs))
    L, R = int(left_ms / 1000 * fs), int(right_ms / 1000 * fs)
    w = np.zeros(n_fft)
    idx = (np.arange(k0 - L, k0 + R)) % n_fft
    ramp_l = max(1, L // 2); ramp_r = max(1, R // 4)
    ww = np.ones(L + R)
    ww[:ramp_l] = 0.5 - 0.5 * np.cos(np.pi * np.arange(ramp_l) / ramp_l)
    ww[-ramp_r:] = 0.5 + 0.5 * np.cos(np.pi * np.arange(ramp_r) / ramp_r)
    w[idx] = ww
    return np.fft.rfft(ir * w)


def out_grid(f_lo=5.0, f_hi=1000.0, per_oct=192):
    n = int(np.ceil(np.log2(f_hi / f_lo) * per_oct)) + 1
    return f_lo * 2 ** (np.arange(n) / per_oct)


@dataclass
class Result:
    measurements: dict           # tag -> (freq, H complex)
    ref_time_s: float | None
    peak_dbfs: float             # peak of the recording
    noise_dbfs: float            # noise level in the initial silence
    snr_db: float
    notes: list
    lat: dict = field(default_factory=dict)     # tag -> arrival delay of the sweep, s
    late_s: float | None = None                 # how late the lead tone was heard (heard_after)
    ref_db: float | None = None                 # how loud the reference chirp came, dB: the same position must give the same number
    harm: dict | None = None                    # harmonics from the sweep (harmonics.track), dB SPL or dBFS


def dec_len(st: SweepSettings):
    """FFT length for deconvolution: the whole sweep and tail (not less than the FFT setting)."""
    need = int((st.length_s + st.tail_s + 1.0) * st.fs)
    return max(st.fft_len, 1 << int(np.ceil(np.log2(need))))


def analyze(rec: np.ndarray, plan: Plan, st: SweepSettings, cal=None) -> Result:
    rec = np.asarray(rec, float).reshape(-1)
    fs, n_fft = plan.fs, dec_len(st)
    notes = []
    peak = 20 * np.log10(np.max(np.abs(rec)) + 1e-12)
    pre = rec[:max(1, int(st.pre_s * fs * 0.9))]
    noise = 20 * np.log10(np.sqrt(np.mean(pre ** 2)) + 1e-12)
    if peak > -1.0:
        notes.append("перегруз входа: пик записи выше −1 dBFS — уменьшите уровень")
    t_ref = ref_db = None
    ref = [s for s in plan.segments if s.kind == "ref"]
    if ref:
        rn = min(n_fft, 1 << int(np.ceil(np.log2(len(ref[0].signal) + fs))))
        fr, Hr = _deconv(rec, ref[0], rn, st.ref_f1, st.ref_f2, fs)
        t_ref, amp = _peak_time(fr, Hr, fs, rn)
        # a chirp that was heard gives one sharp peak; noise gives many equal ones, the highest is about 5 times their rms
        sharp = amp / (np.sqrt(np.mean(np.fft.irfft(Hr, rn) ** 2)) + 1e-20)
        if t_ref > 0.5 * rn / fs or sharp < 12:
            notes.append("опорный сигнал не найден — проверьте канал опоры")
            t_ref = None
        else:
            ref_db = float(20 * np.log10(amp + 1e-12))
    fo = out_grid()
    out = {}; lat = {}; late = None; lead = next((s for s in plan.segments if s.kind == "lead"), None)
    sig_rms = []
    for s in [s for s in plan.segments if s.kind == "sweep"]:
        f, H = _deconv(rec, s, n_fft, st.f1 * 0.9, st.f2 * 1.1, fs)
        tp, _ = _peak_time(f, H, fs, n_fft)
        lat[s.tag] = tp
        Hw = _window(f, H, n_fft, fs, tp, st.ir_left_ms, st.ir_right_ms)
        if lead is not None and late is None:
            late = heard_after(rec, lead, st, float(np.interp(lead_freq(st), f, np.abs(Hw))), tp)
        if t_ref is not None:
            # Both impulse responses are counted from the start of their segments in one stream, the latency is common.
            # Subtract the arrival time of the reference: 0 = arrival of the reference (like the acoustic reference in REW).
            Hw = Hw * np.exp(1j * 2 * np.pi * f * t_ref)
        seg_rec = rec[s.start:s.start + len(s.signal)]
        sig_rms.append(20 * np.log10(np.sqrt(np.mean(seg_rec ** 2)) + 1e-12))
        keep = (f > 0)
        Hi = np.interp(fo, f[keep], Hw[keep].real) + 1j * np.interp(fo, f[keep], Hw[keep].imag)
        if cal is not None:
            Hi = Hi / cal.response(fo)
        out[s.tag] = (fo, Hi)
    snr = (min(sig_rms) - noise) if sig_rms else 0.0
    if sig_rms and snr < 25:
        notes.append(f"низкий запас над шумом ({snr:.0f} дБ) — увеличьте уровень или уберите шум")
    return Result(out, t_ref, float(peak), float(noise), float(snr), notes, lat, late, ref_db)


def spl_offset(st: SweepSettings, cal=None):
    """Offset that turns the response (output in dBFS → input in dBFS) into dB SPL at the level of the sweep.
    The UMIK Sens Factor is the input level in dBFS (a full-scale sine = −3.01 dBFS) at 94 dB SPL
    and a Windows recording volume of 100 %. Without it the level stays relative (dBFS).
    Returns (offset, has_SPL)."""
    base = st.level_dbfs - 3.01 + st.mic_correction_db
    if cal is not None and cal.sens is not None:
        return base - cal.sens + 94.0, True
    if st.spl_manual:
        return base + 94.0, True
    return base, False


def noise_spectrum(rec: np.ndarray, st: SweepSettings, cal=None):
    """Room noise in the same units as the sweep response (noise divided by the spectrum of the sweep).
    Comparing it with a sub measurement then gives the real signal to noise after deconvolution."""
    fs, n_fft = st.fs, dec_len(st)
    sw = log_sweep(fs, st.f1, st.f2, st.length_s, st.level_dbfs)
    y = np.zeros(n_fft); r = np.asarray(rec, float).reshape(-1)[:n_fft]; y[:len(r)] = r
    # a short noise recording: scale its power to the full length of the deconvolution window
    # in a real measurement the sweep + the tail + ~2 s are recorded after the sweep starts, and that much noise gets into the response
    l_eff = min(n_fft, int((st.length_s + st.tail_s + 2.0) * fs))
    full = np.sqrt(l_eff / max(len(r), 1))
    X = np.fft.rfft(sw, n_fft); N = np.fft.rfft(y)
    f = np.fft.rfftfreq(n_fft, 1 / fs)
    band = (f >= st.f1) & (f <= st.f2)
    H = np.full(len(f), 1e-9 + 0j)
    H[band] = N[band] / (np.abs(X[band]) + 1e-12)
    # noise without the impulse window: account for the window (left+right) cutting the noise in time
    keep_frac = (st.ir_left_ms + st.ir_right_ms) / 1000 / (n_fft / fs)
    H *= np.sqrt(max(keep_frac, 1e-3)) * full
    fo = out_grid()
    mag = np.sqrt(np.interp(fo, f, np.abs(H) ** 2))
    Hc = mag.astype(complex)
    if cal is not None:
        Hc = Hc / np.abs(cal.response(fo))
    return fo, Hc


# ---------------------------------------------------------------- calibration
class Calibration:
    """Calibration file of a UMIK-1/UMIK-2 (and any "frequency dB [phase]" file).
    A line like "Sens Factor =-1.23dB, SERNO: 7012345" is kept for reference."""

    def __init__(self, freq, db, phase=None, sens=None, name=""):
        self.freq, self.db, self.phase, self.sens, self.name = freq, db, phase, sens, name

    @staticmethod
    def load(path):
        txt = _read_text(path)
        fs, ds, ps, sens = [], [], [], None
        for line in txt.splitlines():
            m = re.search(r"Sens\s*Factor\s*=\s*([-+]?\d+(?:[.,]\d+)?)", line, re.I)
            if m:
                sens = float(m.group(1).replace(",", "."))
            s = line.strip().strip('"')
            if "." not in s and re.search(r"\d,\d", s) and re.search(r"[\s;]", s):       # "20,0 -0,5": the comma is decimal
                parts = re.split(r"[\s;]+", s.replace(",", "."))
            else:
                parts = re.split(r"[\s,;]+", s)
            try:
                vals = [float(x) for x in parts if x]
            except ValueError:
                continue
            if len(vals) >= 2 and vals[0] > 0:
                fs.append(vals[0]); ds.append(vals[1]); ps.append(vals[2] if len(vals) > 2 else 0.0)
        if len(fs) < 5:
            raise ValueError("в файле калибровки не найдено строк «частота дБ»")
        o = np.argsort(fs)
        f, d, p = np.array(fs)[o], np.array(ds)[o], np.array(ps)[o]
        return Calibration(f, d, p if np.any(p) else None, sens, path)

    def response(self, f):
        db = np.interp(f, self.freq, self.db)
        ph = np.interp(f, self.freq, self.phase) if self.phase is not None else 0.0
        return 10 ** (db / 20) * np.exp(1j * np.deg2rad(ph))


# ---------------------------------------------------------------- to Measurement
def to_measurement(mid, name, fo, H, st: SweepSettings, t_ref, extra=None) -> Measurement:
    meta = dict(origin="builtin", sweep_dbfs=st.level_dbfs, lead_s=st.lead_s, fs=st.fs, f1=st.f1, f2=st.f2,
                timing_ref="acoustic" if t_ref is not None else "none", has_phase=True,
                dated=time.strftime("%Y-%m-%d"), time=time.strftime("%H:%M"), units="dB rel. (dBFS in / dBFS out)")
    meta.update(extra or {})
    sel = (fo >= st.f1) & (fo <= st.f2)
    return Measurement(id=mid, filename=name, freq=fo[sel], H=H[sel], meta=meta, auto=False)


def settings_dict(st):
    return asdict(st)
