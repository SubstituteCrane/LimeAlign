"""Чтение готовых целевых кривых: .targetcurve и .txt из Dirac Live, текст REW, .frd, .csv — пары «частота, дБ»."""
from __future__ import annotations

import os
import re

import numpy as np

from .rew_io import _read_text


def load(path):
    """→ (имя, [[Гц, дБ], …]). Кривая сдвинута так, что 0 дБ — верх баса (200 Гц): важна форма, а не уровень."""
    if os.path.getsize(path) > 5_000_000:
        raise ValueError("файл слишком большой для целевой кривой")
    text = _read_text(path); name = os.path.splitext(os.path.basename(path))[0]; lines = text.lstrip("\ufeff").splitlines(); dirac = any(x.strip().upper() == "BREAKPOINTS" for x in lines); on = not dirac; rows = []
    for i, ln in enumerate(lines):
        s = ln.strip(); up = s.upper()
        if up == "NAME" and i + 1 < len(lines) and lines[i + 1].strip():
            name = lines[i + 1].strip()[:60]
        if up == "BREAKPOINTS":
            on = True; continue
        if dirac and on and s and s[0].isalpha():       # следующий раздел: LOWLIMITHZ, HIGHLIMITHZ…
            on = False
        if not on or not s or s[0] in "*#;\"'":
            continue
        p = [x for x in (re.split(r"[\s;]+", s) if re.search(r"[\s;]", s) else s.split(",")) if x]
        if len(p) >= 2 and "." in s:                    # «20.0, 6.5»: запятая — разделитель; «20,0 6,5» — десятичная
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
    if k.sum() > 400:                                   # подробный замер вместо кривой: оставить форму
        g = np.geomspace(f[k][0], f[k][-1], 200); d = np.interp(np.log(g), np.log(f), d); f = g; k = f > 0
    ref = float(np.interp(np.log(200), np.log(f), d))
    k = k | (f <= f[min(len(f) - 1, int(k.sum()))])     # одна точка за 1 кГц нужна для наклона
    return name, [[round(float(a), 3), round(float(b) - ref, 3)] for a, b in zip(f[k], d[k])]


def curve(f, pts):
    a = np.array(pts, float); return np.interp(np.log(f), np.log(a[:, 0]), a[:, 1])
