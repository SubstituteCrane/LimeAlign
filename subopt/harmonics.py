"""Гармоники саба: из обычного свипа (по всем частотам сразу) и по чистому тону (точно на одной частоте).

Свип: его фаза в каждый момент известна. Запись умножается на встречное колебание с n-кратной фазой,
и после узкого сглаживания остаётся только n-я гармоника. Так же, между гармониками, меряется шум."""
from __future__ import annotations

import numpy as np

ORDERS = (1, 2, 3, 4, 5)


def _smooth(z, n):
    """Сглаживание окном Ханна длиной n отсчётов (через БПФ)."""
    m = 1 << int(np.ceil(np.log2(len(z) + n)))
    w = np.hanning(n); w /= w.sum()
    return np.fft.ifft(np.fft.fft(z, m) * np.fft.fft(w, m))[n // 2:n // 2 + len(z)]


def track(rec, start, st, points_oct=12, orders=ORDERS):
    """rec — запись, start — отсчёт, когда начало свипа ПРИШЛО на микрофон (с учётом задержки).
    → dict(f, L: {порядок: уровень dBFS rms}, noise: шум между гармониками). Частота — основной тон."""
    fs, T, f1, f2 = st.fs, st.length_s, st.f1, st.f2
    n = int(round(T * fs)); K = T / np.log(f2 / f1)
    x = np.asarray(rec, float).reshape(-1)[max(0, start):max(0, start) + n]
    if len(x) < n:
        x = np.pad(x, (0, n - len(x)))
    # прореживание: гармоники саба не выше 2 кГц, а считать в 10–20 раз быстрее
    q = max(1, int(fs // max(2.6 * max(orders) * f2, 2000)))
    if q > 1:
        X = np.fft.rfft(x); fr = np.fft.rfftfreq(n, 1 / fs); lim = fs / q / 2 * 0.92
        X *= np.clip((lim - fr) / (0.08 * lim) + 1, 0, 1); x = np.fft.irfft(X, n)[::q]
    t = np.arange(len(x)) * q / fs; r = fs / q
    ph = 2 * np.pi * f1 * K * (np.exp(t / K) - 1); fi = f1 * np.exp(t / K)
    lo, hi = max(f1 * 1.25, 12.0), f2 / 1.1
    f = lo * 2 ** (np.arange(int(np.log2(hi / lo) * points_oct) + 1) / points_oct); ti = K * np.log(f / f1)
    out = {}; noise = []
    # окно длиннее на низких частотах: соседняя гармоника отстоит всего на f
    bands = [(lo, 28.0, 0.34), (28.0, 60.0, 0.2), (60.0, 1e9, 0.12)]

    def level(k):
        z = x * np.exp(-1j * k * ph); y = np.zeros(len(f))
        for a, b, w in bands:
            s = (f >= a) & (f < b)
            if s.any():
                y[s] = np.interp(ti[s], t, np.abs(_smooth(z, max(8, int(w * r)))))
        return 20 * np.log10(np.sqrt(2) * y + 1e-9)     # rms синуса: |z| = A/2
    for k in orders:
        L = level(k); L[f * k > 0.45 * r] = np.nan; out[k] = L
    noise = np.maximum(level(2.5), level(3.5))
    return dict(f=f, L=out, noise=noise)


def tone(rec, fs, f0, orders=range(1, 9)):
    """Чистый тон: спектр (dBFS rms) и уровни гармоник. → dict(f, L, peaks {порядок: уровень}, noise, thd)."""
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
    """THD, % от основного тона; гармоники, утонувшие в шуме, не считаются."""
    s = 0.0
    for k, v in L.items():
        if k > 1:
            p = 10 ** (np.nan_to_num(v, nan=-300.0) / 10)
            if noise is not None:
                p = np.where(np.nan_to_num(v, nan=-300.0) > noise + 6, p, 0.0)
            s = s + p
    return 100 * np.sqrt(s / 10 ** (L[1] / 10))


def percent(db):
    """Уровень относительно основного тона, дБ → %."""
    return 100 * 10 ** (np.asarray(db, float) / 20)
