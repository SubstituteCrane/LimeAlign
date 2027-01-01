"""Optimization with feedback: upload → measure → compare with the prediction → correct the model → recompute.

The loop (one iteration):
 1. Upload the current filters to the miniDSP (automatically, or by hand if minidsp-rs is not connected).
 2. At the chosen positions measure each sub alone (the others are muted) and all of them together.
 3. Compare every measurement with the prediction. A measurement with filters gives the "real" response
    of the sub without filters: measurement / (response of the uploaded filters).
 4. If the difference is within the tolerance, the work is done. Otherwise:
    * at the measured positions the model is replaced with the new data;
    * "electrical" differences of the path (delay, level, polarity) found at the main seat
      are carried over to the other positions, because they do not depend on the place;
    * the optimizer goes on searching from the current parameters.
 5. Repeat. The result is always the filters that were uploaded and measured.

The hardware is passed as a rig object (see HardwareRig in the interface and SimRig in the tests):
    rig.upload(params, cons)      rig.solo(sid | None)      rig.measure(pid, label) -> (f, H)
    rig.move_to(pid) -> bool      rig.log(text)
"""
from __future__ import annotations

import copy
from dataclasses import dataclass

import numpy as np

from . import dsp
from . import optimizer as O
from .rew_io import Measurement


@dataclass
class FeedbackCfg:
    max_iter: int = 3
    tol_db: float = 1.0            # tolerance for the shape of the response (RMS, dB)
    positions: str = "mlp"         # 'mlp': the main seat only; 'all': all positions (the microphone is moved)
    reopt_generations: int = 100
    transfer_electrical: bool = True


class FeedbackStopped(Exception):
    pass


def _grid(s: O.OptSettings):
    return dsp.log_grid(max(s.f_lo, 15), s.f_hi, 48)


def flatness(f, H, s: O.OptSettings):
    L = dsp.smooth_db(f, H, s.smoothing)
    dev = L - O.target_curve(f, s)
    dev -= dev.mean()
    return float(np.sqrt(np.mean(dev ** 2)))


def compare(f, meas, pred, frac=12):
    """(RMS of the shape in dB, level shift, complex error in dB relative to the prediction)."""
    Lm, Lp = dsp.smooth_db(f, meas, frac), dsp.smooth_db(f, pred, frac)
    d = Lm - Lp
    off = float(np.median(d))
    rms = float(np.sqrt(np.mean((d - off) ** 2)))
    g = 10 ** (off / 20)
    cerr = 10 * np.log10(np.mean(np.abs(meas - pred * g) ** 2) / (np.mean(np.abs(pred * g) ** 2) + 1e-30) + 1e-12)
    return rms, off, float(cerr)


def electrical_delta(f, new, old, f_lo=25.0, f_hi=100.0):
    """Difference of the path that is the same at all positions: level (dB), delay (ms), polarity."""
    sel = (f >= f_lo) & (f <= f_hi)
    r = new[sel] / (old[sel] + 1e-30)
    w = np.abs(old[sel]) ** 2
    w = w / (w.sum() + 1e-30)
    level = float(10 * np.log10(np.sum(w * np.abs(r) ** 2) + 1e-30))
    ph = np.unwrap(np.angle(r))
    ff = f[sel]
    A = np.stack([np.ones_like(ff), -2 * np.pi * ff], 1) * np.sqrt(w)[:, None]
    coef, *_ = np.linalg.lstsq(A, ph * np.sqrt(w), rcond=None)
    phi0, dt = coef
    phi0 = (phi0 + np.pi) % (2 * np.pi) - np.pi
    flip = abs(phi0) > np.pi / 2
    return dict(level_db=level, delay_ms=float(dt * 1000), invert=bool(flip))


def apply_delta(m: Measurement, d: dict, new_id: str) -> Measurement:
    H = m.H * 10 ** (d["level_db"] / 20) * np.exp(-1j * 2 * np.pi * m.freq * d["delay_ms"] / 1000)
    if d["invert"]:
        H = -H
    meta = dict(m.meta); meta.update(origin="feedback-corrected", corrected_from=m.filename,
                                     correction=d)
    return Measurement(id=new_id, filename=m.filename + " [фидбэк-поправка]", freq=m.freq.copy(), H=H,
                       meta=meta, pos=m.pos, source=m.source, auto=False)


def run(project, rig, cfg: FeedbackCfg, start_params=None, progress=None, stop=None, on_data=None) -> dict:
    """on_data(kind, iteration, pid, sid, f, measured, predicted) feeds the live chart."""
    on_data = on_data or (lambda *a: None)
    progress = progress or (lambda text, frac: None)
    stop = stop or (lambda: False)
    s = copy.deepcopy(project.settings)
    subs = [x["id"] for x in project.subs]
    cons = project.cons_list()
    mlp = project.mlp_id()
    pids, mp = project.opt_inputs()
    if mlp not in pids:
        raise ValueError("нет замеров всех сабов на главном месте (MLP): сначала сделайте замеры")
    order = [mlp] + [p for p in pids if p != mlp]
    targets = [mlp] if cfg.positions == "mlp" else order

    def check():
        if stop():
            raise FeedbackStopped()

    prob = O.Problem(mp, pids, subs, mlp, cons, s, project.pos_weights())
    if start_params is None:
        progress("Начальная оптимизация…", 0.02)
        res = O.run(prob, stop=stop)
        params = res["params"]
    else:
        # the scenario may have been computed for another target level: fit the common gain to the current one
        params, _ = O.apply_level(prob, O.fit_params(prob, start_params))
    f = _grid(s)
    iters = []
    converged = False
    final_sum = {}
    for it in range(1, cfg.max_iter + 1):
        check()
        base = (it - 1) / cfg.max_iter
        progress(f"Итерация {it}: загрузка фильтров", base + 0.02)
        rig.upload(params, cons)
        rec = dict(iter=it, params=copy.deepcopy(params), subs={}, sums={}, corrections={})
        new_raw = {}
        for k, pid in enumerate(targets):
            check()
            if not rig.move_to(pid):
                raise FeedbackStopped()
            preds = []
            meas_parts = []
            for j, sid in enumerate(subs):
                check()
                progress(f"Итерация {it}: точка {project.pos(pid)['name']}, саб {project.sub(sid)['name']}",
                         base + (0.05 + 0.8 * (k + j / len(subs)) / len(targets)) / cfg.max_iter)
                rig.solo(sid)
                fm, Hm = rig.measure(pid, sid)
                M = dsp.interp_complex(fm, Hm, f)
                Fj = O.sub_filter(params[j], cons[j], f)
                old = dsp.interp_complex(mp[(pid, sid)].freq, mp[(pid, sid)].H, f)
                P = old * Fj
                rms, off, cerr = compare(f, M, P)
                rec["subs"][(pid, sid)] = dict(rms=rms, offset=off, cerr=cerr)
                on_data("sub", it, pid, sid, f, M, P)
                preds.append(P); meas_parts.append(M)
                raw = np.zeros(len(fm), complex)
                Ffull = O.sub_filter(params[j], cons[j], np.maximum(fm, 1e-3))
                ok = np.abs(Ffull) > 1e-3
                raw[ok] = Hm[ok] / Ffull[ok]
                new_raw[(pid, sid)] = (fm[ok], raw[ok])
                rig.log(f"{project.pos(pid)['name']} · {project.sub(sid)['name']}: форма {rms:.2f} дБ, "
                        f"уровень {off:+.1f} дБ, комплексная ошибка {cerr:.0f} дБ")
            rig.solo(None)
            check()
            fs_, Hs = rig.measure(pid, "sum")
            S = dsp.interp_complex(fs_, Hs, f)
            P = np.sum(preds, 0)
            rms, off, cerr = compare(f, S, P)
            _, _, coh = compare(f, S, np.sum(meas_parts, 0))
            rec["sums"][pid] = dict(rms=rms, offset=off, cerr=cerr, timing=coh,
                                    flat_meas=flatness(f, S, s), flat_pred=flatness(f, P, s))
            final_sum[pid] = (f, S, P)
            on_data("sum", it, pid, None, f, S, P)
            rig.log(f"{project.pos(pid)['name']} · все вместе: ровность замер {rec['sums'][pid]['flat_meas']:.2f} дБ / "
                    f"прогноз {rec['sums'][pid]['flat_pred']:.2f} дБ, расхождение формы {rms:.2f} дБ")
            if coh > -10:
                rig.log("Внимание: сумма отдельных замеров не совпадает с общим замером — "
                        "тайминг плавает между замерами (проверьте опорный канал).")
        # for single subs three things matter: the shape, the level relative to the other subs and the phase (the complex error
        # catches delay and polarity). A level shift common to all subs (other units, volume)
        # does not affect the result, so it is subtracted.
        common = float(np.mean([v["offset"] for v in rec["subs"].values()]))
        worst = max(max(v["rms"], abs(v["offset"] - common), 0.0 if v["cerr"] <= -15 else 99.0)
                    for v in rec["subs"].values())
        rec["common_offset_db"] = common
        worst_sum = max(v["rms"] for v in rec["sums"].values())
        rec["worst"] = worst; rec["worst_sum"] = worst_sum
        iters.append(rec)
        if worst <= cfg.tol_db and worst_sum <= cfg.tol_db:
            converged = True
            rig.log(f"Итерация {it}: замер совпадает с прогнозом — готово.")
            break
        if it == cfg.max_iter:
            rig.log("Достигнуто наибольшее число итераций: оставлены последние загруженные и замеренные фильтры.")
            break
        # --- correction of the model
        for j, sid in enumerate(subs):
            fm, raw = new_raw[(mlp, sid)]
            old_m = mp[(mlp, sid)]
            old_i = dsp.interp_complex(old_m.freq, old_m.H, f)
            new_i = dsp.interp_complex(fm, raw, f)
            d = electrical_delta(f, new_i, old_i)
            rec["corrections"][sid] = d
            rig.log(f"{project.sub(sid)['name']}: отличие тракта — задержка {d['delay_ms']:+.2f} мс, "
                    f"уровень {d['level_db']:+.1f} дБ" + (", полярность обратная" if d["invert"] else ""))
        for (pid, sid), (fm, raw) in new_raw.items():
            old = mp[(pid, sid)]
            project._n += 1
            m = Measurement(id=f"m{project._n}", filename=f"FB{it}-{project.pos(pid)['name']}-{project.sub(sid)['name']}",
                            freq=fm, H=raw, meta=dict(origin="feedback", iteration=it, has_phase=True,
                                                      timing_ref=old.meta.get("timing_ref", "acoustic")),
                            pos=pid, source=f"sub:{sid}", auto=False)
            old.excluded = True
            project.measurements.append(m)
        if cfg.transfer_electrical:
            for pid in pids:
                if pid in targets:
                    continue
                for sid in subs:
                    d = rec["corrections"][sid]
                    if abs(d["delay_ms"]) < 0.1 and abs(d["level_db"]) < 0.5 and not d["invert"]:
                        continue
                    old = mp[(pid, sid)]
                    project._n += 1
                    project.measurements.append(apply_delta(old, d, f"m{project._n}"))
                    old.excluded = True
        pids, mp = project.opt_inputs()
        s.restarts = 1                          # it starts from filters that already work
        prob = O.Problem(mp, pids, subs, mlp, cons, s, project.pos_weights())
        progress(f"Итерация {it}: пересчёт фильтров", base + 0.9 / cfg.max_iter)
        res = O.run(prob, stop=stop, start_params=params, generations=cfg.reopt_generations,
                    progress=lambda g, n, fv: progress(f"Итерация {it}: пересчёт фильтров, поколение {g} из {n}",
                                                      base + (0.9 + 0.1 * g / max(n, 1)) / cfg.max_iter))
        params = res["params"]
        on_data("params", it, mlp, None, f, None, None)
        check()
    pids, mp = project.opt_inputs()
    prob = O.handed(O.Problem(mp, pids, subs, mlp, cons, s, project.pos_weights()), params, fit=True)
    x = O.params_to_x(prob, params)
    m = prob.metrics(x[None]); base = prob.baseline()
    last = iters[-1]
    metrics = dict(flat=float(m["flat"][0]), stsv=float(m["stsv"][0]), eff=float(m["eff"][0]),
                   base_flat=base["flat"], base_stsv=base["stsv"], base_eff=base["eff"],
                   flat_meas=last["sums"][mlp]["flat_meas"], levels=[], near=O.reliability(prob, params))
    return dict(params=params, iterations=iters, converged=converged, metrics=metrics,
                positions=prob.pos_ids, final=final_sum)
