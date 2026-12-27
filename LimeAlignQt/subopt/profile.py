"""Профиль саба по замерам в ближнем поле: частота настройки порта и рекомендации."""
from __future__ import annotations

import numpy as np

from . import dsp


def analyze(cone=None, port=None, f_lo=12.0, f_hi=70.0) -> dict:
    """cone/port — Measurement или None. Fb: провал у диффузора (или пик у порта)."""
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
