"""Sub profile from near-field measurements: port tuning frequency and recommendations."""
from __future__ import annotations

import numpy as np

from . import dsp


def analyze(cone=None, port=None, f_lo=12.0, f_hi=70.0) -> dict:
    """cone/port: Measurement or None. Fb: the dip at the cone (or the peak at the port)."""
    out = {"fb": None, "method": None}
    if cone is not None:
        f = dsp.log_grid(max(f_lo, cone.freq[0]), min(f_hi, cone.freq[-1]), 96)
        L = dsp.smooth_db(f, dsp.interp_complex(cone.freq, cone.H, f), 12)
        i = int(np.argmin(L))
        if 0 < i < len(f) - 1 and (np.median(L) - L[i]) > 3:
            out.update(fb=float(f[i]), method="провал у диффузора", depth_db=float(np.median(L) - L[i]))
    if out["fb"] is None and port is not None:
        f = dsp.log_grid(max(f_lo, port.freq[0]), min(f_hi, port.freq[-1]), 96)
        L = dsp.smooth_db(f, dsp.interp_complex(port.freq, port.H, f), 12)
        i = int(np.argmax(L))
        if 0 < i < len(f) - 1:
            out.update(fb=float(f[i]), method="пик у порта")
    if out["fb"]:
        fb = out["fb"]
        out["subsonic_hz"] = round(0.8 * fb, 1)
        out["noboost_below"] = round(1.25 * fb)
    return out


def cone_fit(cone, f_lo=11.0, f_hi=140.0) -> dict | None:
    """A sealed box at the cone is a second-order high-pass filter: (f0, Q0) from the shape of the roll-off.
    → dict(f0, q0, rms, slope): rms is how close the shape is, dB; slope is the steepness at the bottom, dB/oct."""
    if cone is None:
        return None
    f = dsp.log_grid(max(f_lo, cone.freq[0]), min(f_hi, cone.freq[-1]), 24)
    if f[-1] < f[0] * 3:
        return None
    L = dsp.smooth_db(f, dsp.interp_complex(cone.freq, cone.H, f), 12); F0 = np.geomspace(14, 110, 90)[:, None, None]; Q0 = np.linspace(0.35, 1.8, 59)[None, :, None]; x = f[None, None, :] / F0
    M = 20 * np.log10(x ** 2 / np.sqrt((1 - x ** 2) ** 2 + (x / Q0) ** 2)); e = L - M; e = e - e.mean(-1, keepdims=True); r = np.sqrt((e ** 2).mean(-1)); i, j = np.unravel_index(np.argmin(r), r.shape)
    f0 = float(F0[i, 0, 0]); k = f <= max(f[0] * 1.6, 0.75 * f0); slope = float(np.polyfit(np.log2(f[k]), L[k], 1)[0]) if k.sum() > 3 else 0.0
    return dict(f0=round(f0, 1), q0=round(float(Q0[0, j, 0]), 2), rms=float(r[i, j]), slope=slope)


def box_kind(cone) -> str | None:
    """What the box looks like from the measurement at the cone: 'ported', 'sealed', 'steep' (steep roll-off: a built-in filter) or None if unclear."""
    if cone is None:
        return None
    if analyze(cone).get("fb"):
        return "ported"
    r = cone_fit(cone)
    return None if r is None else "steep" if r["slope"] > 17 else "sealed" if r["rms"] < 1.5 else None
