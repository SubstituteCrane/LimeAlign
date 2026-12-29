"""Fine tuning after the evolutionary search: a quasi-Newton descent, plus a walk over the steps for devices with fixed steps.

The search finds the right region but stops short of its bottom. This takes about a second and never makes the result worse."""
from __future__ import annotations

import numpy as np

H_STEP = 2e-4                 # finite difference step, as a part of the range of each parameter
SPANS = np.array([0.004, 0.01, 0.025, 0.06, 0.15])


def _free(lo, hi, skip):
    return np.array([i for i in range(len(lo)) if hi[i] > lo[i] and i not in skip], int)


def descend(cost, lo, hi, x, skip=(), rounds=60, stop=None):
    """BFGS with a numeric gradient in normalised coordinates. Bounds are kept by clipping. Returns (x, cost)."""
    idx = _free(lo, hi, set(skip)); x = np.clip(np.asarray(x, float), lo, hi); f = float(cost(x[None])[0]); n = len(idx)
    if not n:
        return x, f
    sp = (hi - lo)[idx]; B = np.eye(n) * 0.02; g = st = None; al = 2.0 ** -np.arange(16); rows = np.arange(n); fresh = True
    for _ in range(rounds):
        if stop is not None and stop():
            break
        X = np.repeat(x[None], 2 * n, 0); X[rows, idx] += H_STEP * sp; X[n + rows, idx] -= H_STEP * sp; X = np.clip(X, lo, hi); c = cost(X)
        gn = (c[:n] - c[n:]) / ((X[rows, idx] - X[n + rows, idx]) / sp + 1e-12)
        if g is not None:
            y = gn - g; sy = float(st @ y)
            if sy > 1e-10:
                r = 1 / sy; A = np.eye(n) - r * np.outer(st, y); B = A @ B @ A.T + r * np.outer(st, st)
        g = gn; d = -B @ g; T = np.repeat(x[None], 32, 0)
        T[:16, idx] = x[idx] + al[:, None] * d * sp; T[16:, idx] = x[idx] - al[:, None] * 0.05 * g / (np.linalg.norm(g) + 1e-9) * sp
        T = np.clip(T, lo, hi); c = cost(T); k = int(np.argmin(c))
        if not c[k] < f - 1e-5:
            if fresh:
                break
            B = np.eye(n) * 0.02; g = None; fresh = True; continue       # start again from plain gradient once
        st = (T[k] - x)[idx] / sp; x = T[k]; f = float(c[k]); fresh = False
    return x, f


def walk(cost, lo, hi, x, skip=(), rounds=40, stop=None):
    """Best single change of one parameter at a time. Works when values can only be set in steps."""
    idx = _free(lo, hi, set(skip)); x = np.asarray(x, float).copy(); f = float(cost(x[None])[0])
    if not len(idx):
        return x, f
    d = np.concatenate([SPANS, -SPANS])
    for _ in range(rounds):
        if stop is not None and stop():
            break
        X = np.repeat(x[None], len(idx) * len(d), 0)
        for k, i in enumerate(idx):
            X[k * len(d):(k + 1) * len(d), i] += d * (hi[i] - lo[i])
        X = np.clip(X, lo, hi); c = cost(X); k = int(np.argmin(c))
        if not c[k] < f - 1e-4:
            break
        x, f = X[k], float(c[k])
    return x, f


def polish(prob, x, stop=None):
    """prob: anything with cost, lo, hi, snap and polarity (indices that must not move). Never returns something worse than x."""
    skip = getattr(prob, "polarity", ()); f0 = float(prob.cost(x[None])[0])
    if not getattr(prob, "dev", None):
        y, f = descend(prob.cost, prob.lo, prob.hi, x, skip, stop=stop)
        return (y, f) if f < f0 else (x, f0)
    snap = prob.snap                         # on the steps the gradient is zero: descend without them, then walk over the steps
    try:
        prob.snap = lambda X: X
        y, _f = descend(prob.cost, prob.lo, prob.hi, x, skip, stop=stop)
    finally:
        prob.snap = snap
    best = min((walk(prob.cost, prob.lo, prob.hi, z, skip, stop=stop) for z in (snap(y), snap(x))), key=lambda q: q[1])
    return best if best[1] < f0 else (x, f0)


def polish_many(prob, crowd, stop=None, starts=8, keep=2):
    """Short descents from several members of the last generation, then a full one from the best of them.

    One descent ends in the nearest hollow; a few starting points find a deeper one much sooner than more generations do."""
    n = len(crowd); pick = [crowd[0]] + [crowd[i] for i in np.unique(np.linspace(1, n - 1, starts - 1).astype(int))] if n > 1 else list(crowd)
    if getattr(prob, "dev", None):
        pick = pick[:4]
    skip = getattr(prob, "polarity", ()); snap = prob.snap; out = [(np.asarray(crowd[0]), float(prob.cost(np.asarray(crowd[0])[None])[0]))]
    try:
        if getattr(prob, "dev", None):
            prob.snap = lambda X: X
        short = [descend(prob.cost, prob.lo, prob.hi, x, skip, 14, stop) for x in pick]
    finally:
        prob.snap = snap
    short.sort(key=lambda q: q[1])
    for x, _f in short[:keep]:
        out.append(polish(prob, snap(x) if getattr(prob, "dev", None) else x, stop))
    return min(out, key=lambda q: q[1])
