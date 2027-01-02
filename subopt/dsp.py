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


class Wave:
    """Fast responses of many PEQ and all-pass filters on a grid of frequencies that does not change.

    On the unit circle a biquad turned by one sample needs no complex powers. With R = 4·(sin²(w0/2) - sin²(w/2)) and
    I = sin(w0)·sin(w)/Q a PEQ is (R + j·I·A) / (R + j·I/A) and an all-pass is (R - j·I) / (R + j·I).
    This is the same filter as in peq_coeffs and allpass_coeffs, but nothing is lost to the subtraction of nearly equal numbers."""

    def __init__(self, f, fs):
        self.fs = fs; w = 2 * np.pi * np.asarray(f) / fs; k = 1e5       # k cancels out in the division; it keeps long products of small numbers away from zero
        self.h, self.s, self.k = 4 * k * np.sin(w / 2) ** 2, k * np.sin(w), 4 * k

    def _parts(self, fc, q):
        w0 = 2 * np.pi * fc / self.fs
        return (self.k * np.sin(w0 / 2) ** 2)[:, None] - self.h, np.sin(w0) / q

    def peq(self, X):
        """X: one row per candidate, columns fc, gain, Q, fc, gain, Q, … Returns the response of the whole chain, with a single division."""
        N = D = None
        for i in range(0, X.shape[1], 3):
            R, m = self._parts(X[:, i], X[:, i + 2]); A = 10 ** (X[:, i + 1] / 40); n = np.empty(R.shape, complex); d = np.empty(R.shape, complex)
            n.real = d.real = R; np.multiply((m * A)[:, None], self.s, out=n.imag); np.multiply((m / A)[:, None], self.s, out=d.imag)
            if N is None:
                N, D = n, d
            else:
                N *= n; D *= d
        N /= D; return N

    def allpass(self, X):
        """X: columns fc, Q, fc, Q, … The numerator is the mirror image of the denominator, so only one of them is needed."""
        N = None
        for i in range(0, X.shape[1], 2):
            R, m = self._parts(X[:, i], X[:, i + 1]); n = np.empty(R.shape, complex); n.real = R; np.multiply(-m[:, None], self.s, out=n.imag)
            if N is None:
                N = n
            else:
                N *= n
        N /= np.conj(N); return N


def absq(x):
    """Squared magnitude, without the square root that np.abs takes."""
    return x.real ** 2 + x.imag ** 2


def db10(x):
    """10·log10(x). The natural logarithm is the fast one in numpy."""
    return np.log(x) * (10 / np.log(10))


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


def interp_fine(f_src, H_src, f_dst):
    """Complex response between its points along a smooth curve (cubic), not along straight lines: for charts, where there are more points than in the file."""
    if len(f_src) < 3 or np.any(np.diff(f_src) <= 0):          # the same frequency twice in a file
        return interp_complex(f_src, H_src, f_dst)
    i = np.clip(np.searchsorted(f_src, f_dst) - 1, 0, len(f_src) - 2); h = f_src[i + 1] - f_src[i]; u = np.clip((f_dst - f_src[i]) / h, 0, 1); d = np.gradient(H_src, f_src)
    return (1 + 2 * u) * (1 - u) ** 2 * H_src[i] + u * (1 - u) ** 2 * h * d[i] + u * u * (3 - 2 * u) * H_src[i + 1] + u * u * (u - 1) * h * d[i + 1]


def smooth_view(f, H, frac_oct=12):
    """Smoothing for charts: a bell (Gaussian) instead of a window with sharp edges, as strong as smooth_db. f: a logarithmic grid."""
    if len(f) < 3:
        return smooth_db(f, H, frac_oct)
    s = 0.354 / frac_oct / np.log2(f[1] / f[0]); n = min(int(np.ceil(4 * s)), len(f) - 1); w = np.exp(-0.5 * (np.arange(-n, n + 1) / max(s, 1e-6)) ** 2); c = lambda x: np.convolve(x, w)[n:n + len(f)]
    return 10 * np.log10(c(absq(H)) / c(np.ones(len(f))) + 1e-20)


def smoothing_matrix(f, frac_oct=12):
    lf = np.log2(f)
    S = (np.abs(lf[:, None] - lf[None, :]) <= 1 / (2 * frac_oct)).astype(float)
    return S / S.sum(1, keepdims=True)


def smooth_db(f, H, frac_oct=12):
    S = smoothing_matrix(f, frac_oct)
    return 10 * np.log10(S @ (np.abs(H) ** 2) + 1e-20)
