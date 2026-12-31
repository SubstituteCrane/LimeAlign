"""Impulse response and group delay of the subs in the bass band."""
from __future__ import annotations

from functools import lru_cache

import numpy as np


@lru_cache(maxsize=4)
def _table(t, f):
    """The exponents for the given times and frequencies (as bytes). They are the slow part and the same for all curves of one view, so the last few tables are kept."""
    return np.exp(2j * np.pi * np.outer(np.frombuffer(t), np.frombuffer(f)))


def impulse(f, H, t):
    """Analytic signal h(t) from the response H on a uniform grid f. The real part is the wave, the modulus is the envelope.
    The edges of the band are faded smoothly, otherwise ringing would appear around the impulse that the sub does not have."""
    f = np.asarray(f, float); df = float(np.mean(np.diff(f))); lo, hi = f[0], f[-1]
    a, b = max(lo * 1.6, lo + 4), hi / 1.6
    w = 0.5 - 0.5 * np.cos(np.pi * np.clip((f - lo) / (a - lo), 0, 1)); w *= 0.5 + 0.5 * np.cos(np.pi * np.clip((f - b) / (hi - b), 0, 1))
    G = H * w * 2 * df
    return _table(np.asarray(t, float).tobytes(), f.tobytes()) @ G


def arrival(f, H):
    """When half of the energy has arrived, s. Unlike the highest peak, it does not jump between two similar ones."""
    t = np.arange(-0.1, 0.4, 0.0005); c = np.cumsum(np.abs(impulse(f, H, t)) ** 2); return float(np.interp(0.5, c / c[-1], t))


def width(f, H):
    """How long the impulse lasts, s: RMS width of its energy in time."""
    t = np.arange(-0.15, 0.5, 0.001); e = np.abs(impulse(f, H, t)) ** 2; e = e / (e.sum() + 1e-30); m = float((e * t).sum()); return float(np.sqrt((e * (t - m) ** 2).sum()))


def group_delay(f, H, width=1 / 6):
    """(delay, s; reliability 0/1). Smoothed with energy weights: in deep dips the phase jumps and the answer is unreliable there."""
    f = np.asarray(f, float); dH = np.gradient(H, f); num = -np.imag(np.conj(H) * dH) / (2 * np.pi); den = np.abs(H) ** 2
    c1, c2 = np.concatenate([[0], np.cumsum(num)]), np.concatenate([[0], np.cumsum(den)]); k = 2 ** (width / 2)
    a = np.searchsorted(f, f / k); b = np.maximum(np.searchsorted(f, f * k, side="right"), a + 1)
    gd = (c1[b] - c1[a]) / (c2[b] - c2[a] + 1e-30); m = (c2[b] - c2[a]) / (b - a)
    k = 2.0 ** 0.5; a, b = np.searchsorted(f, f / k), np.searchsorted(f, f * k, side="right"); wide = np.array([np.median(m[i:j]) for i, j in zip(a, b)])
    return gd, 10 * np.log10(den / (wide + 1e-30) + 1e-12) > -8
