"""Generic EQ: a description of any equalizer, with its number of bands, limits and steps.

For those without a miniDSP: a subwoofer with its own app, a receiver, another processor.
The search runs over values that can really be set on the device instead of rounding the result at the end.
"""
from __future__ import annotations

import copy
import math

import numpy as np

DEFAULT = dict(enabled=False, name="Generic EQ", n_peq=5, f_min=20.0, f_max=200.0, f_step=1.0, f_list="",
               g_min=-12.0, g_max=6.0, g_step=0.5, width="Q", q_min=0.5, q_max=10.0, q_step=0.1,
               delay_max=10.0, delay_step=0.1, polarity=True, n_ap=0, trim_min=-12.0, trim_max=0.0, trim_step=0.5, hpf=False, n_shared=0, lt=False)

THIRD_OCT = "20 25 31.5 40 50 63 80 100 125 160 200"
PRESETS = {
    "Параметрический, 5 полос": {},
    "Параметрический, 10 полос": dict(n_peq=10, f_step=0.5, g_step=0.1),
    "Графический, 1/3 октавы": dict(n_peq=11, f_list=THIRD_OCT, q_min=4.3, q_max=4.3, q_step=0.0, g_step=0.5),
    "Только задержка и полярность": dict(n_peq=0),
}


def active(settings) -> dict | None:
    d = getattr(settings, "device", None)
    return {**DEFAULT, **d} if d and d.get("enabled") else None


def q_to_bw(q):
    """Q → bandwidth in octaves."""
    return 2 / math.log(2) * np.arcsinh(1 / (2 * np.asarray(q, float)))


def bw_to_q(bw):
    return 1 / (2 * np.sinh(math.log(2) / 2 * np.asarray(bw, float)))


def freqs(d) -> list[float]:
    txt = str(d.get("f_list") or "").replace(";", " ").replace(",", " ")
    return sorted(float(x) for x in txt.split())


def check(d):
    """Check the description of a device; an error is a ValueError with a clear text."""
    if not 0 <= d["n_peq"] <= 20 or not 0 <= d["n_ap"] <= 4:
        raise ValueError("Generic EQ: полос PEQ — от 0 до 20, all-pass — от 0 до 4")
    for a, b, t in (("f_min", "f_max", "частота"), ("q_min", "q_max", "добротность или ширина"),
                    ("g_min", "g_max", "усиление"), ("trim_min", "trim_max", "уровень саба")):
        if d[a] > d[b]:
            raise ValueError(f"Generic EQ, {t}: «от» больше, чем «до»")
    if d["q_min"] <= 0 or d["f_min"] <= 0:
        raise ValueError("Generic EQ: частота и добротность должны быть больше нуля")
    if any(d[k] < 0 for k in ("f_step", "g_step", "q_step", "delay_step", "trim_step", "delay_max")):
        raise ValueError("Generic EQ: шаг и задержка не могут быть отрицательными")
    if d["g_min"] > 0 or d["g_max"] < 0:
        raise ValueError("Generic EQ: усиление должно включать 0 дБ")
    try:
        freqs(d)
    except ValueError:
        raise ValueError("Generic EQ: в списке частот должны быть только числа") from None


def limit(c, d, s):
    """Limits of a sub cut down to what the device can do (the smaller of the two)."""
    c = copy.copy(c)
    c.n_peq = min(c.n_peq, d["n_peq"]); c.n_ap = min(c.n_ap, d["n_ap"])
    c.max_boost = min(c.max_boost, d["g_max"]); c.max_cut = min(abs(c.max_cut), -d["g_min"])
    c.delay_max = min(c.delay_max, d["delay_max"])
    c.gain_min = max(c.gain_min, d["trim_min"]); c.gain_max = max(c.gain_min, min(c.gain_max, d["trim_max"]))
    q0, q1 = (d["q_min"], d["q_max"]) if d["width"] == "Q" else (float(bw_to_q(d["q_max"])), float(bw_to_q(d["q_min"])))
    for a, b in (("peq_q_min", "peq_q_max"), ("ap_q_min", "ap_q_max")):
        lo, hi = max(getattr(c, a), q0), min(getattr(c, b), q1)
        if lo > hi:                      # the limits do not overlap: the device wins
            lo, hi = q0, q1
        setattr(c, a, lo); setattr(c, b, hi)
    fl = freqs(d)
    f0, f1 = (min(fl), max(fl)) if fl else (d["f_min"], d["f_max"])
    c.peq_f_min = max(c.peq_f_min or s.f_lo, f0); c.peq_f_max = min(c.peq_f_max or s.f_hi, f1)
    c.ap_f_min = max(c.ap_f_min or s.f_lo, d["f_min"]); c.ap_f_max = min(c.ap_f_max or min(s.f_hi * 1.5, 250.0), d["f_max"])
    if not d["hpf"]:
        c.subsonic_hz = 0.0
    if not d.get("lt"):
        c.lt = None
    return c


def grid(x, step, lo, hi):
    """Round to the step without leaving the limits."""
    if step <= 0:
        return np.clip(x, lo, hi)
    a, b = np.ceil(lo / step - 1e-9) * step, np.floor(hi / step + 1e-9) * step
    return np.clip(np.round(x / step) * step, a, b) if a <= b else np.clip(x, lo, hi)


def make_snap(prob, d):
    """A function X → X with the nearest values that can be set on the device."""
    fl = np.array(freqs(d)); lo, hi = prob.lo, prob.hi

    def snap_q(x, a, b):
        if d["width"] == "Q":
            return grid(x, d["q_step"], a, b)
        return bw_to_q(grid(q_to_bw(x), d["q_step"], float(q_to_bw(b)), float(q_to_bw(a))))

    def snap(X):
        one = X.ndim == 1
        X = np.atleast_2d(X).copy()
        for o, nap, npq in prob.layout:
            if hi[o] > lo[o]:
                X[:, o] = grid(X[:, o], d["delay_step"], lo[o], hi[o])
            if hi[o + 2] > lo[o + 2]:
                X[:, o + 2] = grid(X[:, o + 2], d["trim_step"], lo[o + 2], hi[o + 2])
            for k in range(nap):
                i = o + 3 + 2 * k
                X[:, i] = grid(X[:, i], d["f_step"], lo[i], hi[i]); X[:, i + 1] = snap_q(X[:, i + 1], lo[i + 1], hi[i + 1])
            i0 = o + 3 + 2 * nap
            for k in range(npq):
                i = i0 + 3 * k
                if len(fl):
                    ok = fl[(fl >= lo[i] - 1e-6) & (fl <= hi[i] + 1e-6)]
                    X[:, i] = ok[np.argmin(np.abs(np.log(X[:, i][:, None] / ok[None])), 1)]
                else:
                    X[:, i] = grid(X[:, i], d["f_step"], lo[i], hi[i])
                X[:, i + 1] = grid(X[:, i + 1], d["g_step"], lo[i + 1], hi[i + 1])
                X[:, i + 2] = snap_q(X[:, i + 2], lo[i + 2], hi[i + 2])
            if len(fl) and npq > 1:
                # a graphic equalizer has one slider per frequency: repeats are set to zero
                F = X[:, i0:i0 + 3 * npq:3]
                for k in range(1, npq):
                    dup = (np.abs(F[:, :k] - F[:, k:k + 1]) < 1e-6).any(1)
                    X[dup, i0 + 3 * k + 1] = 0.0
        return X[0] if one else X
    return snap


def describe(d) -> str:
    fl = freqs(d)
    f = f"{len(fl)} фиксированных частот" if fl else f"{d['f_min']:g}–{d['f_max']:g} Гц"
    return (f"{d['name']}: {d['n_peq']} PEQ, {f}, {d['g_min']:+g}…{d['g_max']:+g} дБ шаг {d['g_step']:g}, "
            f"задержка до {d['delay_max']:g} мс")


def table(subs, params, cons, d) -> str:
    """Settings to type in by hand: one line per band."""
    from .optimizer import common_of, fold
    t = []; com = common_of(params)
    if com and not d.get("n_shared"):
        params, com = fold(params), None
    if com:
        t.append("Общее для всех сабов")
        t += [f"  All-pass {k}: {f:g} Гц, Q {q:.2f}" for k, (f, q) in enumerate(com["allpass"], 1)]
        t += [f"  PEQ {k}: {f:g} Гц, {g:+g} дБ, Q {q:.2f} ({float(q_to_bw(q)):.2f} окт.)" for k, (f, g, q) in enumerate(sorted(com["peq"]), 1)]
    for s, p, c in zip(subs, params, cons):
        t.append(f"{s['name']}")
        t.append(f"  Задержка: {p['delay_ms']:g} мс · полярность: {'180°' if p['invert'] else '0°'} · уровень: {p.get('gain_db', 0):+g} дБ")
        if c.subsonic_hz:
            t.append(f"  Сабсоник: {c.subsonic_hz:g} Гц {c.subsonic_kind}")
        if c.lt:
            t.append(f"  Linkwitz transform: {c.lt[0]:g} Гц, Q {c.lt[1]:g} → {c.lt[2]:g} Гц, Q {c.lt[3]:g}")
        for k, (f, q) in enumerate(p["allpass"], 1):
            t.append(f"  All-pass {k}: {f:g} Гц, Q {q:.2f}")
        for k, (f, g, q) in enumerate(sorted(p["peq"]), 1):
            t.append(f"  PEQ {k}: {f:g} Гц, {g:+g} дБ, Q {q:.2f} ({float(q_to_bw(q)):.2f} окт.)")
        if not p["peq"]:
            t.append("  PEQ: не нужен")
    return "\n".join(t)
