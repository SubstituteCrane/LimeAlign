"""Bringing the subs to a common level.

In the near field the microphone hears only the cone and the room takes no part: the level is the mean energy at 40–80 Hz
(above the port tuning, below the crossover). At the same level close up a larger cone is louder from afar: the correction is 20·lg(diameter) (Keele).
At the main seat all this is already included, but so is the room. One room mode would decide the mean energy, and the sub that excites it more
would be turned down everywhere. So there the subs are compared frequency by frequency at 20–80 Hz, and the typical (median) difference counts.
Both bands are the usual ones: the project may have its own instead, one for each place of the microphone (project.bands).

The matching is stored in the project separately (project.trim, dB at the DSP output) and is added to the gain of the scenarios
during upload and export: the run does not know about it, because the measurements were already made with it."""
from __future__ import annotations

import numpy as np

from . import device, dsp

BAND = (40.0, 80.0)
USUAL = dict(near=BAND, mlp=(20.0, 80.0))
LIMITS = (10.0, 300.0)   # an own band stays within these
CLOSEST = 2 ** (1 / 3)   # and its edges this far apart: fewer frequencies cannot be compared
NARROW = 2 ** (2 / 3)    # below this one room peak covers most of the band
FADE = 12.0             # a sub quieter than its usual level by more than this does not play here: too low for it, or a dip
GAIN_MAX = 6.0          # the program does not write more than this to the miniDSP


def level(f, H, band=BAND):
    """Mean level in the band, dB; None if the measurement does not cover it."""
    a, b = max(band[0], float(f[0])), min(band[1], float(f[-1]))
    if b < a * 1.25:
        return None
    g = dsp.log_grid(a, b, 48)
    return float(10 * np.log10(np.mean(np.interp(g, f, np.abs(H) ** 2)) + 1e-30))


def own_band(p, mode):
    """The band the user chose for this place of the microphone, whether it is in use or not: dict(on, lo, hi)."""
    a, b = USUAL[mode]; return dict(dict(on=False, lo=a, hi=b), **p.bands.get(mode, {}))


def band_of(p, mode):
    """Where the subs are compared: the user's own band or the usual one."""
    x = own_band(p, mode); return (float(x["lo"]), float(x["hi"])) if x["on"] else USUAL[mode]


def read_bands(d):
    """Bands from a file; what makes no sense is left out."""
    out = {}
    for mode in USUAL:
        x = d.get(mode) if isinstance(d, dict) else None
        try:
            a, b = float(x["lo"]), float(x["hi"])
        except (KeyError, TypeError, ValueError):
            continue
        if LIMITS[0] <= a and b <= LIMITS[1] and b >= a * CLOSEST:
            out[mode] = dict(on=bool(x.get("on")), lo=a, hi=b)
    return out


def curve(f, H, band=USUAL["mlp"]):
    """Response at the frequencies of the band, dB, smoothed a little; nan where there is no measurement."""
    g = dsp.log_grid(*band, 48); k = (g >= f[0]) & (g <= f[-1]); out = np.full(len(g), np.nan)
    if k.sum() >= 16:
        out[k] = dsp.smooth_db(g[k], np.interp(g[k], f, np.abs(H)), 6)
    return out


def seat_levels(curves):
    """sub -> curve() to sub -> level, dB. The differences between the levels are the typical differences between the curves."""
    if not curves:
        return {}
    ids = list(curves); L = np.array([curves[i] for i in ids]); k = np.isfinite(L).all(0)
    if k.sum() < 16:
        return {}
    good = k & (L >= np.median(L[:, k], 1)[:, None] - FADE).all(0); k = good if good.sum() >= 16 else k
    L = L[:, k]; ref = L.mean(0); return {i: float(np.median(L[n] - ref) + np.median(ref)) for n, i in enumerate(ids)}


def base_of(p, m, sid):
    """Which matching was set at the output when the measurement was made."""
    return float(m.meta.get("trim", p.trim.get(sid, 0.0)))


def compare(responses, mode, band):
    """sub -> (f, H, dB to subtract) to sub -> level in the band, dB."""
    one = level if mode != "mlp" else curve; out = {i: (one(f, H, band), base) for i, (f, H, base) in responses.items()}
    out = {i: x - base for i, (x, base) in out.items() if x is not None}; return seat_levels(out) if mode == "mlp" else out


def from_project(p, mode, band=None):
    """Levels from the measurements already there: sub -> dB (reduced to zero gain at the output)."""
    out = {}
    for s in p.subs:
        sid = s["id"]
        m = (p.find(p.mlp_id(), f"sub:{sid}") if mode == "mlp" else
             next((x for x in p.measurements if x.source == f"nf_cone:{sid}" and not x.excluded), None))
        if m is not None:
            out[sid] = (m.freq, m.H, base_of(p, m, sid))
    return compare(out, mode, band or band_of(p, mode))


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
