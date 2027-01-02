"""Optimization of several subs: delays, polarity, gain, all-pass and PEQ.

An own vectorised differential evolution on numpy (no scipy).
The model: the sum of the complex responses of the subs at every position, multiplied by the filters.
"""
from __future__ import annotations

import copy
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, asdict, replace

import numpy as np

from . import device, dsp, pool
from .i18n import t2
from .polish import polish, polish_many

FS_MODEL = 96000.0
DEEP, DEEP_K = 4.0, 0.3      # dB: subs that cancel each other by more than this at the main seat waste power and hang on small details
TIME_K = 0.06                  # dB of cost per millisecond of smearing, when it is asked for
AP_GAIN = 0.12                # an all-pass that improves the score by less than this is dropped, when smearing matters
NEUTRAL_AP = (20000.0, 4.0)   # an unused all-pass: far above the bass, it does not touch the phase there

MODES = {
    "complex": "Комплексный",
    "stsv": "Только STSV",
    "phase": "Только фаза",
    "mlp": "Ровность MLP",
    "spl": "Макс. SPL",
    "custom": "Свой",
}


@dataclass
class SubConstraint:
    max_boost: float = 3.0        # dB, limit on the boost of the whole PEQ (+gain)
    noboost_below: float = 0.0    # Hz: filters do not boost below this frequency (0: no limit)
    max_cut: float = 10.0         # dB, depth of one cut
    n_peq: int = 6
    n_ap: int = 2
    gain_min: float = -6.0
    gain_max: float = 0.0
    delay_max: float = 8.0        # ms
    subsonic_hz: float = 0.0      # 0: none; otherwise it is part of the model (not optimized)
    subsonic_kind: str = "BW24"
    peq_f_min: float = 0.0        # Hz, frequency range of the PEQ (0: the range of the run)
    peq_f_max: float = 0.0
    peq_q_min: float = 0.5
    peq_q_max: float = 8.0
    ap_f_min: float = 0.0         # Hz, frequency range of the all-pass (0: from the lower edge to 1.5× the upper one)
    ap_f_max: float = 0.0
    ap_q_min: float = 0.3
    ap_q_max: float = 4.0
    lt: list | None = None        # Linkwitz transform [f0, Q0, fp, Qp]; only for a sealed sub. Like the subsonic, it is set, not searched


@dataclass
class OptSettings:
    mode: str = "complex"
    use_delay: bool = True
    use_polarity: bool = True
    use_allpass: bool = True
    use_peq: bool = True
    use_gain: bool = False
    w_flat: float = 1.0
    w_stsv: float = 0.5
    w_eff: float = 0.3
    w_delay: float = 0.0          # delay penalty: at 1.0 every ms "costs" as much as 0.1 dB of unevenness
    f_lo: float = 20.0
    f_hi: float = 120.0
    target: str = "flat"          # 'flat' | 'house' | 'file' | 'points'
    target_pts: list | None = None    # curve from a file: [[Hz, dB], …]
    target_name: str = ""
    target_own: list | None = None    # own curve by points: [[Hz, dB], …], smooth between them
    tol_db: float = 3.0           # tolerance ± around the target curve
    tol_show: bool = True
    tol_hold: bool = False        # what matters most is not flatness but that the curve stays within the tolerance
    n_common: int = 6             # how many bands to spend on the shared PEQ
    common: dict | None = None    # whether a shared PEQ is possible and up to which frequency: dict(n, f_max); the program sets it from Hardware
    use_zone: bool = False        # count the extra positions of the zone map too
    room_db: bool = True          # with a Linkwitz transform lower all subs by the amount of its boost: headroom against digital clipping
    house_db: float = 8.0
    house_corner: float = 60.0
    use_level: bool = False       # bring the sum at the main seat to a given level
    level_db: float = 75.0        # in the units of the measurements (REW: dB SPL; built-in: relative dB)
    level_boost_max: float = 0.0  # how much the common level may be raised (a digital boost risks clipping)
    smoothing: int = 12
    broadband_guard: float = 4.0  # dB: forbids imitating gain with wide PEQ cuts
    generations: int = 150
    pop_factor: int = 8
    restarts: int = 6             # independent searches; they run side by side on different cores
    use_time: bool = False        # do not smear the bass in time: an all-pass stays only when it clearly helps
    seed: int = 1
    mains: dict | None = None     # blend with the main speakers (mains.py)
    slots: int = 0                # how many filters one output of the device holds (0: no limit); the program sets it from Hardware
    device: dict | None = None    # Generic EQ: abilities and steps of the device (device.py); None: miniDSP

    def effective(self):
        """Weights and switches for the chosen mode."""
        w = (self.w_flat, self.w_stsv, self.w_eff)
        t = dict(delay=self.use_delay, polarity=self.use_polarity, allpass=self.use_allpass,
                 peq=self.use_peq, gain=self.use_gain)
        if self.mode == "stsv":
            w = (0.2, 1.0, 0.3)
        elif self.mode == "phase":
            w = (1.0, 0.5, 0.5); t.update(peq=False, gain=False)
        elif self.mode == "mlp":
            w = (1.0, 0.0, 0.3)
        elif self.mode == "spl":
            w = (0.3, 0.2, 1.0)
        dev = device.active(self)
        if dev and not dev["polarity"]:
            t["polarity"] = False
        return w, t


def target_curve(f, s: OptSettings):
    if s.target == "file" and s.target_pts:
        from .target import curve
        return curve(f, s.target_pts)
    if s.target == "points" and s.target_own:
        from .target import smooth
        return smooth(f, s.target_own)
    if s.target != "house":
        return np.zeros_like(f)
    return s.house_db * 0.5 * (1 - np.tanh(2 * np.log2(f / s.house_corner)))


def identity_params(n_subs: int) -> list[dict]:
    return [dict(delay_ms=0.0, invert=False, gain_db=0.0, allpass=[], peq=[]) for _ in range(n_subs)]


def fixed_resp(c: SubConstraint, f, fs: float = FS_MODEL):
    """What is set once and for all and is not searched: the Linkwitz transform and the subsonic."""
    z = dsp.zgrid(f, fs); H = np.ones(len(f), complex)
    if c.lt:
        H = H * dsp.resp(*dsp.lt_coeffs(c.lt, fs), z)
    if c.subsonic_hz:
        for b, a in dsp.hp_sections(c.subsonic_hz, c.subsonic_kind, fs):
            H = H * dsp.resp(b, a, z)
    return H


def lt_gain(c: SubConstraint) -> float:
    """Largest boost of the Linkwitz transform together with the subsonic, dB."""
    f = dsp.log_grid(5, 200, 24); return max(0.0, float(20 * np.log10(np.abs(fixed_resp(c, f)).max()))) if c.lt else 0.0


def eq_resp(eq: dict | None, f, fs: float = FS_MODEL):
    """Response of a set of all-pass and PEQ filters."""
    z = dsp.zgrid(f, fs); H = np.ones(len(f), complex)
    for fc, q in (eq or {}).get("allpass", ()):
        H = H * dsp.resp(*dsp.allpass_coeffs(fc, q, fs), z)
    for fc, g, q in (eq or {}).get("peq", ()):
        H = H * dsp.resp(*dsp.peq_coeffs(fc, g, q, fs), z)
    return H


def common_of(params) -> dict | None:
    """Shared filters of all subs. Stored as an identical copy with every sub: any prediction then takes them into account by itself."""
    c = params[0].get("common") if params else None
    return c if c and (c.get("allpass") or c.get("peq")) else None


def with_common(params, eq):
    out = []
    for p in params:
        q = {k: v for k, v in p.items() if k != "common"}
        if eq and (eq.get("allpass") or eq.get("peq")):
            q["common"] = dict(allpass=[tuple(x) for x in eq.get("allpass", [])], peq=[tuple(x) for x in eq.get("peq", [])])
        out.append(q)
    return out


def fold(params):
    """Shared filters into every sub: for devices and settings that have no shared place."""
    c = common_of(params)
    return params if not c else [dict({k: v for k, v in p.items() if k != "common"}, allpass=list(p["allpass"]) + list(c["allpass"]), peq=list(p["peq"]) + list(c["peq"])) for p in params]


def sub_filter(p: dict, c: SubConstraint, f: np.ndarray, fs: float = FS_MODEL, with_hp=True):
    """Complex response of the filters of one output at the frequencies f."""
    H = np.exp(-1j * 2 * np.pi * f * p["delay_ms"] / 1000) * (-1.0 if p["invert"] else 1.0)
    H = H * 10 ** (p.get("gain_db", 0.0) / 20)
    H = H * eq_resp(p, f, fs)
    if p.get("common"):
        H = H * eq_resp(p["common"], f, fs)
    if with_hp and (c.subsonic_hz or c.lt):
        H = H * fixed_resp(c, f, fs)
    return H


class Problem:
    """Data for a run: H[pos, sub, f] on a logarithmic grid."""

    keep = False            # True: something is locked by the user, so the delays and polarity must not be normalized

    def __init__(self, meas_by_pos_sub: dict, pos_ids: list[str], sub_ids: list[str], mlp: str,
                 cons: list[SubConstraint], s: OptSettings, pos_w: dict | None = None):
        if mlp not in pos_ids:
            raise ValueError("главное место (MLP) не выбрано или для него нет замеров всех сабов")
        self.pos_ids = [mlp] + [p for p in pos_ids if p != mlp]
        self.sub_ids = sub_ids
        self.cons = cons
        self.s = s
        self.f = dsp.log_grid(s.f_lo, s.f_hi, 48)
        F = len(self.f)
        self.H = np.zeros((len(self.pos_ids), len(sub_ids), F), complex)
        for i, p in enumerate(self.pos_ids):
            for j, sid in enumerate(sub_ids):
                m = meas_by_pos_sub[(p, sid)]
                if self.f[0] < m.freq[0] - 1e-6 or self.f[-1] > m.freq[-1] + 1e-6:
                    raise ValueError(t2(f"замер {m.filename} не покрывает диапазон {s.f_lo:g}–{s.f_hi:g} Гц", f"{m.filename} does not cover the range {s.f_lo:g}–{s.f_hi:g} Hz"))
                self.H[i, j] = dsp.interp_complex(m.freq, m.H, self.f)
        self.S = dsp.smoothing_matrix(self.f, s.smoothing)
        self.T = target_curve(self.f, s)
        self.wave = dsp.Wave(self.f, FS_MODEL)
        self.hp = np.ones((len(sub_ids), F), complex)
        for j, c in enumerate(cons):
            self.hp[j] = fixed_resp(c, self.f, FS_MODEL)
        self.common = None; self.Cc = np.ones(len(self.f), complex); self.flat_k = 1.0
        self.weights, self.toggles = s.effective()
        w = np.array([max(0.0, float((pos_w or {}).get(p, 1.0))) for p in self.pos_ids])
        self.pw = None if np.allclose(w, w[0]) or w.sum() <= 0 else w / w.sum()       # None: all seats matter equally
        self.time = self._time_grid() if s.use_time else None
        self._build_layout()

    def __getstate__(self):                  # on its way to another process: the function is made again there
        return {k: v for k, v in self.__dict__.items() if k != "snap"}

    def __setstate__(self, d):
        self.__dict__.update(d); self.snap = device.make_snap(self, self.dev) if self.dev else (lambda X: X)

    def _time_grid(self):
        """Matrix that turns the response at the main seat into its envelope in time."""
        f = self.f; lo, hi = f[0], f[-1]; a, b = max(lo * 1.3, lo + 3), hi / 1.3
        w = 0.5 - 0.5 * np.cos(np.pi * np.clip((f - lo) / (a - lo), 0, 1)); w *= 0.5 + 0.5 * np.cos(np.pi * np.clip((f - b) / (hi - b), 0, 1)); w *= np.gradient(f)
        t = np.arange(-0.15, 0.4, 0.4 / max(hi - lo, 40.0)); H = np.sum(self.H[0] * self.hp, 0); E = np.exp(2j * np.pi * np.outer(t, f)) * w
        e = np.abs(E @ H) ** 2; t0 = float((t * e).sum() / e.sum()); t = np.arange(t0 - 0.12, t0 + 0.3, 0.4 / max(hi - lo, 40.0))
        return t * 1000, (np.exp(2j * np.pi * np.outer(t, f)) * w).T

    def spread_ms(self, tot):
        """How long the bass at the main seat lasts: RMS width of its energy in time, ms."""
        t, E = self.time; e = np.abs(tot @ E) ** 2; e = e / (e.sum(1, keepdims=True) + 1e-30); m = (e * t).sum(1, keepdims=True)
        return np.sqrt((e * (t - m) ** 2).sum(1))

    def variant(self, cons):
        """The same data with other limits, for example without one all-pass."""
        q = copy.copy(self); q.cons = cons; q._build_layout(); return q

    def mean_pos(self, a):
        """Mean over the seats (axis 1), with their importance."""
        return a.mean(1) if self.pw is None else np.tensordot(a, self.pw, (1, 0))

    def spread_pos(self, L):
        """Difference between the seats, dB."""
        if L.shape[1] < 2:
            return np.zeros(len(L))
        if self.pw is None:
            return L.std(1).mean(1)
        m = self.mean_pos(L)[:, None]; return np.sqrt(self.mean_pos((L - m) ** 2)).mean(1)

    # ---- parameters ----
    def _build_layout(self):
        t, s = self.toggles, self.s
        self.layout = []   # for every sub: (offset, n_ap, n_peq)
        lo, hi = [], []
        off = 0
        for c in self.cons:
            nap = c.n_ap if t["allpass"] else 0
            npq = c.n_peq if t["peq"] else 0
            self.layout.append((off, nap, npq))
            lo += [0.0, 0.0, c.gain_min if t["gain"] else 0.0]
            hi += [c.delay_max if t["delay"] else 0.0, 1.0 if t["polarity"] else 0.0,
                   c.gain_max if t["gain"] else 0.0]
            af_lo = c.ap_f_min or s.f_lo; af_hi = c.ap_f_max or min(s.f_hi * 1.5, 250.0)
            pf_lo = c.peq_f_min or s.f_lo; pf_hi = c.peq_f_max or s.f_hi
            if af_hi <= af_lo or pf_hi <= pf_lo or c.ap_q_max < c.ap_q_min or c.peq_q_max < c.peq_q_min:
                raise ValueError("ограничения: верхняя граница диапазона меньше нижней")
            for _ in range(nap):
                lo += [af_lo, c.ap_q_min]; hi += [af_hi, c.ap_q_max]
            for _ in range(npq):
                lo += [pf_lo, -abs(c.max_cut), c.peq_q_min]; hi += [pf_hi, max(c.max_boost, 0.0), c.peq_q_max]
            off = len(lo)
        self.lo = np.array(lo); self.hi = np.array(hi); self.polarity = tuple(o + 1 for o, _a, _q in self.layout)
        self.dev = device.active(self.s)
        if self.dev:
            device.check(self.dev)
            if device.freqs(self.dev) and any(n for _, _, n in self.layout):
                fl = np.array(device.freqs(self.dev))
                for c, (_, _, n) in zip(self.cons, self.layout):
                    if n and not ((fl >= (c.peq_f_min or s.f_lo) - 1e-6) & (fl <= (c.peq_f_max or s.f_hi) + 1e-6)).any():
                        raise ValueError("Generic EQ: ни одна из фиксированных частот не попадает в диапазон")
        self.snap = device.make_snap(self, self.dev) if self.dev else (lambda X: X)

    def set_common(self, eq):
        """The shared filters are constant during a run: they are searched separately (tune_common)."""
        self.common = eq; self.Cc = eq_resp(eq, self.f, FS_MODEL)

    def finish(self, x: np.ndarray) -> list[dict]:
        """Search vector → ready settings: for a Generic EQ exactly on the steps of the device."""
        if not self.dev:
            return with_common(round_params(self.decode(x), keep=self.keep), self.common)
        out = round_params(self.decode(self.snap(x)), fine=True, keep=self.keep)
        for q in out:
            q["peq"] = [v for v in q["peq"] if abs(v[1]) > 1e-6]      # bands with 0 dB need not be typed in
        return with_common(out, self.common)

    def decode(self, x: np.ndarray) -> list[dict]:
        out = []
        for (o, nap, npq) in self.layout:
            p = dict(delay_ms=float(x[o]), invert=bool(x[o + 1] > 0.5), gain_db=float(x[o + 2]),
                     allpass=[(float(x[o + 3 + 2 * k]), float(x[o + 4 + 2 * k])) for k in range(nap)],
                     peq=[(float(x[o + 3 + 2 * nap + 3 * k]), float(x[o + 4 + 2 * nap + 3 * k]),
                           float(x[o + 5 + 2 * nap + 3 * k])) for k in range(npq)])
            out.append(p)
        return out

    # ---- scoring ----
    def _filters(self, X: np.ndarray):
        n = X.shape[0]; F = len(self.f); C = np.atleast_2d(self.Cc); Ca = np.abs(C)       # one shared response, or one per row while everything is tuned together
        Fc = np.empty((n, len(self.cons), F), complex)
        Fm = np.empty((n, len(self.cons), F))
        for j, (o, nap, npq) in enumerate(self.layout):
            d = X[:, o]; pol = np.where(X[:, o + 1] > 0.5, -1.0, 1.0); g = 10 ** (X[:, o + 2] / 20)
            ph = d[:, None] * (-2 * np.pi / 1000 * self.f); Hc = np.empty((n, F), complex); Hc.real = np.cos(ph); Hc.imag = np.sin(ph); Hc *= (pol * g)[:, None]
            i = o + 3 + 2 * nap; Fm[:, j] = g[:, None] * Ca
            if nap:                                  # an all-pass does not change the magnitude
                Hc *= self.wave.allpass(X[:, o + 3:i])
            if npq:
                R = self.wave.peq(X[:, i:i + 3 * npq]); Hc *= R; Fm[:, j] *= np.sqrt(dsp.absq(R))
            Fc[:, j] = Hc * (self.hp[j][None] * C)
        return Fc, Fm

    def smooth(self, P):
        """Smoothed level in dB. All curves go through the matrix as one table: many small products take several times longer."""
        return dsp.db10((P.reshape(-1, P.shape[-1]) @ self.S.T).reshape(P.shape) + 1e-20)

    def metrics(self, X: np.ndarray) -> dict:
        Fc, Fm = self._filters(X)
        tot = np.einsum("psf,nsf->npf", self.H, Fc)
        L = self.smooth(dsp.absq(tot))
        Lc = self.smooth(np.einsum("psf,nsf->npf", np.abs(self.H * self.hp), Fm) ** 2)
        dev = L[:, 0] - self.T[None, :]
        dev = dev - dev.mean(1, keepdims=True)
        flat = np.sqrt((dev ** 2).mean(1))
        band = self.band_cost(dev, flat) if self.s.tol_hold else None
        if self.s.use_zone and L.shape[1] > 1:        # zone: the whole area must be flat, every position has its own level
            dz = L - self.T; dz = dz - dz.mean(2, keepdims=True); fz = np.sqrt((dz ** 2).mean(2))
            zone = (np.stack([self.band_cost(dz[:, k], fz[:, k]) for k in range(L.shape[1])], 1) if self.s.tol_hold else fz); zone = self.mean_pos(zone)
        else:
            zone = None
        stsv = self.spread_pos(L)
        eff = (Lc - L).mean((1, 2)) if self.pw is None else self.mean_pos((Lc - L).mean(2))
        FdB = 2 * dsp.db10(np.maximum(Fm, 1e-9))
        return dict(flat=flat, stsv=stsv, eff=eff, FdB=FdB, L=L, deep=np.maximum(Lc[:, 0] - L[:, 0] - DEEP, 0.0).max(1), time=self.spread_ms(tot[:, 0]) if self.time else None, goal=zone if zone is not None else band if band is not None else flat)

    def band_cost(self, dev, flat):
        """Penalty for leaving the tolerance; inside it flatness hardly matters, but flatter is better, other things being equal."""
        e = np.maximum(np.abs(dev) - self.s.tol_db, 0.0)
        return 0.15 * flat + 1.5 * np.sqrt((e ** 2).mean(1)) + 0.4 * e.max(1)

    def cost(self, X: np.ndarray) -> np.ndarray:
        X = self.snap(X)
        m = self.metrics(X); FdB = m["FdB"]
        pen = np.zeros(len(X))
        mid = (self.f >= 40) & (self.f <= 110)
        for j, c in enumerate(self.cons):
            pen += np.clip(FdB[:, j].max(1) - c.max_boost - 0.05, 0, None) * 5
            if c.noboost_below:
                sel = self.f < c.noboost_below
                if sel.any():
                    pen += np.clip(FdB[:, j][:, sel].max(1) - 0.5, 0, None) * 5
            if not self.toggles["gain"] and self.s.broadband_guard > 0 and mid.any():
                pen += np.clip(-FdB[:, j][:, mid].mean(1) - self.s.broadband_guard, 0, None) * 3
        if self.s.w_delay > 0 and self.toggles["delay"]:
            # only the difference of delays between the subs matters: the common delay is subtracted during rounding
            D = X[:, [o for o, _, _ in self.layout]]
            pen += self.s.w_delay * 0.1 * (D.max(1) - D.min(1))
        if self.time:
            pen += TIME_K * m["time"]
        wf, ws, we = self.weights
        pen += DEEP_K * we * m["deep"]
        return wf * self.flat_k * m["goal"] + ws * m["stsv"] + we * m["eff"] + pen

    def encode_identity(self) -> np.ndarray:
        x = self.lo.copy()
        for (o, nap, npq) in self.layout:
            x[o] = 0.0; x[o + 1] = 0.0; x[o + 2] = 0.0
            for k in range(nap):
                x[o + 3 + 2 * k] = self.hi[o + 3 + 2 * k]; x[o + 4 + 2 * k] = 0.3
            for k in range(npq):
                i = o + 3 + 2 * nap + 3 * k; x[i] = 50.0; x[i + 1] = 0.0; x[i + 2] = 1.0
        return np.clip(x, self.lo, self.hi)

    def baseline(self) -> dict:
        Fc = np.ones((1, len(self.cons), len(self.f)), complex) * self.hp[None]
        tot = np.einsum("psf,nsf->npf", self.H, Fc)
        L = 10 * np.log10(np.einsum("npf,gf->npg", np.abs(tot) ** 2, self.S) + 1e-20)
        coh = np.einsum("psf,nsf->npf", np.abs(self.H), np.abs(Fc)) ** 2
        Lc = 10 * np.log10(coh @ self.S.T + 1e-20)
        dev = L[:, 0] - self.T[None]; dev -= dev.mean(1, keepdims=True)
        return dict(flat=float(np.sqrt((dev ** 2).mean())),
                    stsv=float(L.std(1).mean()) if L.shape[1] > 1 and self.pw is None else float(self.spread_pos(L)[0]),
                    eff=float((Lc - L).mean()) if self.pw is None else float(self.mean_pos((Lc - L).mean(2))[0]))


def candidates(factor, n) -> int:
    """How many candidates one generation holds for n parameters. More than 480 does not pay off, fewer than 24 do not mix."""
    return int(np.clip(factor * max(n, 1), 24, 480))


def free_params(cons, s) -> int:
    """How many numbers the search changes: the same count as in Problem, without building it."""
    _w, t = s.effective(); n = 0
    for c in cons:
        n += (t["delay"] and c.delay_max > 0) + bool(t["polarity"]) + (t["gain"] and c.gain_max > c.gain_min)
        n += c.n_ap * (1 + (c.ap_q_max > c.ap_q_min)) if t["allpass"] else 0
        n += c.n_peq * (2 + (c.peq_q_max > c.peq_q_min)) if t["peq"] else 0
    return int(n)


def parallel_cost(cost, size):
    """Compute the population in parts, on several cores if there are any (numpy releases the GIL).
    The parts depend only on the size of the population, so the result does not depend on the processor. Returns (function, pool or None)."""
    parts = min(4, size // 100); k = min(parts, pool.threads or pool.cores())
    if parts < 2:
        return cost, None
    if k < 2:
        return (lambda X: np.concatenate([cost(x) for x in np.array_split(X, parts)])), None
    ex = ThreadPoolExecutor(k)
    return (lambda X: np.concatenate(list(ex.map(cost, np.array_split(X, parts))))), ex


def triples(rng, n):
    """n random triples of different numbers below n, all triples equally likely, without a loop over candidates."""
    a, b, c = rng.integers(0, n, n), rng.integers(0, n - 1, n), rng.integers(0, n - 2, n)
    b += b >= a; lo, hi = np.minimum(a, b), np.maximum(a, b); c += c >= lo; c += c >= hi
    return np.stack([a, b, c], 1)


def differential_evolution(cost, lo, hi, generations=400, pop_factor=8, seed=1, x0=None,
                           progress=None, stop=None, on_best=None, every=20, crowd=None):
    rng = np.random.default_rng(seed)
    D = len(lo); span = hi - lo
    free = span > 0
    NP = candidates(pop_factor, int(free.sum()))
    pop = lo + rng.random((NP, D)) * span
    if x0 is not None:
        pop[0] = x0
    fit = cost(pop)
    best = int(np.argmin(fit))
    shown = -1e9
    for gen in range(generations):
        if stop is not None and stop():
            break
        idx = triples(rng, NP)
        F = rng.uniform(0.5, 1.0, (NP, 1))
        mutant = pop[idx[:, 0]] + F * (pop[idx[:, 1]] - pop[idx[:, 2]])
        # "best/1" for a part of the population speeds up convergence
        half = rng.random(NP) < 0.3
        mutant[half] = pop[best] + F[half] * (pop[idx[half, 1]] - pop[idx[half, 2]])
        cross = rng.random((NP, D)) < 0.85
        cross[np.arange(NP), rng.integers(0, D, NP)] = True
        trial = np.where(cross, mutant, pop)
        # reflection from the limits
        trial = np.where(trial < lo, lo + (lo - trial) % np.where(span > 0, span, 1), trial)
        trial = np.where(trial > hi, hi - (trial - hi) % np.where(span > 0, span, 1), trial)
        trial = np.clip(trial, lo, hi)
        tf = cost(trial)
        better = tf <= fit
        pop[better] = trial[better]; fit[better] = tf[better]
        best = int(np.argmin(fit))
        if progress is not None and (gen % 5 == 0 or gen == generations - 1):
            progress(gen + 1, generations, float(fit[best]))
        # intermediate result: every `every` generations, or once a second if they are slow
        if on_best is not None and ((gen + 1) % every == 0 or time.monotonic() - shown >= 1.0):
            shown = time.monotonic()
            on_best(pop[best].copy(), gen + 1, float(fit[best]))
    if crowd is not None:                  # the last generation, best first: starting points for the fine tuning
        crowd.extend(pop[np.argsort(fit, kind="stable")])
    return pop[best].copy(), float(fit[best])


def round_params(params: list[dict], fine=False, keep=False) -> list[dict]:
    """Rounding for the miniDSP; fine: almost no rounding (the step is already set by the device); keep: delays and polarity stay as they are."""
    out = []
    dmin = 0.0 if keep else min(p["delay_ms"] for p in params)
    if all(p["invert"] for p in params) and not keep:      # all subs inverted is the same as none
        params = [dict(p, invert=False) for p in params]
    nf, ng, nd = (3, 3, 4) if fine else (1, 1, 2)
    for p in params:
        out.append(dict(delay_ms=round(p["delay_ms"] - dmin, nd), invert=p["invert"],
                        gain_db=round(p["gain_db"], ng),
                        allpass=[(round(f, nf), round(q, 2)) for f, q in p["allpass"]],
                        peq=[(round(f, nf), round(g, ng), round(q, 2)) for f, g, q in p["peq"]]))
    return out


def fit_params(prob, params: list[dict]) -> list[dict]:
    """Fit ready settings to the device (for example an old scenario to a Generic EQ)."""
    if not prob.s.common and common_of(params):
        params = fold(params)
    if not prob.dev:
        return copy.deepcopy(params)
    prob = handed(prob, params, fit=True); prob = prob.variant([replace(c, n_ap=min(c.n_ap, len(p["allpass"]))) for c, p in zip(prob.cons, params)])      # no all-pass that was not there
    return prob.finish(np.clip(params_to_x(prob, params), prob.lo, prob.hi))


def handed(prob: Problem, params, limits=None, fit=False) -> Problem:
    """The same data where the PEQ gets the places of the all-pass filters that params does without.
    limits: what the user allows, one per sub (None: the limits of prob). fit: only as many places as the bands of params need.

    The number of filters of a sub stays the same, and a device never gets more PEQ bands than it has."""
    out = []
    for c, p in zip(limits or prob.cons, params):
        a = len(p["allpass"]); k = min(c.n_ap - a, len(p["peq"]) - c.n_peq) if fit else c.n_ap - a
        if prob.dev:
            k = min(k, prob.dev["n_peq"] - c.n_peq)
        elif prob.s.slots:                       # the Linkwitz transform sits among the same filters
            k = min(k, prob.s.slots - bool(c.lt) - c.n_peq - (0 if fit else a))
        k = max(k, 0); out.append(replace(c, n_ap=c.n_ap - k if fit else min(a, c.n_ap), n_peq=c.n_peq + k))
    return prob if out == list(prob.cons) else prob.variant(out)


def params_to_x(prob: Problem, params: list[dict]) -> np.ndarray:
    """Ready settings → search vector. The shared filters among them become a constant part of prob."""
    prob.set_common(common_of(params))
    x = prob.encode_identity()
    for (o, nap, npq), p in zip(prob.layout, params):
        x[o] = p["delay_ms"]; x[o + 1] = 1.0 if p["invert"] else 0.0; x[o + 2] = p.get("gain_db", 0.0)
        for k, (f, q) in enumerate(p["allpass"][:nap]):
            x[o + 3 + 2 * k] = f; x[o + 4 + 2 * k] = q
        for k in range(len(p["allpass"]), nap):
            x[o + 3 + 2 * k], x[o + 4 + 2 * k] = NEUTRAL_AP
        for k, (f, g, q) in enumerate(p["peq"][:npq]):
            i = o + 3 + 2 * nap + 3 * k; x[i] = f; x[i + 1] = g; x[i + 2] = q
    return x


def predict(parts: list, params: list[dict] | None, cons: list[SubConstraint], f: np.ndarray, with_hp=True, interp=dsp.interp_complex):
    """Computed sum of the subs at a position: parts are the measurements of each sub there. interp: how to read them between their points, interp_fine for charts."""
    tot = np.zeros(len(f), complex)
    for j, m in enumerate(parts):
        H = interp(m.freq, m.H, f)
        if params is not None:
            H = H * sub_filter(params[j], cons[j], f, with_hp=with_hp)
        elif with_hp and (cons[j].subsonic_hz or cons[j].lt):
            H = H * sub_filter(identity_params(1)[0], cons[j], f, with_hp=True)
        tot += H
    return tot


def mlp_level(prob: Problem, params: list[dict]) -> float:
    """Mean level of the sum at the main seat over the range of the run, relative to the target curve
    (for a house curve, the level of the shelf above the corner)."""
    m = prob.metrics(params_to_x(prob, params)[None])
    return float(np.mean(m["L"][0, 0] - prob.T))


def apply_level(prob: Problem, params: list[dict]):
    """Shift the gain of all subs equally so that the level at the main seat meets the target.
    The shape of the response, the seat spread and the cancellation do not change. Returns (params, info)."""
    s = prob.s; prob = handed(prob, params, fit=True)
    cur = mlp_level(prob, params)
    info = dict(level_before=cur, level=cur, level_target=None, level_short=0.0)
    if not s.use_level:
        return params, info
    need = s.level_db - cur
    d = float(np.clip(need, -20.0, max(0.0, s.level_boost_max)))
    dev = prob.dev
    if dev:                                # the level only within the limits and steps of the device
        g = [p.get("gain_db", 0.0) for p in params]
        d = float(np.clip(d, dev["trim_min"] - min(g), max(dev["trim_max"] - max(g), dev["trim_min"] - min(g))))
        if dev["trim_step"] > 0:
            d = round(np.trunc(d / dev["trim_step"] + (1e-9 if d > 0 else -1e-9)) * dev["trim_step"], 3)
    out = []
    for p in params:
        q = dict(p); q["gain_db"] = round(p.get("gain_db", 0.0) + d, 3 if dev else 1); out.append(q)
    info.update(level=mlp_level(prob, out), level_target=s.level_db, level_short=round(need - d, 1))
    return out, info


class CommonProblem:
    """Search for the shared PEQ: it changes all subs equally, so the sum at every position is simply multiplied by it."""

    def __init__(self, prob: Problem, params, n: int, f_max: float):
        self.p, self.n = prob, n; s = prob.s; x = params_to_x(prob, with_common(params, None))[None]; m = prob.metrics(x)
        self.L, self.FdB = m["L"][0], m["FdB"][0]; f1 = min(s.f_hi, f_max or s.f_hi); f0 = s.f_lo
        cut = min(abs(c.max_cut) for c in prob.cons); q0, q1 = max(c.peq_q_min for c in prob.cons), min(c.peq_q_max for c in prob.cons)
        up = max(0.0, min(c.max_boost for c in prob.cons))
        if prob.dev:
            f0, f1 = max(f0, min(c.peq_f_min or f0 for c in prob.cons)), min(f1, max(c.peq_f_max or f1 for c in prob.cons))
        if f1 <= f0 * 1.05 or n < 1:
            raise ValueError("общий PEQ: диапазон слишком узкий")
        self.lo = np.array([0.0, 0, 0] + [f0, -cut, min(q0, q1)] * n); self.hi = np.array([0.0, 0, 0] + [f1, up, max(q0, q1)] * n); self.layout = [(0, 0, n)]
        self.dev = prob.dev; self.snap = device.make_snap(self, prob.dev) if prob.dev else (lambda X: X)

    def eq(self, x):
        x = self.snap(x); nf, ng = (3, 3) if self.p.dev else (1, 1)
        return dict(allpass=[], peq=[(round(float(x[i]), nf), round(float(x[i + 1]), ng), round(float(x[i + 2]), 2)) for i in range(3, len(x), 3) if abs(x[i + 1]) >= 0.05])

    def x0(self, eq):
        x = self.lo.copy(); x[3::3] = np.geomspace(self.lo[3], self.hi[3], self.n); x[4::3] = 0.0; x[5::3] = np.clip(1.5, self.lo[5], self.hi[5])
        for k, (f, g, q) in enumerate((eq or {}).get("peq", [])[:self.n]):
            x[3 + 3 * k:6 + 3 * k] = f, g, q
        return np.clip(x, self.lo, self.hi)

    def cost(self, X):
        X = self.snap(X); P = self.p; C = dsp.db10(dsp.absq(P.wave.peq(X[:, 3:])))
        dev = self.L[None] + (C @ P.S.T)[:, None, :] - P.T; dev = dev - dev.mean(2, keepdims=True)
        use = range(dev.shape[1]) if P.s.use_zone else (0,); wz = P.pw if P.s.use_zone and P.pw is not None else np.full(dev.shape[1], 1 / len(use)); out = np.zeros(len(X)); mid = (P.f >= 40) & (P.f <= 110)
        for k in use:
            fl = np.sqrt((dev[:, k] ** 2).mean(1)); out += (P.band_cost(dev[:, k], fl) if P.s.tol_hold else fl) * wz[k]
        for j, c in enumerate(P.cons):          # the boost limit applies to the shared PEQ and the own one together
            F = self.FdB[j][None] + C; out += np.clip(F.max(1) - max(c.max_boost, float(self.FdB[j].max())) - 0.05, 0, None) * 5
            low = P.f < (c.noboost_below or 0)
            if low.any():
                out += np.clip(F[:, low].max(1) - max(0.5, float(self.FdB[j][low].max())), 0, None) * 5
            if P.s.broadband_guard > 0 and mid.any():
                out += np.clip(-F[:, mid].mean(1) - P.s.broadband_guard, 0, None) * 3
        return out


class JointProblem:
    """The subs' own filters and the shared PEQ as one vector, for the fine tuning at the end."""

    def __init__(self, prob: Problem, params):
        w = prob.s.common; com = common_of(params); self.p, self.dev = prob, prob.dev; self.c = CommonProblem(prob, params, min(int(w["n"]), int(prob.s.n_common)), float(w.get("f_max") or 0))
        self.ap = (com or {}).get("allpass", []); self.A = eq_resp(dict(allpass=self.ap), prob.f); self.D = len(prob.lo); self.lo, self.hi = np.concatenate([prob.lo, self.c.lo]), np.concatenate([prob.hi, self.c.hi]); self.polarity = prob.polarity
        self.start = np.concatenate([np.clip(params_to_x(prob, with_common(params, None)), prob.lo, prob.hi), self.c.x0(com)])
        a, b = prob.snap, self.c.snap; self.snap = (lambda X: np.concatenate([a(X[..., :self.D]), b(X[..., self.D:])], -1)) if self.dev else (lambda X: X)

    def cost(self, X):
        P = self.p; X = self.snap(X); Y = X[:, self.D:]; C = self.A * P.wave.peq(Y[:, 3:])
        old, snap = P.Cc, P.snap; P.Cc = C; P.snap = lambda Z: Z
        try:
            return P.cost(X[:, :self.D])
        finally:
            P.Cc, P.snap = old, snap

    def finish(self, x):
        return with_common(self.p.finish(self.snap(x)[:self.D]), dict(self.c.eq(x[self.D:]), allpass=self.ap))


def drop_allpass(prob, params, stop=None):
    """Remove every all-pass that does not clearly pay for itself. Returns (problem without them, params)."""
    best = float(prob.cost(params_to_x(prob, params)[None])[0]); again = True
    while again and not (stop is not None and stop()):
        again = False
        for j, p in enumerate(params):
            for k in range(len(p["allpass"])):
                q = [dict(v) for v in params]; q[j]["allpass"] = [v for i, v in enumerate(p["allpass"]) if i != k]
                sub = prob.variant([replace(c, n_ap=len(v["allpass"])) for c, v in zip(prob.cons, q)]); x, _f = polish(sub, np.clip(params_to_x(sub, q), sub.lo, sub.hi), stop); q = sub.finish(x); f = float(sub.cost(params_to_x(sub, q)[None])[0])
                if f <= best + AP_GAIN:
                    prob, params, best, again = sub, q, min(f, best), True
                    break
            if again:
                break
    return prob, params


def score(prob: Problem, params) -> float:
    return float(prob.cost(params_to_x(prob, params)[None])[0])


def use_idle(prob: Problem, params, stop=None):
    """Put every idle PEQ band where it helps most, then fine-tune everything. Never returns something worse than params."""
    x = np.clip(params_to_x(prob, params), prob.lo, prob.hi)
    for o, nap, npq in prob.layout:
        for i in range(o + 3 + 2 * nap, o + 3 + 2 * nap + 3 * npq, 3):
            if abs(x[i + 1]) < 0.05:
                C = np.stack([v.ravel() for v in np.meshgrid(np.geomspace(prob.lo[i], prob.hi[i], 24), (-8.0, -5.0, -3.0, -1.5, 1.5, 3.0), (1.0, 2.5, 6.0))], 1)
                X = np.repeat(x[None], len(C) + 1, 0); X[1:, i:i + 3] = np.clip(C, prob.lo[i:i + 3], prob.hi[i:i + 3]); x = X[int(np.argmin(prob.cost(X)))]
    q = prob.finish(polish(prob, x, stop)[0]); return min((params, q), key=lambda v: score(prob, v))


def loose(prob: Problem, params):
    """The same data for settings with any number of filters and outside any limits: (problem, vector)."""
    q = copy.copy(prob); q.layout = []; x = []; q.dev = None; q.snap = lambda X: X
    for p in params:
        q.layout.append((len(x), len(p["allpass"]), len(p["peq"]))); x += [p["delay_ms"], 1.0 if p["invert"] else 0.0, p.get("gain_db", 0.0)] + [v for b in p["allpass"] for v in b] + [v for b in p["peq"] for v in b]
    q.set_common(common_of(params)); return q, np.array(x, float)


def snapped(prob: Problem, params):
    """Settings made by hand, moved to the nearest steps of a Generic EQ. A miniDSP takes them as they are."""
    if not prob.dev:
        return params
    q = prob.variant([replace(c, n_ap=len(p["allpass"]), n_peq=len(p["peq"])) for c, p in zip(prob.cons, params)]); q.keep = True; q.toggles = {k: True for k in prob.toggles}; q._build_layout()
    x = np.clip(params_to_x(q, params), q.lo, q.hi); return with_common(round_params(q.decode(q.snap(x)), fine=True, keep=True), common_of(params))


def evaluate(prob: Problem, params, near=True) -> dict:
    """The same figures as after a run, for settings made by hand."""
    q, x = loose(prob, params); return report(q, q.metrics(x[None]), reliability(q, params, x=x) if near else None)


def around(prob: Problem, params, locks):
    """A search that keeps the locked settings. locks, one per sub: dict(delay, invert, gain: bool, allpass, peq: [bool]).
    What the user has switched off among "what may change" stays too. The shared PEQ is constant."""
    s = prob.s; t = prob.toggles; q = copy.copy(prob); q.s = replace(s, n_common=0, use_time=False, use_level=s.use_level and not any(k["gain"] for k in locks)); q.keep = True
    n = lambda on, have, want: max(have, want) if on else have
    q.cons = [replace(c, n_ap=n(t["allpass"], len(p["allpass"]), min(c.n_ap, c.n_ap + c.n_peq - len(p["peq"]))), n_peq=n(t["peq"], len(p["peq"]), c.n_peq)) for c, p in zip(prob.cons, params)]      # a place that went to the PEQ is not free for an all-pass
    if q.dev:                                   # more bands than the device has: only what is there now
        q.cons = [replace(c, n_ap=max(len(p["allpass"]), min(c.n_ap, q.dev["n_ap"])), n_peq=max(len(p["peq"]), min(c.n_peq, q.dev["n_peq"]))) for c, p in zip(q.cons, params)]
    q.toggles = dict(t, allpass=True, peq=True); q._build_layout(); x = params_to_x(q, params); lo, hi = q.lo, q.hi

    def fix(i, k=1):
        lo[i:i + k] = hi[i:i + k] = x[i:i + k]
    for (o, nap, npq), p, k in zip(q.layout, params, locks):
        [fix(o + i) for i, a, b in ((0, "delay", "delay"), (1, "invert", "polarity"), (2, "gain", "gain")) if k[a] or not t[b]]
        [fix(o + 3 + 2 * i, 2) for i in range(nap) if i < len(p["allpass"]) and (k["allpass"][i] or not t["allpass"])]
        [fix(o + 3 + 2 * nap + 3 * i, 3) for i in range(npq) if i < len(p["peq"]) and (k["peq"][i] or not t["peq"])]
    if q.dev:
        q.snap = device.make_snap(q, q.dev)
    # a locked boost above the limit is the user's decision: without this the search would cut everything around it to get back under the limit
    own = [dict(p, gain_db=p["gain_db"] if k["gain"] or not t["gain"] else 0.0, allpass=[], peq=[b for b, z in zip(p["peq"], k["peq"]) if z or not t["peq"]]) for p, k in zip(params, locks)]
    v, y = loose(prob, own); F = v.metrics(y[None])["FdB"][0]; low = lambda c: q.f < c.noboost_below
    q.cons = [replace(c, max_boost=max(c.max_boost, float(F[j].max())), noboost_below=0.0 if c.noboost_below and low(c).any() and F[j][low(c)].max() > 0.5 else c.noboost_below) for j, c in enumerate(q.cons)]; return q


def fill(prob: Problem, params, locks, **kw) -> dict:
    """Search for everything that is not locked, starting from what is there now. The limits count from the level at which the locked gains stand:
    after a run with a target level all subs are shifted together, and that shift is not a boost or a cut."""
    fixed = [p["gain_db"] for p, k in zip(params, locks) if k["gain"] or not prob.toggles["gain"]]; up = max(fixed) if fixed else 0.0; nd = 3 if prob.dev else 1
    a = [dict(p, gain_db=p["gain_db"] - up) for p in params]; out = run(around(prob, a, locks), start_params=a, **kw); out["params"] = [dict(p, gain_db=round(p["gain_db"] + up, nd)) for p in out["params"]]
    out["metrics"] = dict(evaluate(prob, out["params"]), seconds=out["metrics"]["seconds"]); return out


def reliability(prob, params, n=80, x=None):
    """How the flatness at the main seat changes when the microphone is put back 5 to 10 cm away or the measurement repeats with small errors.

    Every sub gets its own small path change (0.2 ms, about 7 cm) and a smooth level error that grows from 0.4 dB at the bottom to 1 dB at the top."""
    rng = np.random.default_rng(3); f = prob.f; x = (params_to_x(prob, params) if x is None else x)[None]; H0 = prob.H; lf = np.log2(f); knots = np.arange(lf[0] - 0.5, lf[-1] + 0.5, 1 / 3); sd = 0.4 + 0.6 * (lf - lf[0]) / max(lf[-1] - lf[0], 1e-6); out = []
    Fc, _m = prob._filters(x); S = H0[0] * Fc[0]
    for _ in range(n):
        tot = 0
        for h in S:
            tot = tot + h * 10 ** (np.interp(lf, knots, rng.normal(0, 1, len(knots))) * sd / 20) * np.exp(-2j * np.pi * f * rng.normal(0, 0.2e-3))
        d = 10 * np.log10(prob.S @ np.abs(tot) ** 2 + 1e-20) - prob.T; d = d - d.mean(); out.append(float(np.sqrt((d ** 2).mean())))
    return float(np.mean(out)), float(np.percentile(out, 90))


def tune_common(prob, params, G, seed, stop):
    """Find the shared PEQ for ready sub filters. An all-pass in the shared part (blend with the speakers) is kept."""
    old = common_of(params); w = prob.s.common; cp = CommonProblem(prob, params, min(int(w["n"]), int(prob.s.n_common)), float(w.get("f_max") or 0))
    x, _f = differential_evolution(cp.cost, cp.lo, cp.hi, max(60, G), 10, seed, cp.x0(old), stop=stop)
    x, _f = polish(cp, x, stop)
    return with_common(params, dict(cp.eq(x), allpass=(old or {}).get("allpass", [])))


def _plan(use_c, start_params):
    """Steps of one search: (weight of flatness, part of the generations)."""
    return [(0.3, 0.55), (1.0, 0.45)] if use_c and start_params is None else [(1.0, 1.0)]


def _search(prob, r, start_params, G, use_c, stop=None, progress=None, snapshot=None, stage=None, every=20):
    """One independent search number r. Returns (settings, score).

    progress(generation, best score); snapshot(early, score, settings, generation, flatness, spread)."""
    s = prob.s; plan = _plan(use_c, start_params); cur = start_params; done = 0; best, best_f = None, np.inf
    for step, (fk, part) in enumerate(plan):
        g_n = max(1, int(G * part)); x0 = prob.encode_identity(); prob.flat_k = fk
        if cur is not None:
            x0 = np.clip(params_to_x(prob, cur), prob.lo, prob.hi)
        else:
            prob.set_common(None)
        prog = snap = None
        if progress is not None:
            def prog(g, n, fv, d=done):
                progress(d + g, min(fv, best_f))
        if snapshot is not None:
            def snap(x, g, fv, d=done, early=fk < 1):
                eq = prob.common; prm, _ = apply_level(prob, prob.finish(x)); mm = prob.metrics(params_to_x(prob, prm)[None]); prob.set_common(eq)
                snapshot(early, fv, prm, d + g, float(mm["flat"][0]), float(mm["stsv"][0]))
        cost, ex = parallel_cost(prob.cost, candidates(s.pop_factor, int((prob.hi > prob.lo).sum()))); crowd = []
        try:
            x, _fv = differential_evolution(cost, prob.lo, prob.hi, g_n, s.pop_factor, s.seed + r + 17 * step, x0=x0, progress=prog, stop=stop, on_best=snap, every=every, crowd=crowd)
        finally:
            if ex is not None:
                ex.shutdown()
        if stage is not None and step == len(plan) - 1:
            stage("polish")
        y, _fv = polish_many(prob, crowd, stop); prob.flat_k = 1.0; done += g_n; cand = [prob.finish(x), prob.finish(y)]
        if use_c:
            cand.append(tune_common(prob, cand[-1], g_n // 2, s.seed + r, stop))
            if step == len(plan) - 1:
                j = JointProblem(prob, cand[-1]); y, _fv = polish(j, j.start, stop); cand.append(j.finish(y))
        for c in cand:
            v = float(prob.cost(params_to_x(prob, c)[None])[0])
            if v < best_f:
                best, best_f = c, v
        cur = cand[-1]
        if stop is not None and stop():
            break
    return best, best_f


def _search_job(send, stop, prob, r, start_params, G, use_c, watch, every):
    """The same in a copy of the program."""
    return _search(prob, r, start_params, G, use_c, stop, lambda g, f: send("progress", g, f), (lambda *a: send("snapshot", *a)) if watch else None, lambda k: send("stage", k), every)


class _News:
    """Joins the reports of several searches into one: how much is done and the best settings so far."""

    def __init__(self, runs, per, progress, snapshot, stage, seen=np.inf):
        self.runs, self.per, self.cb = runs, per, (progress, snapshot, stage); self.gen = {}; self.low = self.seen = seen; self.ended = 0

    def __call__(self, r, kind, *a):
        progress, snapshot, stage = self.cb
        if kind == "progress":
            self.gen[r] = a[0]; self.low = min(self.low, a[1])
            if progress is not None:
                progress(sum(self.gen.values()), self.runs * self.per, self.low)
        elif kind == "stage":
            self.ended += 1
            if stage is not None and self.ended == self.runs:
                stage(a[0])
        elif snapshot is not None:                # the first steps of a search are judged differently: only one of the searches shows them
            early, fv, prm, _g, flat, stsv = a
            if early and (r or self.seen < np.inf) or not early and fv > self.seen:
                return
            self.seen = self.seen if early else fv; snapshot(prm, sum(self.gen.values()), flat, stsv)


def _find(prob, start_params, G, use_c, progress, stop, snapshot, every, stage, seen=np.inf):
    """All independent searches. Returns the best settings, or None when it was stopped before there were any.
    seen: the score of settings that are on the screen already; only better ones are shown."""
    s = prob.s; runs = max(1, s.restarts); per = sum(max(1, int(G * k)) for _w, k in _plan(use_c, start_params)); found = None; n = pool.workers(runs)
    if n:
        a = time.perf_counter(); prob.cost(np.repeat(prob.encode_identity()[None], candidates(s.pop_factor, int((prob.hi > prob.lo).sum())), 0))
        n = n if (time.perf_counter() - a) * per * runs > 1.5 else 0        # starting the copies takes about a second: a short run is quicker here
    if n:
        try:
            with pool.Pool(n) as p:
                found = p.run(_search_job, ((prob, r, start_params, G, use_c, snapshot is not None, every) for r in range(runs)), _News(runs, per, progress, snapshot, stage, seen), stop)
        except pool.Unavailable:
            found = None
    if found is None:
        news = _News(runs, per, progress, snapshot, stage, seen); found = []
        for r in range(runs):
            found.append(_search(prob, r, start_params, G, use_c, stop, lambda g, f: news(r, "progress", g, f), (lambda *a: news(r, "snapshot", *a)) if snapshot is not None else None, lambda k: news(r, "stage", k), every))
            if stop is not None and stop():
                break
    return min((x for x in found if x is not None and x[0] is not None), key=lambda x: x[1], default=(None, 0))[0]


def _no_smear(prob, params, *how):
    """Take out the all-pass filters that do not pay for themselves and give their places to the PEQ: first the freed bands go where they
    help most, then a new pass starts from there. Returns (problem, params, how many bands each sub got)."""
    G, use_c, progress, stop, snapshot, every, stage = how; limits = prob.cons; off = lambda: stop is not None and stop(); bands = lambda p: [q for _o, _a, q in p.layout]; had = bands(prob)

    def trade(p, v):
        p, v = drop_allpass(p, v, stop); w = handed(p, v, limits)
        return (w, use_idle(w, v, stop)) if sum(bands(w)) > sum(had) and not off() else (p, v)
    prob, params = trade(prob, params)
    if bands(prob) != had and not off():
        if stage is not None:
            stage("again")
        f = score(prob, params); more = _find(prob, params, G, use_c, progress, stop, snapshot, every, stage, f)
        if more is not None:
            p, v = trade(prob, more)
            if score(p, v) < f:
                prob, params = p, v
    return prob, params, [b - a for a, b in zip(had, bands(prob))]


def run(prob: Problem, progress=None, stop=None, start_params=None, generations=None, snapshot=None, every=20, stage=None) -> dict:
    """start_params: begin the search from these parameters (used by the feedback loop).

    With a shared PEQ the search goes in steps: the subs' own filters (above all, the subs must not cancel each other and the seats must be alike),
    the shared PEQ on the sum, the own filters again with the shared one in place, the shared one again. Fine tuning follows.
    The restarts are independent. They run side by side in copies of the program, or here one after another; the result is the same."""
    s = prob.s; t0 = time.time(); G = generations or s.generations
    use_c = bool(s.common) and s.n_common > 0 and int(s.common.get("n", 0)) > 0 and prob.toggles["peq"]
    if not use_c and start_params is not None and common_of(start_params) and not s.common:
        start_params = fold(start_params)       # there is no shared place any more
    if start_params is not None:
        prob = handed(prob, start_params, fit=True)
    best = _find(prob, start_params, G, use_c, progress, stop, snapshot, every, stage)
    if best is None:
        best = prob.finish(prob.encode_identity())
    params = best; moved = []
    if s.use_time and prob.toggles["allpass"]:
        prob, params, moved = _no_smear(prob, params, G, use_c, progress, stop, snapshot, every, stage)
    params, lvl = apply_level(prob, params); m = report(prob, prob.metrics(params_to_x(prob, params)[None]), reliability(prob, params), lvl, round(time.time() - t0, 1))
    return dict(params=params, stopped=bool(stop is not None and stop()), metrics=m, positions=prob.pos_ids, moved=moved)


def report(prob, m, near=None, lvl=None, seconds=0.0) -> dict:
    """Figures of a scenario. m: result of metrics for one candidate."""
    level = float(np.mean(m["L"][0, 0] - prob.T)); s = prob.s; aim = s.level_db if s.use_level else None
    lvl = lvl or dict(level=level, level_target=aim, level_short=round(max(0.0, aim - level), 1) if aim is not None else 0.0)
    tot0 = np.sum(prob.H[0] * prob.hp, 0); base_level = float(np.mean(10 * np.log10(prob.S @ (np.abs(tot0) ** 2) + 1e-20) - prob.T)); base = prob.baseline(); mid = (prob.f >= 40) & (prob.f <= 110)
    return dict(flat=float(m["flat"][0]), stsv=float(m["stsv"][0]), eff=float(m["eff"][0]), base_flat=base["flat"], base_stsv=base["stsv"], base_eff=base["eff"],
                levels=[float(m["FdB"][0, j][mid].mean()) for j in range(len(prob.cons))], seconds=seconds, level_before=base_level, level=lvl["level"], level_target=lvl["level_target"], level_short=lvl["level_short"], **({"near": near} if near else {}))


def in_band(f, L, s: OptSettings):
    """Part of the range within the tolerance (0…1) and the stretches where the curve is outside: [(from, to, largest deviation)]."""
    k = (f >= s.f_lo - 1e-6) & (f <= s.f_hi + 1e-6)
    if k.sum() < 2:
        return 1.0, []
    f, d = f[k], (L - target_curve(f, s))[k]; d = d - d.mean(); bad = np.abs(d) > s.tol_db + 0.02; out = []; i = 0
    while i < len(f):
        if bad[i]:
            j = i
            while j + 1 < len(f) and bad[j + 1]:
                j += 1
            out.append((float(f[i]), float(f[j]), float(d[i:j + 1][np.argmax(np.abs(d[i:j + 1]))]))); i = j
        i += 1
    return float(1 - bad.mean()), out
