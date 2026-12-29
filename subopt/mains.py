"""Main speakers: where the stage center is and how to blend the subs with the speakers at the crossover."""
from __future__ import annotations

import numpy as np

from . import dsp
from .i18n import t2

C = 343.0                       # m/s
SPEAKERS = {"L": 1, "R": 2, "C": 3}       # 7.1 channel (from 1)
DEFAULT = dict(fc=80.0, hp="BW12", lp="LR24", included=False, use=["L", "R"], sub_delay=True, invert=True, allpass=False,
               spk=False, unit="ms", step_ms=0.1, step_m=0.05, max_ms=15.0, width=2.5, dist=3.0)


def options(settings) -> dict:
    return {**DEFAULT, **(getattr(settings, "mains", None) or {})}


def step_ms(o) -> float:
    return max(1e-3, o["step_ms"] if o["unit"] == "ms" else o["step_m"] / C * 1000)


def crossover(f, fc, kind, hp):
    """Crossover filter: BW12 or LR24, high-pass (hp) or low-pass."""
    s = 1j * np.asarray(f, float) / fc
    H = (s ** 2 if hp else 1.0) / (s ** 2 + np.sqrt(2) * s + 1)
    return H ** 2 if kind == "LR24" else H


def arrival(m):
    """When the sound of the speaker reached the microphone relative to the reference, ms. None: the measurement does not have it."""
    v = m.meta.get("arrival_ms", m.meta.get("delay_ms")) if m is not None else None
    return float(v) if v is not None and m.meta.get("timing_ref") not in (None, False, "none") else None


# ------------------------------------------------------------------ stage
def scene(dl, dr, o, lvl=None):
    """dl, dr: arrival from the left and the right, ms. shift_cm > 0: move to the right. late: which speaker is farther."""
    d = dl - dr; path = d / 1000 * C; w, y = o["width"] / 2, max(o["dist"], 0.3)
    diff = lambda x: np.hypot(x + w, y) - np.hypot(x - w, y)       # how much farther the left one is when sitting at x (to the right is plus)
    lo, hi = -3 * w, 3 * w
    x = None
    if diff(lo) < path < diff(hi):
        for _ in range(60):
            m = (lo + hi) / 2; lo, hi = (m, hi) if diff(m) < path else (lo, m)
        x = lo
    n = round(abs(d) / step_ms(o)) * step_ms(o)
    return dict(diff_ms=d, path_cm=path * 100, shift_cm=None if x is None else -x * 100, near="R" if d > 0 else "L", add_ms=n, add_m=n / 1000 * C,
                left_ms=abs(d) - n, ok=abs(d) < 0.06, level_db=lvl)


def level(m, a=300.0, b=1000.0):
    k = (m.freq >= a) & (m.freq <= b); return float(10 * np.log10(np.mean(np.abs(m.H[k]) ** 2))) if k.sum() > 5 else None


# ------------------------------------------------------------------ blend with the subs
def parts(f, sub, spk, o):
    """The sub and the speaker after the crossover."""
    return sub * crossover(f, o["fc"], o["lp"], False), spk if o["included"] else spk * crossover(f, o["fc"], o["hp"], True)


def loss(S, M):
    """How much is lost to cancellation, dB: 0 means they add up completely."""
    return np.minimum(20 * np.log10((np.abs(S) + np.abs(M)) / (np.abs(S + M) + 1e-12) + 1e-12), 40.0)


def _cost(L):
    return np.sqrt(np.mean(L ** 2, -1)) + 0.35 * np.max(L, -1)


def align(f, sub, spk, o, d_max=8.0, d_step=0.01, polarity=True, allpass=True, spk_shift=None):
    """Exhaustive search: common delay of the subs, polarity, one all-pass. sub: the sum of the subs, spk: {speaker: response}.
    Only the time difference between subs and speakers matters; delaying the speakers is needed when the subs themselves are late."""
    fc = o["fc"]; k = (f >= fc / 2) & (f <= fc * 2); f = f[k]
    if k.sum() < 12 or not spk:
        raise ValueError(t2("замеры не перекрывают область раздела: нужны данные минимум на октаву выше и ниже", "the measurements do not cover the crossover region: at least an octave above and below is needed"))
    w = 2j * np.pi * f; shift = spk_shift or {}
    P = [parts(f, sub[k], H[k] * np.exp(-w * shift.get(n, 0.0) / 1000), o) for n, H in spk.items()]
    st = step_ms(o); lo = -o["max_ms"] if o["spk"] else 0.0; hi = d_max if o["sub_delay"] else 0.0
    T = np.arange(lo, hi + 1e-9, 0.05) if hi > lo else np.zeros(1)
    E = np.exp(-np.outer(T, w) / 1000)                              # (time, frequency)
    aps = [None]
    if allpass and o["allpass"]:
        aps += [(round(fc * r, 1), q) for r in (0.5, 0.63, 0.79, 1.0, 1.26, 1.59, 2.0) for q in (0.5, 0.7, 1.0, 1.5, 2.5)]
    best = None
    for ap in aps:
        A = 1.0
        if ap:
            b, a = dsp.allpass_coeffs(ap[0], ap[1], 96000.0); A = dsp.resp(b, a, dsp.zgrid(f, 96000.0))
        for inv in ((False, True) if polarity and o["invert"] else (False,)):
            G = E * A * (-1 if inv else 1)
            c = np.mean([_cost(loss(S * G, M)) for S, M in P], 0) + 0.08 * np.abs(T) + (0.3 if ap else 0.0) + (0.05 if inv else 0.0)
            i = int(np.argmin(c))
            if best is None or c[i] < best[0]:
                best = (float(c[i]), float(T[i]), inv, ap)
    _c, tau, inv, ap = best
    n = min(int(np.ceil(-tau / st - 1e-9)), int(o["max_ms"] / st + 1e-9)) if tau < 0 else 0; ds = n * st; sub_d = max(0.0, tau + ds)         # a whole number of steps for the speakers, the remainder for the subs
    if not o["sub_delay"]:
        sub_d = 0.0; ds = round(-tau / st) * st if tau < 0 else 0.0
    sub_d = min(d_max, round(sub_d / d_step) * d_step) if d_step else min(d_max, sub_d)
    prm = dict(delay_ms=round(sub_d, 4), invert=inv, allpass=[ap] if ap else [], spk_ms=round(ds, 4))
    r = {}
    for (n_, _H), (S, M) in zip(spk.items(), P):
        r[n_] = (float(np.max(loss(S, M))), float(np.max(loss(S * tweak(f, prm), M))))
    prm["loss"] = r; prm["before"] = max(x[0] for x in r.values()); prm["after"] = max(x[1] for x in r.values())
    return prm


def tweak(f, prm):
    """Correction of the subs relative to the speakers (delaying the speakers means advancing the subs)."""
    G = np.exp(-2j * np.pi * f * (prm["delay_ms"] - prm["spk_ms"]) / 1000) * (-1 if prm["invert"] else 1)
    for fr, q in prm["allpass"]:
        b, a = dsp.allpass_coeffs(fr, q, 96000.0); G = G * dsp.resp(b, a, dsp.zgrid(f, 96000.0))
    return G


def level_gap(f, sub, spk, o):
    """How much louder the subs are than the speakers around the crossover, dB (before the crossover filters)."""
    k = (f >= o["fc"] / 1.5) & (f <= o["fc"] * 1.5); p = lambda H: 10 * np.log10(np.mean(np.abs(H[k]) ** 2))
    return float(p(sub) - np.mean([p(H) for H in spk.values()]))


def apply(params, prm, shared=False):
    """Add a common correction to the parameters of every sub. shared: put the all-pass into the shared filters (on the input) and save room on the outputs."""
    if shared and prm["allpass"]:
        from .optimizer import common_of, with_common
        c = common_of(params) or dict(allpass=[], peq=[]); params = with_common(params, dict(c, allpass=list(c["allpass"]) + list(prm["allpass"]))); prm = dict(prm, allpass=[])
    return [dict(p, delay_ms=round(p["delay_ms"] + prm["delay_ms"], 3), invert=bool(p["invert"]) != bool(prm["invert"]), allpass=list(p["allpass"]) + [tuple(x) for x in prm["allpass"]]) for p in params]
