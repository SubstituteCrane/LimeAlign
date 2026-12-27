"""SPL-метр: уровень звука в реальном времени по отсчётам микрофона.

Взвешивание A, C и Z по IEC 61672, постоянные времени Fast (125 мс) и Slow (1 с), Leq, максимум, минимум, пик.
Взвешивание и кривая микрофона применяются одним минимально-фазовым фильтром, блок за блоком.
Абсолютный уровень даёт одно число offset: дБ SPL = дБFS (rms) + offset. Его находят по внешнему шумомеру."""
from __future__ import annotations

import collections
import math

import numpy as np

WEIGHTS = ("A", "C", "Z")
TAUS = {"F": 0.125, "S": 1.0}
STEP = 0.05                                     # шаг показаний, с
SUB = 10                                        # подшагов для экспоненциального усреднения


def weight_db(kind, f):
    """Кривая взвешивания, дБ (0 дБ на 1 кГц)."""
    f2 = np.maximum(np.asarray(f, float), 1e-3) ** 2
    if kind == "Z":
        return np.zeros_like(f2)
    c = 12194.0 ** 2 * f2 / ((f2 + 20.6 ** 2) * (f2 + 12194.0 ** 2))
    if kind == "C":
        return 20 * np.log10(c) + 0.06
    return 20 * np.log10(c * f2 / np.sqrt((f2 + 107.7 ** 2) * (f2 + 737.9 ** 2))) + 2.0


def _fir(db_at, fs, taps):
    """Минимально-фазовый фильтр с заданной АЧХ."""
    n = 1 << 17
    f = np.fft.rfftfreq(n, 1 / fs)
    db = np.maximum(db_at(np.maximum(f, 0.5)), -140.0)
    mag = np.log(10 ** (db / 20))
    c = np.fft.irfft(mag, n)                    # кепстр: сворачиваем в причинную часть
    c[1:n // 2] *= 2; c[n // 2 + 1:] = 0
    h = np.fft.irfft(np.exp(np.fft.rfft(c)), n)[:taps]
    k = taps // 4
    h[-k:] *= 0.5 * (1 + np.cos(np.pi * np.arange(1, k + 1) / k))
    return h


class SplEngine:
    def __init__(self, fs=48000, cal=None, offset=0.0):
        """cal — кривая микрофона (объект с freq, db) или None."""
        self.fs, self.offset = int(fs), float(offset)
        self.hop = int(round(STEP * self.fs)); self.nfft = 1 << math.ceil(math.log2(0.65 * self.fs))
        taps = self.nfft - self.hop
        # вне диапазона файла поправка не выдумывается: держится крайнее значение, но не больше 12 дБ
        corr = (lambda f: -np.clip(np.interp(f, cal.freq, cal.db), -12, 12)) if cal is not None else (lambda f: 0.0 * f)
        sub = lambda f: -10 * np.log10(1 + (5.0 / f) ** 8)      # ниже 5 Гц — не звук, а сквозняк и постоянное смещение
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
        """Обнулить Leq, максимум, минимум и пик."""
        self.sum = np.zeros(3); self.n = 0; self.mx = np.full((3, 2), 1e-20); self.mn = np.full((3, 2), np.inf); self.pk = np.zeros(3); self.t0 = self.t

    def push(self, x):
        """Добавить отсчёты; считает, сколько набралось целых шагов."""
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
        settled = self.t > 0.7                  # первые доли секунды фильтры ещё разгоняются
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
        """Показания: L, leq, max, min, peak, clip — в дБ с учётом калибровки; None, пока нет данных."""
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
        """Уровень в полосах 1/12 октавы, дБ SPL (с поправкой микрофона, без взвешивания)."""
        if self.spec is None:
            return None
        return self.bands, 10 * np.log10(self.spec + 1e-20) + self.offset

    def calibrate(self, shown, w="C", seconds=3.0):
        """Подогнать offset так, чтобы средний уровень за последние секунды совпал с внешним прибором.
        → (новый offset, размах уровня за это время). ValueError с кодом, если условия не годятся."""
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
