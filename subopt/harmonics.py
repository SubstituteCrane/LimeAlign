"""Harmonics of a sub: from an ordinary sweep (all frequencies at once) and from a pure tone (exact at one frequency).

Sweep: its phase is known at every moment. The recording is multiplied by a counter-oscillation with n times the phase,
and after narrow smoothing only the nth harmonic remains. The noise is measured the same way between the harmonics."""
from __future__ import annotations

import numpy as np

ORDERS = (1, 2, 3, 4, 5)


def _smooth(z, n):
    """Smoothing with a Hann window of n samples (through the FFT)."""
    m = 1 << int(np.ceil(np.log2(len(z) + n)))
    w = np.hanning(n); w /= w.sum()
    return np.fft.ifft(np.fft.fft(z, m) * np.fft.fft(w, m))[n // 2:n // 2 + len(z)]


MARGIN = 4.0          # a harmonic counts when it is this much above the noise, dB (after averaging)


def track(rec, start, st, points_oct=12, orders=ORDERS):
    """rec: the recording, start: the sample at which the beginning of the sweep REACHED the microphone (with the latency included).
    → dict(f, L: {order: level in dBFS rms}, noise: {order: noise at the frequency of this harmonic}). f is the frequency of the fundamental.

    One short window gives a noise value that jumps by 10 dB from point to point. So the energy is averaged while the sweep passes a sixth of an octave,
    and the noise is found the same way between the harmonics (orders 2.5 … 5.5), then carried to the order itself along a straight line."""
    fs, T, f1, f2 = st.fs, st.length_s, st.f1, st.f2
    n = int(round(T * fs)); K = T / np.log(f2 / f1)
    x = np.asarray(rec, float).reshape(-1)[max(0, start):max(0, start) + n]
    if len(x) < n:
        x = np.pad(x, (0, n - len(x)))
    # decimation: harmonics of a sub are not above 2 kHz, and it is 10–20 times faster
    top = max(orders) + 0.5; q = max(1, int(fs // max(2.6 * top * f2, 2000)))
    if q > 1:
        X = np.fft.rfft(x); fr = np.fft.rfftfreq(n, 1 / fs); lim = fs / q / 2 * 0.92
        X *= np.clip((lim - fr) / (0.08 * lim) + 1, 0, 1); x = np.fft.irfft(X, n)[::q]
    t = np.arange(len(x)) * q / fs; r = fs / q
    ph = 2 * np.pi * f1 * K * (np.exp(t / K) - 1)
    lo, hi = max(f1 * 1.25, 12.0), f2 / 1.1
    f = lo * 2 ** (np.arange(int(np.log2(hi / lo) * points_oct) + 1) / points_oct); ti = K * np.log(f / f1)
    # the window is longer at low frequencies: the next harmonic is only f away. A slow sweep allows a longer one, and less noise gets through
    slow = np.clip(T / 8.0, 1.0, 4.0) ** 0.5; bands = [(lo, 28.0, 0.34 * slow), (28.0, 60.0, 0.2 * slow), (60.0, 1e9, 0.12 * slow)]
    half = K * np.log(2) / 12

    def power(k):
        z = x * np.exp(-1j * k * ph); y = np.zeros(len(f))
        for a, b, w in bands:
            s = (f >= a) & (f < b)
            if s.any():
                c = np.concatenate([[0], np.cumsum(np.abs(_smooth(z, max(8, int(w * r)))) ** 2)])
                i0 = np.clip(((ti[s] - half) * r).astype(int), 0, len(x) - 2); i1 = np.clip(((ti[s] + half) * r).astype(int), i0 + 1, len(x)); y[s] = (c[i1] - c[i0]) / (i1 - i0)
        return 2 * y + 1e-18                       # rms of a sine: |z| = A/2
    P = {k: power(k) for k in orders}; between = np.array([k + 0.5 for k in range(2, max(orders) + 1)]); N = np.array([10 * np.log10(power(k)) for k in between])
    g = np.log2(between); a = ((g - g.mean())[:, None] * (N - N.mean(0))).sum(0) / ((g - g.mean()) ** 2).sum(); a = np.clip(a, -9.0, 3.0)
    sm = lambda v: np.convolve(np.pad(v, 2, mode="edge"), np.ones(5) / 5, "valid"); mid, a = sm(N.mean(0)), sm(a)        # room noise changes smoothly
    noise = {k: mid + a * (np.log2(max(k, 1.5)) - g.mean()) for k in orders}
    out = {}
    for k in orders:
        nk = 10 ** (noise[k] / 10); L = 10 * np.log10(np.maximum(P[k] - nk, 0.1 * nk)); L[f * k > 0.45 * r] = np.nan; out[k] = L     # the noise under the harmonic is taken away
    return dict(f=f, L=out, noise=noise)


def load(h):
    """Harmonics from the metadata of a measurement → (f, L, noise). Measurements made before beta 16 hold single values that jump: they are smoothed here."""
    arr = lambda a: np.array([np.nan if v is None else v for v in a], float); f = arr(h["f"]); L = {int(k): arr(v) for k, v in h["L"].items()}
    if isinstance(h["noise"], dict):
        return f, L, {int(k): arr(v) for k, v in h["noise"].items()}

    def sm(v):
        ok = np.isfinite(v); p = np.where(ok, 10 ** (np.nan_to_num(v) / 10), 0.0); w = np.ones(5); return np.convolve(p, w, "same") / np.maximum(np.convolve(ok.astype(float), w, "same"), 1.0)
    nz = sm(arr(h["noise"])); out = {}
    for k, v in L.items():
        y = 10 * np.log10(np.maximum(sm(v) - (nz if k > 1 else 0.0), 0.1 * nz + 1e-30)); y[~np.isfinite(v)] = np.nan; out[k] = y
    return f, out, {k: 10 * np.log10(nz + 1e-30) for k in L}


def heard(L, noise):
    """Is the harmonic above the noise at every frequency? Lone points do not count."""
    v = np.nan_to_num(np.asarray(L, float), nan=-300.0) > np.asarray(noise, float) + MARGIN
    if len(v) < 3:
        return v
    p = np.concatenate([[False], v, [False]]); return v & (p[:-2] | p[2:])


def total(L, noise):
    """THD over frequency: (value in %, True where it was measured; elsewhere the value is the limit it does not exceed)."""
    ks = [k for k in L if k > 1]; ok = {k: heard(L[k], noise[k]) for k in ks}; p1 = 10 ** (L[1] / 10); p = lambda v: 10 ** (np.nan_to_num(v, nan=-300.0) / 10)
    got = sum(np.where(ok[k], p(L[k]), 0.0) for k in ks); lim = sum(p(np.where(np.isfinite(L[k]), noise[k], np.nan)) for k in ks); m = np.any([ok[k] for k in ks], 0)
    return 100 * np.sqrt(np.where(m, got, lim) / p1), m


def plays(f, L1):
    """From which frequency the sub really plays: below it the tone is over 15 dB weaker than usual, and distortion in % means nothing."""
    s = (f >= 25) & (f <= 80); s = s if s.sum() > 3 else np.ones(len(f), bool); k = np.nonzero(L1 >= np.median(L1[s]) - 15)[0]
    return int(k[0]) if len(k) else 0


def tone(rec, fs, f0, orders=range(1, 9)):
    """Pure tone: spectrum (dBFS rms) and levels of the harmonics. → dict(f, L, peaks {order: level}, noise, thd)."""
    x = np.asarray(rec, float).reshape(-1); n = len(x)
    w = np.blackman(n) if n else np.ones(1); a = np.abs(np.fft.rfft(x * w)) * np.sqrt(2) / w.sum(); f = np.fft.rfftfreq(n, 1 / fs)
    L = 20 * np.log10(a + 1e-9); d = 4.0 / (n / fs); pk = {}
    for k in orders:
        s = np.abs(f - k * f0) <= d
        if s.any() and k * f0 < fs * 0.45:
            pk[k] = float(L[s].max())
    s = (f > 0.6 * f0) & (f < (max(pk) + 0.5) * f0)
    for k in pk:
        s &= np.abs(f - k * f0) > 2 * d
    noise = float(np.median(L[s])) + 5 if s.any() else -180.0
    return dict(f=f, L=L, peaks=pk, noise=noise, thd=thd({k: np.array([v]) for k, v in pk.items()}, np.array([noise]))[0])


def thd(L, noise=None):
    """THD, % of the fundamental; harmonics drowned in noise do not count."""
    s = 0.0
    for k, v in L.items():
        if k > 1:
            p = 10 ** (np.nan_to_num(v, nan=-300.0) / 10)
            if noise is not None:
                p = np.where(np.nan_to_num(v, nan=-300.0) > noise + 6, p, 0.0)
            s = s + p
    return 100 * np.sqrt(s / 10 ** (L[1] / 10))


def percent(db):
    """Level relative to the fundamental, dB → %."""
    return 100 * 10 ** (np.asarray(db, float) / 20)
