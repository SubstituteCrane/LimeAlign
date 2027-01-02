"""Reading ready target curves: .targetcurve and .txt from Dirac Live, REW text, .frd, .csv; pairs of "frequency, dB"."""
from __future__ import annotations

import os
import re

import numpy as np

from .rew_io import _read_text


def load(path):
    """→ (name, [[Hz, dB], …]). The curve is shifted so that 0 dB is the top of the bass (200 Hz): the shape matters, not the level."""
    if os.path.getsize(path) > 5_000_000:
        raise ValueError("файл слишком большой для целевой кривой")
    text = _read_text(path); name = os.path.splitext(os.path.basename(path))[0]; lines = text.lstrip("\ufeff").splitlines(); dirac = any(x.strip().upper() == "BREAKPOINTS" for x in lines); on = not dirac; rows = []
    for i, ln in enumerate(lines):
        s = ln.strip(); up = s.upper()
        if up == "NAME" and i + 1 < len(lines) and lines[i + 1].strip():
            name = lines[i + 1].strip()[:60]
        if up == "BREAKPOINTS":
            on = True; continue
        if dirac and on and s and s[0].isalpha():       # next section: LOWLIMITHZ, HIGHLIMITHZ…
            on = False
        if not on or not s or s[0] in "*#;\"'":
            continue
        p = [x for x in (re.split(r"[\s;]+", s) if re.search(r"[\s;]", s) else s.split(",")) if x]
        if len(p) >= 2 and "." in s:                    # "20.0, 6.5": the comma is a separator; "20,0 6,5": it is decimal
            p = [x.strip(",") for x in p]
        try:
            f, d = (float(x.replace(",", ".")) for x in p[:2])
        except ValueError:
            continue
        if np.isfinite(f) and np.isfinite(d) and f > 0 and abs(d) < 300:
            rows.append((f, d))
    rows = sorted(dict(rows).items())
    if len(rows) < 2 or rows[0][0] > 120:
        raise ValueError("в файле нет целевой кривой: нужны строки «частота, дБ», начиная с баса")
    f, d = np.array(rows, float).T; k = f <= 1000
    if k.sum() > 400:                                   # a detailed measurement instead of a curve: keep the shape
        g = np.geomspace(f[k][0], f[k][-1], 200); d = np.interp(np.log(g), np.log(f), d); f = g; k = f > 0
    ref = float(np.interp(np.log(200), np.log(f), d))
    k = k | (f <= f[min(len(f) - 1, int(k.sum()))])     # one point beyond 1 kHz is needed for the slope
    return name, [[round(float(a), 3), round(float(b) - ref, 3)] for a, b in zip(f[k], d[k])]


def curve(f, pts):
    a = np.array(pts, float); return np.interp(np.log(f), np.log(a[:, 0]), a[:, 1])


def smooth(f, pts):
    """A smooth curve through the points (monotone cubic over the logarithm of frequency): no extra humps between them, flat beyond the ends."""
    a = np.array(sorted((float(x), float(y)) for x, y in pts)); return cubic(np.log(a[:, 0]), a[:, 1], np.log(f))


def cubic(x, y, q):
    """Monotone cubic through the points (x grows), at q."""
    q = np.clip(q, x[0], x[-1])
    if len(x) < 2:
        return np.full(len(q), y[0])
    h = np.diff(x); d = np.diff(y) / h
    if len(x) == 2:
        return y[0] + d[0] * (q - x[0])
    m = np.zeros(len(x)); w1, w2 = 2 * h[1:] + h[:-1], h[1:] + 2 * h[:-1]; ok = d[:-1] * d[1:] > 0
    m[1:-1][ok] = (w1 + w2)[ok] / (w1[ok] / d[:-1][ok] + w2[ok] / d[1:][ok])

    def edge(h0, h1, d0, d1):
        v = ((2 * h0 + h1) * d0 - h0 * d1) / (h0 + h1)
        return 0.0 if v * d0 <= 0 else 3 * d0 if d0 * d1 <= 0 and abs(v) > 3 * abs(d0) else v
    m[0], m[-1] = edge(h[0], h[1], d[0], d[1]), edge(h[-1], h[-2], d[-1], d[-2])
    i = np.clip(np.searchsorted(x, q, side="right") - 1, 0, len(h) - 1); t = (q - x[i]) / h[i]
    return (1 + 2 * t) * (1 - t) ** 2 * y[i] + t * (1 - t) ** 2 * h[i] * m[i] + t * t * (3 - 2 * t) * y[i + 1] + t * t * (t - 1) * h[i] * m[i + 1]


def to_points(fn, f0=15.0, f1=200.0, tol=0.25, most=12):
    """A ready curve → a few points through which a smooth line passes almost the same way."""
    g = np.geomspace(f0, f1, 200); y = fn(g); idx = [0, len(g) - 1]
    while len(idx) < most:
        e = np.abs(smooth(g, [(g[i], y[i]) for i in idx]) - y); k = int(np.argmax(e))
        if e[k] < tol or k in idx:
            break
        idx = sorted(idx + [k])
    return [[round(float(g[i]), 1), round(float(y[i]), 1)] for i in idx]


def save(path, pts, f0=10.0, f1=500.0):
    """Text "frequency dB": read by this program, REW and most others."""
    g = np.geomspace(f0, f1, 120); y = smooth(g, pts)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("* Lime Align target curve: Hz dB\n"); fh.writelines(f"{a:.2f} {b:.2f}\n" for a, b in zip(g, y))
