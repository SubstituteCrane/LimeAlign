"""Bringing the subs to a common level.

The level of a sub is its mean energy in a band (40–80 Hz by default: above the port tuning, below the crossover).
In the near field the microphone hears only the cone and the room takes no part. At the same level close up
a larger cone is louder from afar: the correction is 20·lg(diameter) (Keele). At the main seat all this is already included, but so is the room.

The matching is stored in the project separately (project.trim, dB at the DSP output) and is added to the gain of the scenarios
during upload and export: the run does not know about it, because the measurements were already made with it."""
from __future__ import annotations

import numpy as np

from . import device, dsp

BAND = (40.0, 80.0)
GAIN_MAX = 6.0          # the program does not write more than this to the miniDSP


def level(f, H, band=BAND):
    """Mean level in the band, dB; None if the measurement does not cover it."""
    a, b = max(band[0], float(f[0])), min(band[1], float(f[-1]))
    if b < a * 1.25:
        return None
    g = dsp.log_grid(a, b, 48)
    return float(10 * np.log10(np.mean(np.interp(g, f, np.abs(H) ** 2)) + 1e-30))


def base_of(p, m, sid):
    """Which matching was set at the output when the measurement was made."""
    return float(m.meta.get("trim", p.trim.get(sid, 0.0)))


def from_project(p, mode, band=BAND):
    """Levels from the measurements already there: sub -> dB (reduced to zero gain at the output)."""
    out = {}
    for s in p.subs:
        sid = s["id"]
        m = (p.find(p.mlp_id(), f"sub:{sid}") if mode == "mlp" else
             next((x for x in p.measurements if x.source == f"nf_cone:{sid}" and not x.excluded), None))
        lv = level(m.freq, m.H, band) if m is not None else None
        if lv is not None:
            out[sid] = lv - base_of(p, m, sid)
    return out


def variants(p, levels, mode):
    """(corrected levels, {'cut': …, 'boost': …}) or (levels, None) if not all subs are measured.
    cut: turn the loud ones down to the quietest; boost: turn the quiet ones up to the loudest."""
    lv = dict(levels)
    cones = {s["id"]: float(s.get("cone_in") or 0) for s in p.subs}
    if mode == "near" and all(cones.values()):
        lv = {k: v + 20 * np.log10(cones[k] / 12.0) for k, v in lv.items()}
    if len(p.subs) < 2 or any(s["id"] not in lv for s in p.subs):
        return lv, None
    dev = device.active(p.settings)
    step = float(dev.get("trim_step") or 0.1) if dev else 0.1
    r = lambda x: round(round(x / step) * step, 2) + 0.0
    lo, hi = min(lv.values()), max(lv.values())
    return lv, dict(cut={k: r(lo - v) for k, v in lv.items()}, boost={k: r(hi - v) for k, v in lv.items()})


def shift_measurements(p):
    """Recompute the separate sub measurements for the current matching (it is only a level shift)."""
    n = 0
    for m in p.measurements:
        if m.source and m.source.startswith("sub:"):
            sid = m.source.split(":", 1)[1]
            d = p.trim.get(sid, 0.0) - base_of(p, m, sid)
            if abs(d) > 1e-6:
                m.H = m.H * 10 ** (d / 20); n += 1
            m.meta["trim"] = p.trim.get(sid, 0.0)
    drop_sums(p)
    return n


def drop_sums(p):
    """Common measurements cannot be shifted: the subs changed by different amounts."""
    for m in p.measurements:
        if m.source == "sum" and m.meta.get("trims", {}) != p.trim:
            m.excluded = True


def stale(p):
    """Sub measurements made with a different matching."""
    return [m for m in p.measurements if not m.excluded and m.source and m.source.startswith("sub:")
            and abs(base_of(p, m, m.source.split(":", 1)[1]) - p.trim.get(m.source.split(":", 1)[1], 0.0)) > 0.05]


def commit(p, gains, mode, in_dsp=True, shift=True):
    """Remember the matching. in_dsp=False: the levels were changed with the subs' own knobs, so there is nothing to add during upload."""
    subs = [m for m in p.measurements if m.source and m.source.startswith("sub:")]
    for m in subs:                              # record the level at which every measurement was made
        m.meta.setdefault("trim", p.trim.get(m.source.split(":", 1)[1], 0.0))
    for m in p.measurements:
        if m.source == "sum":
            m.meta.setdefault("trims", dict(p.trim))
    changed = any(abs(gains.get(s["id"], 0.0) - p.trim.get(s["id"], 0.0)) > 0.05 for s in p.subs)
    p.matched = dict(mode=mode, gains=dict(gains), in_dsp=in_dsp)
    if in_dsp:
        p.trim = {k: v for k, v in gains.items() if abs(v) > 1e-6}
        if shift:
            shift_measurements(p)
    else:
        if shift:
            for m in subs:
                sid = m.source.split(":", 1)[1]
                m.H = m.H * 10 ** ((gains.get(sid, 0.0) - m.meta["trim"]) / 20)
        for m in subs:
            m.meta["trim"] = 0.0
        p.trim = {}
        if changed:
            for m in p.measurements:
                if m.source == "sum":
                    m.excluded = True
    if changed:
        for s in p.scenarios:
            if not s.get("pending"):
                s["old_level"] = True
    return changed
