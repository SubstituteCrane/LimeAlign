"""Checks of the measurements before a run."""
from __future__ import annotations

import numpy as np

from . import dsp

BANDS = [(15, 25), (25, 35), (35, 50), (50, 70), (70, 90), (90, 120)]


def band_levels(m, bands=BANDS):
    out = []
    for a, b in bands:
        sel = (m.freq >= a) & (m.freq < b)
        out.append(float(10 * np.log10(np.mean(np.abs(m.H[sel]) ** 2) + 1e-20)) if sel.any() else np.nan)
    return out


def run(project) -> list[dict]:
    """Returns a list of {'level': 'ok'|'warn'|'error', 'title', 'text'}."""
    items = []
    act = [m for m in project.measurements if not m.excluded]
    if not act:
        return [dict(level="warn", title="Нет замеров", text="Добавьте файлы на вкладке «Замеры».")]

    _, used = project.opt_inputs()
    org = {}
    for (pid, _sid), m in used.items():
        kind = "builtin" if m.meta.get("origin") in ("builtin", "feedback", "feedback-corrected") else "file"
        org.setdefault(kind, set()).add(project.pos(pid)["name"])
    if len(org) > 1:
        items.append(dict(level="error", title="Смешаны встроенные замеры и файлы REW",
                          text="Встроенные: " + ", ".join(sorted(org["builtin"])) + "; файлы: " + ", ".join(sorted(org["file"]))
                               + ". У них разные единицы уровня и разная опора тайминга, поэтому сравнение точек "
                                 "(STSV) неверно. Замерьте все точки одним способом."))
    unl = [m for m in act if not m.pos or not m.source]
    if unl:
        items.append(dict(level="warn", title=f"Без разметки: {len(unl)}",
                          text="Укажите точку и источник: " + ", ".join(m.filename for m in unl)))

    no_ref = [m for m in act if m.source and m.source.startswith(("sub:", "sum")) and not m.meta.get("timing_ref")]
    if no_ref:
        items.append(dict(level="error", title="Нет акустического референса",
                          text="Фаза этих замеров не согласована по времени, для оптимизации задержек они не годятся: "
                               + ", ".join(m.filename for m in no_ref)))
    no_ph = [m for m in act if not m.meta.get("has_phase", True) and m.source and m.source.startswith(("sub:", "sum"))]
    if no_ph:
        items.append(dict(level="error", title="Нет фазы", text="В файлах нет колонки фазы: " + ", ".join(m.filename for m in no_ph)))

    lv = {m.meta.get("sweep_dbfs") for m in act if m.meta.get("sweep_dbfs") is not None}
    if len(lv) > 1:
        items.append(dict(level="warn", title="Разный уровень свипа",
                          text="Замеры сняты с разным уровнем: " + ", ".join(f"{v:g} dBFS" for v in sorted(lv))
                               + ". Сравнение уровней между ними будет неверным."))
    dates = {m.meta.get("dated", "")[:12] for m in act if m.meta.get("dated")}
    if len(dates) > 1:
        items.append(dict(level="warn", title="Замеры из разных сессий",
                          text="Даты: " + "; ".join(sorted(dates)) + ". Если между сессиями менялись громкость или ручки сабов, данные несовместимы."))

    subs = project.subs
    mlp = project.mlp_id()
    if mlp and len(subs) >= 2:
        ms = {s["id"]: project.find(mlp, f"sub:{s['id']}") for s in subs}
        if all(ms.values()):
            ref = band_levels(ms[subs[0]["id"]])
            for s in subs[1:]:
                lvl = band_levels(ms[s["id"]])
                diff = [b - a for a, b in zip(ref, lvl)]
                big = [f"{BANDS[i][0]}–{BANDS[i][1]} Гц: {d:+.0f} дБ" for i, d in enumerate(diff) if abs(d) >= 6]
                if big:
                    items.append(dict(level="warn", title=f"{s['name']} vs {subs[0]['name']}: большая разница уровней",
                                      text="На главном месте " + "; ".join(big) +
                                           ". Оптимизатор будет компенсировать это срезами; лучше выровнять уровни сабов до замеров (окно «Общий уровень сабов» на первой вкладке)."))

    # check of the sum: the common measurement against the computed sum of the separate ones
    for p in project.positions:
        msum = project.find(p["id"], "sum")
        parts = [project.find(p["id"], f"sub:{s['id']}") for s in subs]
        if msum and all(parts):
            f = dsp.log_grid(20, 120, 48)
            pred = sum(dsp.interp_complex(m.freq, m.H, f) for m in parts)
            meas = dsp.interp_complex(msum.freq, msum.H, f)
            d = dsp.smooth_db(f, meas) - dsp.smooth_db(f, pred)
            off = float(np.median(d)); rms = float(np.sqrt(np.mean((d - off) ** 2)))
            lvl = "ok" if rms < 1.5 else "error"
            items.append(dict(level=lvl, title=f"Проверка суммы в {p['name']}: {rms:.1f} дБ",
                              text=("Тайминг в порядке." if lvl == "ok" else
                                    "Общий замер не совпадает с суммой отдельных: тайминг или условия замеров плавали. "
                                    "Оптимизация на таких данных промахнётся.")
                                   + (f" Сдвиг уровня {off:+.1f} дБ." if abs(off) > 1 else "")))

    # which position is closer to which sub (by the delay in the REW header)
    if len(subs) >= 2:
        rows = []
        for p in project.positions:
            ds = []
            for s in subs:
                m = project.find(p["id"], f"sub:{s['id']}")
                if m and m.meta.get("delay_ms") is not None:
                    ds.append((abs(m.meta["delay_ms"]), s["name"]))
            if len(ds) == len(subs):
                ds.sort()
                rows.append(f"{p['name']}: ближе всего {ds[0][1]} ({ds[0][0]:.1f} мс против {ds[1][0]:.1f} мс)")
        if rows:
            items.append(dict(level="ok", title="Расстояния до сабов (по задержкам REW)",
                              text="; ".join(rows) + ". Сверьте с подписями точек: если не совпадает, точки перепутаны."))
    items += noise_check(act)
    if not items:
        items.append(dict(level="ok", title="Проблем не найдено", text=""))
    return items


THIRD_OCT = [20, 25, 31.5, 40, 50, 63, 80, 100, 125]


def _band_db(m, fc):
    lo, hi = fc / 2 ** (1 / 6), fc * 2 ** (1 / 6)
    sel = (m.freq >= lo) & (m.freq < hi)
    return float(10 * np.log10(np.mean(np.abs(m.H[sel]) ** 2) + 1e-20)) if sel.any() else None


def noise_check(act, min_snr=15.0) -> list[dict]:
    """Signal to noise: the measurements against a measurement of silence (RTA without a signal, source "Room noise")."""
    noise = [m for m in act if m.source == "noise"]
    if not noise:
        return [dict(level="ok", title="Проверка шумами не выполнялась",
                     text="Добавьте замер тишины (RTA в REW без сигнала, экспорт в текст) и отметьте его как «Шум помещения»: "
                          "программа посчитает запас сигнал/шум для каждого замера.")]
    nz = noise[0]
    nb = {fc: _band_db(nz, fc) for fc in THIRD_OCT}
    bad, worst = [], []
    for m in act:
        if not m.source or not m.source.startswith(("sub:", "sum", "verify")):
            continue
        snr = {}
        for fc in THIRD_OCT:
            s = _band_db(m, fc)
            if s is not None and nb[fc] is not None:
                snr[fc] = s - nb[fc]
        if not snr:
            continue
        low = {fc: v for fc, v in snr.items() if v < min_snr}
        mn = min(snr.values())
        worst.append(mn)
        if low:
            bad.append(f"{m.filename}: " + ", ".join(f"{fc:g} Гц {v:.0f} дБ" for fc, v in low.items()))
    if not worst:
        return [dict(level="warn", title="Проверка шумами", text="Замер шума не перекрывает диапазон замеров.")]
    if bad:
        return [dict(level="warn", title=f"Мало запаса над шумом (< {min_snr:g} дБ)",
                     text="; ".join(bad) + ". Поднимите уровень свипа, сделайте свип длиннее или повторите в тишине.")]
    return [dict(level="ok", title=f"Запас над шумом в порядке: минимум {min(worst):.0f} дБ",
                 text=f"Шум помещения: {nz.filename}.")]
