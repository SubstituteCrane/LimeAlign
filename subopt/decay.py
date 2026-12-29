"""Decay: how long the bass goes on after the signal stops.

Every frequency is cut out with a Gaussian window, and its level is followed as it falls in time. The time to fall by 60 dB (T60)
comes from the backward energy integral (Schroeder), with the slope from −5 to −25 dB. For subs this is the decay of single
room resonances, not the classic RT60 of a large hall."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from . import optimizer as O

SIGMA_T = 0.05                              # width of the window in time, s (±3.2 Hz in frequency)
SIGMA_F = 1 / (2 * np.pi * SIGMA_T)
EARLY_T = 0.08                              # the border between the hit and the tail for clarity C80
RESID_T = 0.2                               # the "remainder" is looked at after 200 ms
N_T = 2048


def cubic(x, X, Y):
    """Cubic interpolation (Lagrange, 4 points): linear interpolation damps the tail of the impulse response and makes the decay look shorter."""
    X = np.asarray(X, float); Y = np.asarray(Y); x = np.asarray(x, float)
    if len(X) < 4:
        return np.interp(x, X, Y.real) + 1j * np.interp(x, X, Y.imag)
    i = np.clip(np.searchsorted(X, x) - 2, 0, len(X) - 4)
    out = np.zeros(len(x), complex)
    for a in range(4):
        w = np.ones(len(x))
        for b in range(4):
            if a != b:
                w = w * (x - X[i + b]) / (X[i + a] - X[i + b])
        out += w * Y[i + a]
    return out


def uniform(ms, f_hi=230.0):
    """One uniform frequency grid for several measurements. REW exports are already on it, and then nothing is recomputed."""
    lo = max(float(m.freq[0]) for m in ms); hi = min(float(m.freq[-1]) for m in ms + [SimpleNamespace(freq=[0, f_hi])])
    f0 = np.asarray(ms[0].freq, float); f0 = f0[(f0 >= lo - 1e-6) & (f0 <= hi + 1e-6)]
    d = np.diff(f0)
    f = f0 if len(d) > 8 and np.ptp(d) < 0.02 * d.mean() else np.arange(lo, hi, 0.35)
    out = []
    for m in ms:
        same = len(m.freq) >= len(f) and np.allclose(m.freq[np.clip(np.searchsorted(m.freq, f - 1e-6), 0, len(m.freq) - 1)], f, atol=1e-5)
        H = m.H[np.searchsorted(m.freq, f - 1e-6)] if same else cubic(f, m.freq, m.H)
        out.append(SimpleNamespace(freq=f, H=np.asarray(H, complex)))
    return f, out


def problems(ms):
    """Why decay cannot (or should not) be computed from these measurements: a list of ('stop'|'warn', code)."""
    out = []
    if any(not m.meta.get("has_phase", True) for m in ms):
        out.append(("stop", "phase"))
    if any("/" in str(m.meta.get("smoothing", "")) for m in ms):
        out.append(("warn", "smooth"))
    for m in ms:
        f = np.asarray(m.freq); k = int(np.clip(np.searchsorted(f, 40.0), 1, len(f) - 1))
        if f[k] - f[k - 1] > 1.0:
            out.append(("warn", "coarse")); break
    return out


def response(parts, params, cons):
    """(f, H) of the sum of the subs on a uniform grid; params None: without filters."""
    f, u = uniform(list(parts))
    return f, O.predict(u, params, cons, f, with_hp=params is not None)


def analyze(f, H, band=(20.0, 120.0)):
    """Decay of every frequency in time.
    → dict: f (frequencies), t (s, from the arrival of the sound), L [frequency, time] in dB (0 dB is the mean level in band),
    t60 (s, nan when it cannot be measured), c80 (dB, clarity), resid (level after 200 ms)."""
    df = float(np.mean(np.diff(f)))
    lo, hi = max(12.0, f[0] + 3 * SIGMA_F), min(200.0, f[-1] - 3 * SIGMA_F)
    fc = np.arange(np.ceil(lo * 2) / 2, hi, 0.5)
    n = max(N_T, 2 ** int(np.ceil(np.log2(len(f)))))
    dt = 1 / (n * df)
    G = np.exp(-0.5 * ((f[None, :] - fc[:, None]) / SIGMA_F) ** 2)
    S = np.fft.ifft(H[None, :] * G, n, axis=1) * n
    P = np.abs(S) ** 2 + 1e-30
    # start: the moment of the highest level that is typical for the band
    inb = (fc >= band[0]) & (fc <= band[1])
    if not inb.any():
        inb[:] = True
    pk = np.argmax(P, axis=1)
    ph = np.exp(2j * np.pi * pk[inb] / n) * np.sqrt(P[inb].max(axis=1))
    c = int(np.round(np.angle(ph.sum()) / (2 * np.pi) * n))
    d = (pk[inb] - c + n // 2) % n - n // 2
    k0 = (c + int(np.median(d))) % n
    pre = int(0.15 / dt)
    P = np.roll(P, pre - k0, axis=1)
    m = min(n, int(2.2 / dt), int(0.85 * n))
    P = P[:, :m]; t = (np.arange(m) - pre) * dt
    peak = P[:, :pre + int(0.25 / dt)].max(axis=1)
    ref = 10 * np.log10(np.mean(peak[inb]))
    L = 10 * np.log10(P) - ref
    cut = window_end(L[inb], t)
    # the end of the window is blurred by the width of our own window: the last 160 ms before the cut are not used
    end = int(np.searchsorted(t, cut - 0.16)) if cut else m
    t60 = np.array([_t60(P[i, :end], dt, pre, cut is not None) for i in range(len(fc))])
    c80 = np.array([_clarity(P[i, :end], dt, pre, cut is not None) for i in range(len(fc))])
    k = int(np.argmin(np.abs(t - RESID_T)))
    keep = t >= 0
    return dict(f=fc, t=t[keep], L=L[:, keep], t60=t60, c80=c80, resid=L[:, k], ref=ref, cut=cut)


def window_end(L, t):
    """Where the window of the impulse response ends (REW cuts the tail on export), or None.
    The cut is recognised by a fall that is faster than our window lets through, to a level below any noise."""
    med = np.percentile(L, 95, axis=0)      # a cut shows at all frequencies at once, not only at the quiet ones
    k = np.nonzero((t > 0.05) & (med < -70))[0]
    if not len(k) or t[k[0]] < 0.3:         # nobody sets a window earlier than 0.3 s: the sound simply had time to fade
        return None
    k = int(k[0]); back = max(1, int(0.08 / (t[1] - t[0])))
    return float(t[k]) if med[k - back] - med[k] > 16 else None


def _t60(p, dt, pre, cut=False):
    i0 = int(np.argmax(p[:pre + int(0.25 / dt)]))
    q = p[i0:]
    if len(q) * dt < 0.12:
        return np.nan
    floor = 0.0 if cut else float(np.median(q[-len(q) // 4:]))
    # smooth the beats so that a dip is not taken for the noise floor
    w = max(1, int(0.06 / dt)); qs = np.convolve(q, np.ones(w) / w, "same")
    below = np.nonzero(qs < floor * 3)[0]
    end = int(below[0]) if len(below) else len(q)
    if end < 8:
        return np.nan
    depth = 10 * np.log10(max(qs[end - 1], 1e-30) / q[0])
    if cut and depth > -32:                 # the tail is cut and the integral is incomplete: use the slope of the level itself
        y = 10 * np.log10(qs[:end] / q[0] + 1e-12); a = int(np.argmax(y <= -4)); b = end - w
        if y[a] > -4 or b - a < 0.1 / dt or y[a] - y[b - 1] < 6:
            return np.nan
        s = np.polyfit(np.arange(a, b) * dt, y[a:b], 1)[0]
        return float(-60 / s) if s < 0 else np.nan
    stop = max(-25.0, depth + 7.0)
    if stop > -15.0:
        return np.nan                       # the decay is hidden by noise
    E = np.cumsum(np.maximum(q[:end] - floor, 0)[::-1])[::-1]
    E = 10 * np.log10(E / E[0] + 1e-12)
    a, b = int(np.argmax(E <= -5)), int(np.argmax(E <= stop))
    if b - a < 3:
        return np.nan
    x = np.arange(a, b + 1) * dt
    s = np.polyfit(x, E[a:b + 1], 1)[0]
    return float(-60 / s) if s < 0 else np.nan


def _clarity(p, dt, pre, cut=False):
    """C80: energy of the first 80 ms against all the rest, dB (ISO 3382). The noise is subtracted, otherwise it would pass for ringing."""
    k = pre + int(round(EARLY_T / dt))
    if len(p) - k < 0.1 / dt:               # the recording is short: there is an answer only if the sound had time to fade
        return C_LIMIT if len(p) > pre and p[-1] < 3e-3 * p.max() else np.nan
    floor = 0.0 if cut else float(np.median(p[-len(p) // 4:]))
    q = p - floor
    early, late = float(q[:k].sum()), float(q[k:].sum())
    if early <= 0:
        return np.nan
    return float(min(10 * np.log10(early / max(late, early * 1e-3)), C_LIMIT))


C_LIMIT = 99.0
C_LIMIT = _clarity(np.exp(-(np.arange(-300, 1900) * 0.001 / SIGMA_T) ** 2) + 1e-14, 0.001, 300) - 0.5     # a single click: nothing can be clearer


def _limit():
    """The shortest T60 the window can tell apart: below it we see the window itself, not the room."""
    dt = 0.001; t = np.arange(-300, 1900) * dt
    return _t60(np.exp(-(t / SIGMA_T) ** 2) + 1e-14, dt, 300)


LIMIT = _limit() * 1.15


def peaks(a, floor_db=-30.0, prom=3.0, count=8):
    """Frequencies that ring the longest: local maxima of the level after 200 ms."""
    r, f = a["resid"], a["f"]; out = []
    for i in range(1, len(r) - 1):
        if r[i] < floor_db or r[i] < r[i - 1] or r[i] <= r[i + 1]:
            continue
        lo = i
        while lo > 0 and r[lo - 1] <= r[i]:
            lo -= 1
        hi = i
        while hi < len(r) - 1 and r[hi + 1] <= r[i]:
            hi += 1
        left, right = r[lo:i + 1].min(), r[i:hi + 1].min()
        # at the edge of the range, or above all neighbours, the slope is counted only on the real side
        base = max(left, right)
        if r[i] - base >= prom:
            out.append((float(r[i]), float(f[i])))
    return sorted(x[1] for x in sorted(out, reverse=True)[:count])


def table(a, b=None, count=8):
    """Rows of the resonance table: frequency, T60 and the remainder after 200 ms, before and after."""
    fr = peaks(a, count=count)
    if b is not None:
        for x in peaks(b, count=count):
            if all(abs(x - y) > 4 for y in fr):
                fr.append(x)                # new ringing that was not there before the filters
    rows = []
    for x in sorted(fr):
        r = dict(f=x)
        for key, s in (("a", a), ("b", b)):
            if s is None:
                r[key] = r["r" + key] = r["c" + key] = None; continue
            i = int(np.argmin(np.abs(s["f"] - x)))
            r[key], r["r" + key] = float(s["t60"][i]), float(s["resid"][i])
            r["c" + key] = float(s["c80"][i])
        rows.append(r)
    return rows


def typical(a, band, key="t60"):
    """Typical (median) T60 or C80 in the band; nan if it can hardly be measured anywhere."""
    x = a[key][(a["f"] >= band[0]) & (a["f"] <= band[1])]
    ok = np.isfinite(x)
    return float(np.median(x[ok])) if ok.sum() >= max(3, 0.3 * len(x)) else float("nan")
