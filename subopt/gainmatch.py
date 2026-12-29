"""Приведение сабов к общему уровню.

Уровень саба — средняя энергия в полосе (по умолчанию 40–80 Гц: выше настройки порта, ниже раздела).
В ближнем поле микрофон слышит только диффузор, комната не участвует. Больший диффузор при том же уровне
вблизи громче издалека: поправка 20·lg(диаметр) (Кил). На главном месте всё это уже учтено, но участвует и комната.

Выравнивание хранится в проекте отдельно (project.trim, дБ на выходе DSP) и прибавляется к gain сценариев
при загрузке и экспорте: расчёт о нём не знает, потому что замеры уже сделаны с ним."""
from __future__ import annotations

import numpy as np

from . import device, dsp

BAND = (40.0, 80.0)
GAIN_MAX = 6.0          # выше программа не пишет в miniDSP


def level(f, H, band=BAND):
    """Средний уровень в полосе, дБ; None, если замер её не покрывает."""
    a, b = max(band[0], float(f[0])), min(band[1], float(f[-1]))
    if b < a * 1.25:
        return None
    g = dsp.log_grid(a, b, 48)
    return float(10 * np.log10(np.mean(np.interp(g, f, np.abs(H) ** 2)) + 1e-30))


def base_of(p, m, sid):
    """Какое выравнивание стояло на выходе, когда делали замер."""
    return float(m.meta.get("trim", p.trim.get(sid, 0.0)))


def from_project(p, mode, band=BAND):
    """Уровни по уже имеющимся замерам: саб -> дБ (приведено к нулевому gain на выходе)."""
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
    """(поправленные уровни, {'cut': …, 'boost': …}) или (уровни, None), если замерены не все сабы.
    cut — громкие убавить до самого тихого; boost — тихие прибавить до самого громкого."""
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
    """Пересчитать отдельные замеры сабов на действующее выравнивание (это просто сдвиг по уровню)."""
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
    """Общие замеры сдвинуть нельзя: сабы изменились по-разному."""
    for m in p.measurements:
        if m.source == "sum" and m.meta.get("trims", {}) != p.trim:
            m.excluded = True


def stale(p):
    """Замеры сабов, сделанные при другом выравнивании."""
    return [m for m in p.measurements if not m.excluded and m.source and m.source.startswith("sub:")
            and abs(base_of(p, m, m.source.split(":", 1)[1]) - p.trim.get(m.source.split(":", 1)[1], 0.0)) > 0.05]


def commit(p, gains, mode, in_dsp=True, shift=True):
    """Запомнить выравнивание. in_dsp=False — уровни изменены ручками сабов: прибавлять при загрузке нечего."""
    subs = [m for m in p.measurements if m.source and m.source.startswith("sub:")]
    for m in subs:                              # зафиксировать, при каком уровне сделан каждый замер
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
