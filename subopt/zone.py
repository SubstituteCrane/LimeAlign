"""Карта зоны: звук между точками замера.

Обычное сглаживание уровней между точками врёт возле провалов. Здесь восстанавливается сама волна: давление с фазой
складывается из плоских волн нужной длины (ядро sin(kr)/kr), поэтому между точками получается то, что физически возможно.
Работает, пока точки стоят чаще, чем примерно треть длины волны, и только рядом с ними."""
from __future__ import annotations

import numpy as np

C = 343.0
REACH = 30.0            # см: дальше от точек программа ничего не утверждает


def _kern(r, k):
    x = k * r; return np.where(x < 1e-6, 1.0, np.sin(np.maximum(x, 1e-9)) / np.maximum(x, 1e-9))


def field(xy, P, f, q, lam=1e-3):
    """xy — точки, см (n, 2); P — давление (n, F); f — частоты; q — где узнать, см (m, 2). → (m, F)."""
    xy, q = np.asarray(xy, float) / 100, np.asarray(q, float) / 100
    d = np.linalg.norm(xy[:, None] - xy[None], axis=-1); e = np.linalg.norm(q[:, None] - xy[None], axis=-1); out = np.empty((len(q), len(f)), complex)
    for i, fi in enumerate(f):
        k = 2 * np.pi * fi / C; out[:, i] = _kern(e, k) @ np.linalg.solve(_kern(d, k) + lam * np.eye(len(xy)), P[:, i])
    return out


def near(xy, q, reach=REACH):
    """Где карте можно верить: внутри области между точками и не дальше reach от неё."""
    xy, q = np.asarray(xy, float), np.asarray(q, float); n = len(xy); ok = np.zeros(len(q), bool)
    for i in range(n):
        ok |= np.linalg.norm(q - xy[i], axis=1) <= reach
        for j in range(i + 1, n):
            a, v = xy[i], xy[j] - xy[i]; L2 = float(v @ v)
            if L2 > 0:
                u = np.clip((q - a) @ v / L2, 0, 1); ok |= np.linalg.norm(q - (a + u[:, None] * v), axis=1) <= reach
            for k in range(j + 1, n):
                w = xy[k] - a; D = v[0] * w[1] - v[1] * w[0]
                if abs(D) > 1e-6:
                    r = q - a; s = (r[:, 0] * w[1] - r[:, 1] * w[0]) / D; t = (v[0] * r[:, 1] - v[1] * r[:, 0]) / D; ok |= (s >= 0) & (t >= 0) & (s + t <= 1)
    return ok


def gap(xy):
    """Самое большое расстояние от точки до ближайшей соседки, см: по нему видно, до какой частоты карта надёжна."""
    xy = np.asarray(xy, float); d = np.linalg.norm(xy[:, None] - xy[None], axis=-1) + np.eye(len(xy)) * 1e9; return float(d.min(1).max())


def f_ok(xy):
    """До какой частоты точек хватает: шаг не больше трети длины волны."""
    return C / (3 * gap(xy) / 100) if len(xy) > 1 else 0.0


def layout(positions):
    """Координаты точек, см: x — вправо, y — от колонок. Незаданные ставятся в ряд с шагом 60 см, главное место в нуле."""
    main = next((p for p in positions if p.get("mlp")), None); seats = [p for p in positions if not p.get("extra")]; out = {}
    if main is not None and not main.get("xy"):
        out[main["id"]] = (0.0, 0.0)
    used = [tuple(p["xy"]) for p in positions if p.get("xy")] + list(out.values())
    for p in positions:
        if p.get("xy"):
            out[p["id"]] = (float(p["xy"][0]), float(p["xy"][1])); continue
        if p["id"] in out:
            continue
        ys = 0.0 if p in seats else 60.0
        for k in range(1, 60):                  # справа, слева, справа…
            x = (60.0 if k % 2 else -60.0) * ((k + 1) // 2)
            if all(abs(x - a) > 20 or abs(ys - b) > 20 for a, b in used):
                break
        out[p["id"]] = (x, ys); used.append((x, ys))
    return out
