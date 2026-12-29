"""Оптимизация нескольких сабов: задержки, полярность, gain, all-pass и PEQ.

Собственная векторная дифференциальная эволюция на numpy (без scipy).
Модель: сумма комплексных откликов сабов в каждой точке, умноженных на фильтры.
"""
from __future__ import annotations

import copy
import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, asdict

import numpy as np

from . import device, dsp

FS_MODEL = 96000.0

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
    max_boost: float = 3.0        # дБ, предел подъёма суммарного PEQ (+gain)
    noboost_below: float = 0.0    # Гц: ниже этой частоты фильтры не поднимают (0 — нет)
    max_cut: float = 10.0         # дБ, глубина одного среза
    n_peq: int = 6
    n_ap: int = 2
    gain_min: float = -6.0
    gain_max: float = 0.0
    delay_max: float = 8.0        # мс
    subsonic_hz: float = 0.0      # 0 — нет; иначе учитывается в модели (не оптимизируется)
    subsonic_kind: str = "BW24"
    peq_f_min: float = 0.0        # Гц, диапазон частот PEQ (0 — по диапазону оптимизации)
    peq_f_max: float = 0.0
    peq_q_min: float = 0.5
    peq_q_max: float = 8.0
    ap_f_min: float = 0.0         # Гц, диапазон частот all-pass (0 — от нижней границы до 1.5× верхней)
    ap_f_max: float = 0.0
    ap_q_min: float = 0.3
    ap_q_max: float = 4.0
    lt: list | None = None        # Linkwitz transform [f0, Q0, fp, Qp]; только закрытый саб. Как и сабсоник, задан, а не ищется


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
    w_delay: float = 0.0          # штраф за задержку: 1.0 — каждая мс «стоит» как 0,1 дБ неровности
    f_lo: float = 20.0
    f_hi: float = 120.0
    target: str = "flat"          # 'flat' | 'house' | 'file' | 'points'
    target_pts: list | None = None    # кривая из файла: [[Гц, дБ], …]
    target_name: str = ""
    target_own: list | None = None    # своя кривая по точкам: [[Гц, дБ], …], между ними плавно
    tol_db: float = 3.0           # допуск ± вокруг целевой кривой
    tol_show: bool = True
    tol_hold: bool = False        # считать главным не ровность, а чтобы кривая не выходила за допуск
    n_common: int = 6             # сколько полос тратить на общий PEQ
    common: dict | None = None    # можно ли общий PEQ и до какой частоты: dict(n, f_max); ставит программа по «Оборудованию»
    use_zone: bool = False        # считать и по дополнительным точкам карты зоны
    room_db: bool = True          # при Linkwitz transform опустить все сабы на величину подъёма: запас от цифрового перегруза
    house_db: float = 8.0
    house_corner: float = 60.0
    use_level: bool = False       # привести сумму на MLP к заданному уровню
    level_db: float = 75.0        # в единицах замеров (REW: дБ SPL; встроенные: дБ отн.)
    level_boost_max: float = 0.0  # насколько можно поднять общий уровень (цифровой подъём рискует перегрузом)
    smoothing: int = 12
    broadband_guard: float = 4.0  # дБ: запрет «изображать gain» широкими срезами PEQ
    generations: int = 400
    pop_factor: int = 8
    restarts: int = 1
    seed: int = 1
    mains: dict | None = None     # сведение с главными колонками (mains.py)
    device: dict | None = None    # Generic EQ: возможности и шаги устройства (device.py); None — miniDSP

    def effective(self):
        """Веса и переключатели с учётом режима."""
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
    """То, что задано раз и навсегда и не ищется: Linkwitz transform и сабсоник."""
    z = dsp.zgrid(f, fs); H = np.ones(len(f), complex)
    if c.lt:
        H = H * dsp.resp(*dsp.lt_coeffs(c.lt, fs), z)
    if c.subsonic_hz:
        for b, a in dsp.hp_sections(c.subsonic_hz, c.subsonic_kind, fs):
            H = H * dsp.resp(b, a, z)
    return H


def lt_gain(c: SubConstraint) -> float:
    """Наибольший подъём Linkwitz transform вместе с сабсоником, дБ."""
    f = dsp.log_grid(5, 200, 24); return max(0.0, float(20 * np.log10(np.abs(fixed_resp(c, f)).max()))) if c.lt else 0.0


def eq_resp(eq: dict | None, f, fs: float = FS_MODEL):
    """Отклик набора all-pass и PEQ."""
    z = dsp.zgrid(f, fs); H = np.ones(len(f), complex)
    for fc, q in (eq or {}).get("allpass", ()):
        H = H * dsp.resp(*dsp.allpass_coeffs(fc, q, fs), z)
    for fc, g, q in (eq or {}).get("peq", ()):
        H = H * dsp.resp(*dsp.peq_coeffs(fc, g, q, fs), z)
    return H


def common_of(params) -> dict | None:
    """Общие фильтры всех сабов. Хранятся одинаковой копией у каждого саба: тогда любой прогноз учитывает их сам."""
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
    """Общие фильтры — в каждый саб: для устройств и настроек, где общего места нет."""
    c = common_of(params)
    return params if not c else [dict({k: v for k, v in p.items() if k != "common"}, allpass=list(p["allpass"]) + list(c["allpass"]), peq=list(p["peq"]) + list(c["peq"])) for p in params]


def sub_filter(p: dict, c: SubConstraint, f: np.ndarray, fs: float = FS_MODEL, with_hp=True):
    """Комплексный отклик фильтров одного выхода на частотах f."""
    H = np.exp(-1j * 2 * np.pi * f * p["delay_ms"] / 1000) * (-1.0 if p["invert"] else 1.0)
    H = H * 10 ** (p.get("gain_db", 0.0) / 20)
    H = H * eq_resp(p, f, fs)
    if p.get("common"):
        H = H * eq_resp(p["common"], f, fs)
    if with_hp and (c.subsonic_hz or c.lt):
        H = H * fixed_resp(c, f, fs)
    return H


class Problem:
    """Данные для оптимизации: H[pos, sub, f] на лог-сетке."""

    def __init__(self, meas_by_pos_sub: dict, pos_ids: list[str], sub_ids: list[str], mlp: str,
                 cons: list[SubConstraint], s: OptSettings):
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
                    raise ValueError(f"замер {m.filename} не покрывает диапазон {s.f_lo:g}–{s.f_hi:g} Гц")
                self.H[i, j] = dsp.interp_complex(m.freq, m.H, self.f)
        self.S = dsp.smoothing_matrix(self.f, s.smoothing)
        self.T = target_curve(self.f, s)
        self.z = dsp.zgrid(self.f, FS_MODEL)
        self.hp = np.ones((len(sub_ids), F), complex)
        for j, c in enumerate(cons):
            self.hp[j] = fixed_resp(c, self.f, FS_MODEL)
        self.common = None; self.Cc = np.ones(len(self.f), complex); self.flat_k = 1.0
        self.weights, self.toggles = s.effective()
        self._build_layout()

    # ---- параметры ----
    def _build_layout(self):
        t, s = self.toggles, self.s
        self.layout = []   # для каждого саба: (offset, n_ap, n_peq)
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
        self.lo = np.array(lo); self.hi = np.array(hi)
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
        """Общие фильтры на время расчёта постоянны: ищутся они отдельно (tune_common)."""
        self.common = eq; self.Cc = eq_resp(eq, self.f, FS_MODEL)

    def finish(self, x: np.ndarray) -> list[dict]:
        """Вектор поиска → готовые настройки: для Generic EQ — точно на шагах устройства."""
        if not self.dev:
            return with_common(round_params(self.decode(x)), self.common)
        out = round_params(self.decode(self.snap(x)), fine=True)
        for q in out:
            q["peq"] = [v for v in q["peq"] if abs(v[1]) > 1e-6]      # полосы с 0 дБ набирать не нужно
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

    # ---- оценка ----
    def _filters(self, X: np.ndarray):
        n = X.shape[0]; F = len(self.f)
        Fc = np.empty((n, len(self.cons), F), complex)
        Fm = np.empty((n, len(self.cons), F))
        for j, (o, nap, npq) in enumerate(self.layout):
            d = X[:, o]; pol = np.where(X[:, o + 1] > 0.5, -1.0, 1.0); g = 10 ** (X[:, o + 2] / 20)
            Hc = np.exp(-1j * 2 * np.pi * self.f[None, :] * d[:, None] / 1000) * (pol * g)[:, None]
            Hm = np.repeat(g[:, None], F, 1)
            for k in range(nap):
                b, a = dsp.allpass_coeffs(X[:, o + 3 + 2 * k], X[:, o + 4 + 2 * k], FS_MODEL)
                Hc = Hc * dsp.resp(b, a, self.z)
            for k in range(npq):
                i = o + 3 + 2 * nap + 3 * k
                b, a = dsp.peq_coeffs(X[:, i], X[:, i + 1], X[:, i + 2], FS_MODEL)
                r = dsp.resp(b, a, self.z); Hc = Hc * r; Hm = Hm * np.abs(r)
            Fc[:, j] = Hc * (self.hp[j] * self.Cc)[None, :]
            Fm[:, j] = Hm * np.abs(self.Cc)[None, :]
        return Fc, Fm

    def metrics(self, X: np.ndarray) -> dict:
        Fc, Fm = self._filters(X)
        tot = np.einsum("psf,nsf->npf", self.H, Fc)
        P = np.abs(tot) ** 2
        L = 10 * np.log10(P @ self.S.T + 1e-20)
        coh = np.einsum("psf,nsf->npf", np.abs(self.H), np.abs(Fc)) ** 2
        Lc = 10 * np.log10(coh @ self.S.T + 1e-20)
        dev = L[:, 0] - self.T[None, :]
        dev = dev - dev.mean(1, keepdims=True)
        flat = np.sqrt((dev ** 2).mean(1))
        band = self.band_cost(dev, flat) if self.s.tol_hold else None
        if self.s.use_zone and L.shape[1] > 1:        # зона: ровной должна быть вся область, у каждой точки свой уровень
            dz = L - self.T; dz = dz - dz.mean(2, keepdims=True); fz = np.sqrt((dz ** 2).mean(2))
            zone = (np.stack([self.band_cost(dz[:, k], fz[:, k]) for k in range(L.shape[1])], 1) if self.s.tol_hold else fz).mean(1)
        else:
            zone = None
        stsv = L.std(1).mean(1) if L.shape[1] > 1 else np.zeros(len(X))
        eff = (Lc - L).mean((1, 2))
        FdB = 20 * np.log10(np.maximum(Fm, 1e-9))
        return dict(flat=flat, stsv=stsv, eff=eff, FdB=FdB, L=L, goal=zone if zone is not None else band if band is not None else flat)

    def band_cost(self, dev, flat):
        """Штраф за выход из допуска; внутри ровность почти не важна, но при прочих равных лучше ровнее."""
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
            # важна только разница задержек между сабами: общая задержка вычитается при округлении
            D = X[:, [o for o, _, _ in self.layout]]
            pen += self.s.w_delay * 0.1 * (D.max(1) - D.min(1))
        wf, ws, we = self.weights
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
                    stsv=float(L.std(1).mean()) if L.shape[1] > 1 else 0.0,
                    eff=float((Lc - L).mean()))


def parallel_cost(cost, size):
    """Считать популяцию частями на нескольких ядрах (до 4 потоков; numpy отпускает GIL).
    Возвращает (функция, пул или None)."""
    k = min(4, os.cpu_count() or 1, size // 100)
    if k < 2:
        return cost, None
    pool = ThreadPoolExecutor(k)
    return (lambda X: np.concatenate(list(pool.map(cost, np.array_split(X, k))))), pool


def differential_evolution(cost, lo, hi, generations=400, pop_factor=8, seed=1, x0=None,
                           progress=None, stop=None, on_best=None, every=20):
    rng = np.random.default_rng(seed)
    D = len(lo); span = hi - lo
    free = span > 0
    NP = int(np.clip(pop_factor * max(free.sum(), 1), 24, 480))
    pop = lo + rng.random((NP, D)) * span
    if x0 is not None:
        pop[0] = x0
    fit = cost(pop)
    best = int(np.argmin(fit))
    shown = -1e9
    for gen in range(generations):
        if stop is not None and stop():
            break
        idx = np.array([rng.choice(NP, 3, replace=False) for _ in range(NP)])
        F = rng.uniform(0.5, 1.0, (NP, 1))
        mutant = pop[idx[:, 0]] + F * (pop[idx[:, 1]] - pop[idx[:, 2]])
        # «best/1» для части популяции ускоряет сходимость
        half = rng.random(NP) < 0.3
        mutant[half] = pop[best] + F[half] * (pop[idx[half, 1]] - pop[idx[half, 2]])
        cross = rng.random((NP, D)) < 0.85
        cross[np.arange(NP), rng.integers(0, D, NP)] = True
        trial = np.where(cross, mutant, pop)
        # отражение от границ
        trial = np.where(trial < lo, lo + (lo - trial) % np.where(span > 0, span, 1), trial)
        trial = np.where(trial > hi, hi - (trial - hi) % np.where(span > 0, span, 1), trial)
        trial = np.clip(trial, lo, hi)
        tf = cost(trial)
        better = tf <= fit
        pop[better] = trial[better]; fit[better] = tf[better]
        best = int(np.argmin(fit))
        if progress is not None and (gen % 5 == 0 or gen == generations - 1):
            progress(gen + 1, generations, float(fit[best]))
        # промежуточный результат: каждые `every` поколений, а если они медленные — раз в секунду
        if on_best is not None and ((gen + 1) % every == 0 or time.monotonic() - shown >= 1.0):
            shown = time.monotonic()
            on_best(pop[best].copy(), gen + 1, float(fit[best]))
    return pop[best].copy(), float(fit[best])


def round_params(params: list[dict], fine=False) -> list[dict]:
    """Округление для miniDSP; fine — почти без округления (шаг уже задан устройством)."""
    out = []
    dmin = min(p["delay_ms"] for p in params)
    if all(p["invert"] for p in params):      # все сабы перевёрнуты — это то же, что ни один
        params = [dict(p, invert=False) for p in params]
    nf, ng, nd = (3, 3, 4) if fine else (1, 1, 2)
    for p in params:
        out.append(dict(delay_ms=round(p["delay_ms"] - dmin, nd), invert=p["invert"],
                        gain_db=round(p["gain_db"], ng),
                        allpass=[(round(f, nf), round(q, 2)) for f, q in p["allpass"]],
                        peq=[(round(f, nf), round(g, ng), round(q, 2)) for f, g, q in p["peq"]]))
    return out


def fit_params(prob, params: list[dict]) -> list[dict]:
    """Подогнать готовые настройки под устройство (например, старый сценарий под Generic EQ)."""
    if not prob.s.common and common_of(params):
        params = fold(params)
    if not prob.dev:
        return copy.deepcopy(params)
    return prob.finish(np.clip(params_to_x(prob, params), prob.lo, prob.hi))


def params_to_x(prob: Problem, params: list[dict]) -> np.ndarray:
    """Готовые настройки → вектор поиска. Общие фильтры из них становятся постоянной частью prob."""
    prob.set_common(common_of(params))
    x = prob.encode_identity()
    for (o, nap, npq), p in zip(prob.layout, params):
        x[o] = p["delay_ms"]; x[o + 1] = 1.0 if p["invert"] else 0.0; x[o + 2] = p.get("gain_db", 0.0)
        for k, (f, q) in enumerate(p["allpass"][:nap]):
            x[o + 3 + 2 * k] = f; x[o + 4 + 2 * k] = q
        for k, (f, g, q) in enumerate(p["peq"][:npq]):
            i = o + 3 + 2 * nap + 3 * k; x[i] = f; x[i + 1] = g; x[i + 2] = q
    return x


def predict(parts: list, params: list[dict] | None, cons: list[SubConstraint], f: np.ndarray, with_hp=True):
    """Расчётная сумма сабов в точке: parts — замеры каждого саба в этой точке."""
    tot = np.zeros(len(f), complex)
    for j, m in enumerate(parts):
        H = np.interp(f, m.freq, m.H.real) + 1j * np.interp(f, m.freq, m.H.imag)
        if params is not None:
            H = H * sub_filter(params[j], cons[j], f, with_hp=with_hp)
        elif with_hp and (cons[j].subsonic_hz or cons[j].lt):
            H = H * sub_filter(identity_params(1)[0], cons[j], f, with_hp=True)
        tot += H
    return tot


def mlp_level(prob: Problem, params: list[dict]) -> float:
    """Средний уровень суммы на главном месте в диапазоне оптимизации, относительно целевой кривой
    (для house curve — уровень «полки» над точкой перегиба)."""
    m = prob.metrics(params_to_x(prob, params)[None])
    return float(np.mean(m["L"][0, 0] - prob.T))


def apply_level(prob: Problem, params: list[dict]):
    """Сдвинуть gain всех сабов одинаково, чтобы уровень на MLP совпал с целью.
    Форма АЧХ, STSV и гашение от общего сдвига не меняются. Возвращает (params, info)."""
    s = prob.s
    cur = mlp_level(prob, params)
    info = dict(level_before=cur, level=cur, level_target=None, level_short=0.0)
    if not s.use_level:
        return params, info
    need = s.level_db - cur
    d = float(np.clip(need, -20.0, max(0.0, s.level_boost_max)))
    dev = prob.dev
    if dev:                                # уровень — только в пределах и с шагом устройства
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
    """Поиск общего PEQ: он одинаково меняет все сабы, поэтому сумма в каждой точке просто умножается на него."""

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
        self.snap = device.make_snap(self, prob.dev) if prob.dev else (lambda X: X)

    def eq(self, x):
        x = self.snap(x); nf, ng = (3, 3) if self.p.dev else (1, 1)
        return dict(allpass=[], peq=[(round(float(x[i]), nf), round(float(x[i + 1]), ng), round(float(x[i + 2]), 2)) for i in range(3, len(x), 3) if abs(x[i + 1]) >= 0.05])

    def x0(self, eq):
        x = self.lo.copy(); x[3::3] = np.geomspace(self.lo[3], self.hi[3], self.n); x[4::3] = 0.0; x[5::3] = np.clip(1.5, self.lo[5], self.hi[5])
        for k, (f, g, q) in enumerate((eq or {}).get("peq", [])[:self.n]):
            x[3 + 3 * k:6 + 3 * k] = f, g, q
        return np.clip(x, self.lo, self.hi)

    def cost(self, X):
        X = self.snap(X); P = self.p; C = np.zeros((len(X), len(P.f)))
        for i in range(3, X.shape[1], 3):
            C += 20 * np.log10(np.abs(dsp.resp(*dsp.peq_coeffs(X[:, i], X[:, i + 1], X[:, i + 2], FS_MODEL), P.z)))
        dev = self.L[None] + (C @ P.S.T)[:, None, :] - P.T; dev = dev - dev.mean(2, keepdims=True)
        use = range(dev.shape[1]) if P.s.use_zone else (0,); out = np.zeros(len(X)); mid = (P.f >= 40) & (P.f <= 110)
        for k in use:
            fl = np.sqrt((dev[:, k] ** 2).mean(1)); out += (P.band_cost(dev[:, k], fl) if P.s.tol_hold else fl) / len(use)
        for j, c in enumerate(P.cons):          # предел подъёма — для суммы общего PEQ и своего
            F = self.FdB[j][None] + C; out += np.clip(F.max(1) - max(c.max_boost, float(self.FdB[j].max())) - 0.05, 0, None) * 5
            low = P.f < (c.noboost_below or 0)
            if low.any():
                out += np.clip(F[:, low].max(1) - max(0.5, float(self.FdB[j][low].max())), 0, None) * 5
            if P.s.broadband_guard > 0 and mid.any():
                out += np.clip(-F[:, mid].mean(1) - P.s.broadband_guard, 0, None) * 3
        return out


def tune_common(prob, params, G, seed, stop):
    """Подобрать общий PEQ под готовые фильтры сабов. All-pass в общей части (стык с колонками) сохраняется."""
    old = common_of(params); w = prob.s.common; cp = CommonProblem(prob, params, min(int(w["n"]), int(prob.s.n_common)), float(w.get("f_max") or 0))
    x, _f = differential_evolution(cp.cost, cp.lo, cp.hi, max(60, G), 10, seed, cp.x0(old), stop=stop)
    return with_common(params, dict(cp.eq(x), allpass=(old or {}).get("allpass", [])))


def run(prob: Problem, progress=None, stop=None, start_params=None, generations=None, snapshot=None, every=20) -> dict:
    """start_params — начать поиск от этих параметров (используется оптимизацией с фидбэком).

    С общим PEQ поиск идёт по шагам: свои фильтры сабов (главное — чтобы сабы не гасили друг друга и места не отличались),
    общий PEQ по сумме, уточнение своих фильтров с учётом общего, ещё раз общий."""
    s = prob.s; t0 = time.time(); runs = max(1, s.restarts); G = generations or s.generations
    use_c = bool(s.common) and s.n_common > 0 and int(s.common.get("n", 0)) > 0 and prob.toggles["peq"]
    if not use_c and start_params is not None and common_of(start_params) and not s.common:
        start_params = fold(start_params)       # общего места больше нет
    plan = [(0.3, 0.55), (1.0, 0.45)] if use_c and start_params is None else [(1.0, 1.0)]
    total = runs * sum(max(1, int(G * k)) for _w, k in plan); done = 0
    score = lambda prm: float(prob.cost(params_to_x(prob, prm)[None])[0])
    best, best_f = None, np.inf
    for r in range(runs):
        cur = start_params
        for step, (fk, part) in enumerate(plan):
            g_n = max(1, int(G * part)); x0 = prob.encode_identity(); prob.flat_k = fk
            if cur is not None:
                x0 = np.clip(params_to_x(prob, cur), prob.lo, prob.hi)
            else:
                prob.set_common(None)
            prog = snap = None
            if progress is not None:
                def prog(g, n, fv, d=done):
                    progress(d + g, total, min(fv, best_f))
            if snapshot is not None:
                def snap(x, g, fv, prev=best_f, d=done, early=fk < 1):
                    if fv > prev and not early:   # новый перезапуск пока хуже уже найденного — не показываем
                        return
                    eq = prob.common; prm, _ = apply_level(prob, prob.finish(x)); mm = prob.metrics(params_to_x(prob, prm)[None]); prob.set_common(eq)
                    snapshot(prm, d + g, float(mm["flat"][0]), float(mm["stsv"][0]))
            cost, pool = parallel_cost(prob.cost, int(np.clip(s.pop_factor * (prob.hi > prob.lo).sum(), 24, 480)))
            try:
                x, _fv = differential_evolution(cost, prob.lo, prob.hi, g_n, s.pop_factor, s.seed + r + 17 * step, x0=x0, progress=prog, stop=stop, on_best=snap, every=every)
            finally:
                if pool is not None:
                    pool.shutdown()
            prob.flat_k = 1.0; done += g_n; cand = [prob.finish(x)]
            if use_c:
                cand.append(tune_common(prob, cand[0], g_n // 2, s.seed + r, stop))
            for c in cand:
                v = score(c)
                if v < best_f:
                    best, best_f = c, v
            cur = cand[-1]
            if stop is not None and stop():
                break
        if stop is not None and stop():
            break
    params = best
    tot0 = np.sum(prob.H[0] * prob.hp, 0)
    base_level = float(np.mean(10 * np.log10(prob.S @ (np.abs(tot0) ** 2) + 1e-20) - prob.T))
    params, lvl = apply_level(prob, params)
    m = prob.metrics(params_to_x(prob, params)[None]); base = prob.baseline(); mid = (prob.f >= 40) & (prob.f <= 110)
    return dict(params=params, stopped=bool(stop is not None and stop()),
                metrics=dict(flat=float(m["flat"][0]), stsv=float(m["stsv"][0]), eff=float(m["eff"][0]),
                             base_flat=base["flat"], base_stsv=base["stsv"], base_eff=base["eff"],
                             levels=[float(m["FdB"][0, j][mid].mean()) for j in range(len(prob.cons))], seconds=round(time.time() - t0, 1),
                             level_before=base_level, level=lvl["level"], level_target=lvl["level_target"],
                             level_short=lvl["level_short"]),
                positions=prob.pos_ids)


def in_band(f, L, s: OptSettings):
    """Доля диапазона внутри допуска (0…1) и участки, где кривая вне него: [(от, до, наибольшее отклонение)]."""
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
