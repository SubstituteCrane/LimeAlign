"""SPL meter: sound level in real time from the samples of the microphone.

Weighting A, C and Z by IEC 61672, time constants Fast (125 ms) and Slow (1 s), Leq, maximum, minimum, peak.
The weighting and the microphone curve are applied with one minimum-phase filter, block by block.
The absolute level comes from one number, offset: dB SPL = dBFS (rms) + offset. It is found with an external sound level meter."""
from __future__ import annotations

import collections
import math

import numpy as np

WEIGHTS = ("A", "C", "Z")
TAUS = {"F": 0.125, "S": 1.0}
STEP = 0.05                                     # step of the readings, s
SUB = 10                                        # substeps for exponential averaging


def weight_db(kind, f):
    """Weighting curve, dB (0 dB at 1 kHz)."""
    f2 = np.maximum(np.asarray(f, float), 1e-3) ** 2
    if kind == "Z":
        return np.zeros_like(f2)
    c = 12194.0 ** 2 * f2 / ((f2 + 20.6 ** 2) * (f2 + 12194.0 ** 2))
    if kind == "C":
        return 20 * np.log10(c) + 0.06
    return 20 * np.log10(c * f2 / np.sqrt((f2 + 107.7 ** 2) * (f2 + 737.9 ** 2))) + 2.0


def _fir(db_at, fs, taps):
    """Minimum-phase filter with a given magnitude response."""
    n = 1 << 17
    f = np.fft.rfftfreq(n, 1 / fs)
    db = np.maximum(db_at(np.maximum(f, 0.5)), -140.0)
    mag = np.log(10 ** (db / 20))
    c = np.fft.irfft(mag, n)                    # cepstrum: fold into the causal part
    c[1:n // 2] *= 2; c[n // 2 + 1:] = 0
    h = np.fft.irfft(np.exp(np.fft.rfft(c)), n)[:taps]
    k = taps // 4
    h[-k:] *= 0.5 * (1 + np.cos(np.pi * np.arange(1, k + 1) / k))
    return h


class SplEngine:
    def __init__(self, fs=48000, cal=None, offset=0.0):
        """cal: the microphone curve (an object with freq, db) or None."""
        self.fs, self.offset = int(fs), float(offset)
        self.hop = int(round(STEP * self.fs)); self.nfft = 1 << math.ceil(math.log2(0.65 * self.fs))
        taps = self.nfft - self.hop
        # outside the range of the file no correction is invented: the last value is held, but not more than 12 dB
        corr = (lambda f: -np.clip(np.interp(f, cal.freq, cal.db), -12, 12)) if cal is not None else (lambda f: 0.0 * f)
        sub = lambda f: -10 * np.log10(1 + (5.0 / f) ** 8)      # below 5 Hz it is not sound but a draught and a constant offset
        self.W = np.array([np.fft.rfft(_fir(lambda f, k=k: weight_db(k, f) + corr(f) + sub(f), self.fs, taps), self.nfft) for k in WEIGHTS])
        self.f = np.fft.rfftfreq(self.nfft, 1 / self.fs)
        self.win = np.hanning(self.nfft); self.wn = 2 / (self.nfft * np.sum(self.win ** 2))
        self.corr = 10 ** (corr(np.maximum(self.f, 1.0)) / 10)
        lo = 10.0; self.bands = lo * 2 ** (np.arange(int(12 * math.log2(min(20000, self.fs / 2.2) / lo)) + 1) / 12)
        self.edges = np.concatenate([self.bands / 2 ** (1 / 24), self.bands[-1:] * 2 ** (1 / 24)])
        self.buf = np.zeros(self.nfft); self.pend = np.zeros(0)
        self.a = np.array([1 - math.exp(-STEP / SUB / x) for x in TAUS.values()])
        self.spec = None; self.hist = collections.deque(maxlen=int(120 / STEP)); self.t = 0.0; self.clip_t = -9.0
        self.e = np.zeros((3, 2)); self.reset()

    def reset(self):
        """Reset Leq, maximum, minimum and peak."""
        self.sum = np.zeros(3); self.n = 0; self.mx = np.full((3, 2), 1e-20); self.mn = np.full((3, 2), np.inf); self.pk = np.zeros(3); self.t0 = self.t

    def push(self, x):
        """Add samples; computes as many whole steps as have come together."""
        self.pend = np.concatenate([self.pend, np.asarray(x, float).reshape(-1)])
        n = len(self.pend) // self.hop
        for i in range(n):
            self._step(self.pend[i * self.hop:(i + 1) * self.hop], i == n - 1)
        self.pend = self.pend[n * self.hop:]
        return n

    def _step(self, x, last):
        self.buf = np.concatenate([self.buf[self.hop:], x]); self.t += STEP
        if np.max(np.abs(x)) > 0.985:
            self.clip_t = self.t
        y = np.fft.irfft(np.fft.rfft(self.buf)[None] * self.W, self.nfft, axis=1)[:, -self.hop:]
        p = y ** 2; m = p[:, :self.hop // SUB * SUB].reshape(3, SUB, -1).mean(2)
        settled = self.t > 0.7                  # the filters are still settling during the first fractions of a second
        for k in range(SUB):
            self.e += (m[:, k:k + 1] - self.e) * self.a[None]
            if settled:
                self.mx = np.maximum(self.mx, self.e)
                if self.t - self.t0 > 0.7:
                    self.mn = np.minimum(self.mn, self.e)
        mean = p.mean(1)
        if settled:
            self.sum += mean; self.n += 1; self.pk = np.maximum(self.pk, np.abs(y).max(1))
        self.hist.append((self.t, mean, self.e.copy()))
        if last:
            P = np.abs(np.fft.rfft(self.buf * self.win)) ** 2 * self.wn * self.corr
            c = np.concatenate([[0], np.cumsum(P)]); df = self.f[1]
            b = np.diff(np.interp(self.edges / df + 0.5, np.arange(len(c)), c))
            self.spec = b if self.spec is None else self.spec + 0.25 * (b - self.spec)

    def _db(self, p):
        return 10 * math.log10(max(float(p), 1e-20)) + self.offset

    def read(self, w="C", tau="S"):
        """Readings: L, leq, max, min, peak, clip in dB with the calibration included; None while there is no data."""
        i, j = WEIGHTS.index(w), list(TAUS).index(tau)
        if self.n == 0:
            return None
        return dict(L=self._db(self.e[i, j]), leq=self._db(self.sum[i] / self.n), max=self._db(self.mx[i, j]),
                    min=self._db(self.mn[i, j]) if np.isfinite(self.mn[i, j]) else None, peak=self._db(self.pk[i] ** 2),
                    clip=self.t - self.clip_t < 2.0, seconds=self.t - self.t0)

    def history(self, w, tau, seconds=60):
        i, j = WEIGHTS.index(w), list(TAUS).index(tau)
        q = [(t - self.t, self._db(e[i, j])) for t, _m, e in self.hist if self.t - t <= seconds and t > 0.7]
        return np.array(q).T if q else np.zeros((2, 0))

    def spectrum(self):
        """Level in 1/12-octave bands, dB SPL (with the microphone correction, unweighted)."""
        if self.spec is None:
            return None
        return self.bands, 10 * np.log10(self.spec + 1e-20) + self.offset

    def calibrate(self, shown, w="C", seconds=3.0):
        """Fit the offset so that the mean level of the last seconds matches an external meter.
        → (new offset, spread of the level over that time). ValueError with a code if the conditions are not right."""
        i = WEIGHTS.index(w); q = [(m[i], e[i, 0]) for t, m, e in self.hist if self.t - t < seconds and t > 1.2]
        if len(q) < seconds / STEP * 0.95:
            raise ValueError("wait")
        if self.t - self.clip_t < seconds:
            raise ValueError("clip")
        raw = 10 * math.log10(float(np.mean([a for a, _ in q])) + 1e-20)
        fast = [10 * math.log10(b + 1e-20) for _, b in q]; swing = max(fast) - min(fast)
        if raw < -100:
            raise ValueError("silent")
        if swing > 6.0:
            raise ValueError("unsteady")
        self.offset = float(shown) - raw
        return self.offset, swing
