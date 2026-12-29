"""Импульсная характеристика и групповая задержка сабов в басовой полосе."""
from __future__ import annotations

import numpy as np


def impulse(f, H, t):
    """Аналитический сигнал h(t) по отклику H на равномерной сетке f. Вещественная часть — волна, модуль — огибающая.
    Края полосы сведены плавно, иначе вокруг импульса появится звон, которого нет у саба."""
    f = np.asarray(f, float); df = float(np.mean(np.diff(f))); lo, hi = f[0], f[-1]
    a, b = max(lo * 1.6, lo + 4), hi / 1.6
    w = 0.5 - 0.5 * np.cos(np.pi * np.clip((f - lo) / (a - lo), 0, 1)); w *= 0.5 + 0.5 * np.cos(np.pi * np.clip((f - b) / (hi - b), 0, 1))
    G = H * w * 2 * df
    return np.exp(2j * np.pi * np.outer(np.asarray(t, float), f)) @ G


def arrival(f, H):
    """Когда приходит основная энергия, с (наибольшая огибающая)."""
    t = np.arange(-0.1, 0.4, 0.0005); return float(t[int(np.argmax(np.abs(impulse(f, H, t))))])


def group_delay(f, H, width=1 / 6):
    """(задержка, с; надёжность 0/1). Сглажено с весом по энергии: в глубоких провалах фаза скачет, там ответ ненадёжен."""
    f = np.asarray(f, float); dH = np.gradient(H, f); num = -np.imag(np.conj(H) * dH) / (2 * np.pi); den = np.abs(H) ** 2
    c1, c2 = np.concatenate([[0], np.cumsum(num)]), np.concatenate([[0], np.cumsum(den)]); k = 2 ** (width / 2)
    a = np.searchsorted(f, f / k); b = np.maximum(np.searchsorted(f, f * k, side="right"), a + 1)
    gd = (c1[b] - c1[a]) / (c2[b] - c2[a] + 1e-30); m = (c2[b] - c2[a]) / (b - a)
    k = 2.0 ** 0.5; a, b = np.searchsorted(f, f / k), np.searchsorted(f, f * k, side="right"); wide = np.array([np.median(m[i:j]) for i, j in zip(a, b)])
    return gd, 10 * np.log10(den / (wide + 1e-30) + 1e-12) > -8
