"""Biquads (RBJ formulas), filter responses, smoothing."""
from __future__ import annotations

import numpy as np


def peq_coeffs(fc, gain_db, q, fs):
    A = 10 ** (np.asarray(gain_db) / 40)
    w0 = 2 * np.pi * np.asarray(fc) / fs
    al = np.sin(w0) / (2 * np.asarray(q)); c = np.cos(w0)
    b = np.stack([1 + al * A, -2 * c, 1 - al * A], -1)
    a = np.stack([1 + al / A, -2 * c, 1 - al / A], -1)
    return b, a


def allpass_coeffs(fc, q, fs):
    w0 = 2 * np.pi * np.asarray(fc) / fs
    al = np.sin(w0) / (2 * np.asarray(q)); c = np.cos(w0)
    b = np.stack([1 - al, -2 * c, 1 + al], -1)
    a = np.stack([1 + al, -2 * c, 1 - al], -1)
    return b, a


def highpass_coeffs(fc, q, fs):
    w0 = 2 * np.pi * fc / fs
    al = np.sin(w0) / (2 * q); c = np.cos(w0)
    b = np.array([(1 + c) / 2, -(1 + c), (1 + c) / 2])
    a = np.array([1 + al, -2 * c, 1 - al])
    return b, a


BW4_Q = (0.5411961, 1.3065630)   # 4th-order Butterworth = two biquads
LR4_Q = (0.7071068, 0.7071068)


def lt_coeffs(lt, fs):
    """Linkwitz transform: (f0, Q0) of a sealed sub → (fp, Qp). One biquad, the frequencies are prewarped."""
    f0, q0, fp, qp = (float(x) for x in lt); k = 2 * fs
    w0, wp = (k * np.tan(np.pi * f / fs) for f in (f0, fp))
    return tuple(np.array([k * k + w / q * k + w * w, 2 * (w * w - k * k), k * k - w / q * k + w * w]) for w, q in ((w0, q0), (wp, qp)))


def hp_qs(kind):
    return {"BW24": BW4_Q, "LR24": LR4_Q, "BW12": (0.7071068,)}[kind]


def hp_sections(fc, kind, fs):
    """Subsonic filter: a list of (b, a). kind: 'BW24' | 'BW12' | 'LR24'."""
    if not fc:
        return []
    return [highpass_coeffs(fc, q, fs) for q in hp_qs(kind)]


def resp(b, a, z):
    """b, a: (..., 3); z: (F,) -> (..., F)."""
    zi = 1 / z
    num = b[..., 0, None] + b[..., 1, None] * zi + b[..., 2, None] * zi ** 2
    den = a[..., 0, None] + a[..., 1, None] * zi + a[..., 2, None] * zi ** 2
    return num / den


def zgrid(f, fs):
    return np.exp(1j * 2 * np.pi * np.asarray(f) / fs)


def normalized(b, a):
    b = np.asarray(b, float); a = np.asarray(a, float)
    return b / a[0], a / a[0]


def log_grid(f_lo, f_hi, per_oct=48):
    n = int(np.ceil(np.log2(f_hi / f_lo) * per_oct)) + 1
    return np.geomspace(f_lo, f_hi, n)


def interp_complex(f_src, H_src, f_dst):
    return np.interp(f_dst, f_src, H_src.real) + 1j * np.interp(f_dst, f_src, H_src.imag)


def smoothing_matrix(f, frac_oct=12):
    lf = np.log2(f)
    S = (np.abs(lf[:, None] - lf[None, :]) <= 1 / (2 * frac_oct)).astype(float)
    return S / S.sum(1, keepdims=True)


def smooth_db(f, H, frac_oct=12):
    S = smoothing_matrix(f, frac_oct)
    return 10 * np.log10(S @ (np.abs(H) ** 2) + 1e-20)
