"""Советчик: читает замеры, настройки и результат и подсказывает по правилам, что сделать дальше.

Это не нейросеть: каждый совет следует из конкретных чисел проекта, сети не нужно.
Совет может содержать действие — функцию, которая меняет настройки проекта. Она вызывается только
по кнопке «Применить». В miniDSP советчик ничего не пишет.
"""
from __future__ import annotations

import numpy as np

from . import device, dsp, gainmatch, profile
from . import optimizer as O
from .i18n import t2


def _item(level, title, text, label=None, action=None, go=None):
    """action — функция, меняющая проект; go — вкладка, которую откроет кнопка (сама ничего не меняет)."""
    return dict(level=level, title=title, text=text, label=label, action=action, go=go)


def _open_levels():
    return dict(label=t2("Открыть «Общий уровень сабов»", "Open “Sub level matching”"), go="meas")


def _levels(p):
    """Советы про общий уровень сабов."""
    out = []
    if len(p.subs) < 2:
        return out
    old = gainmatch.stale(p)
    if old:
        out.append(_item("warn", t2("Замеры сделаны при другом уровне сабов", "Measurements were made at different sub levels"),
                         t2(f"После них изменилось выравнивание: {len(old)} шт. Расчёт по ним не совпадёт с тем, что звучит. "
                            "Пересчитать можно без нового замера: меняется только уровень. «Все вместе» придётся повторить.",
                            f"The level matching changed after them: {len(old)}. A run on them will not match what you hear. "
                            "They can be recomputed without measuring: only the level changes. Repeat “all together”."),
                         t2("Пересчитать замеры", "Recompute measurements"), gainmatch.shift_measurements))
    scn = next((x for x in p.scenarios if x["name"] == p.selected), None)
    if scn and scn.get("old_level"):
        out.append(_item("warn", t2("Сценарий посчитан на старых уровнях", "The scenario used the old levels"),
                         t2("После него сабы привели к общему уровню. Запустите «Оптимизацию» ещё раз.",
                            "The subs were level matched after it. Run the optimization again."),
                         t2("Открыть «Оптимизацию»", "Open Optimization"), go="opt"))
    if p.matched or old:
        return out
    for mode in ("mlp", "near"):
        _lv, var = gainmatch.variants(p, gainmatch.from_project(p, mode), mode)
        if not var:
            continue
        d = max(var["boost"].values())
        if d < 3:
            return out
        q = next(s["name"] for s in p.subs if var["boost"][s["id"]] == d)
        where = t2("на главном месте", "at the main seat") if mode == "mlp" else t2("в ближнем поле", "in the near field")
        out.append(_item("warn" if d >= 6 else "info", t2(f"«{q}» тише на {d:.0f} дБ", f"“{q}” is {d:.0f} dB quieter"),
                         t2(f"Это {where}, в полосе 40–80 Гц. Приведите сабы к общему уровню до расчёта: иначе фильтры уйдут на разницу "
                            "громкости, а тихий саб почти не поможет сгладить провалы. Если сабы разные, начните с ближнего поля и "
                            "варианта «Убавить».",
                            f"This is {where}, in 40–80 Hz. Match the sub levels before the run: otherwise filters are spent on the loudness "
                            "difference and the quiet sub hardly helps to fill the dips. If the subs differ, start with near field and “Cut”."),
                         **_open_levels()))
        break
    return out


def advise(p) -> list[dict]:
    out = []
    s = p.settings
    dev = device.active(s)
    pids, mp = p.opt_inputs()
    mlp = p.mlp_id()
    if not p.measurements:
        return [_item("todo", "Начните с замеров",
                      "Замерьте каждый саб отдельно и все вместе на главном месте, затем ещё в 1–2 точках. "
                      "Или добавьте файлы REW на первой вкладке.")] + ([] if len(p.subs) < 2 or p.matched else [
                          _item("todo", t2("Сначала выровняйте уровни сабов", "Match the sub levels first"),
                                t2("Лучше сделать это до замеров, тогда не придётся пересчитывать. Окно на первой вкладке, под точками.",
                                   "Best done before measuring, so nothing has to be recomputed. The window is on the first tab, below the positions."),
                                **_open_levels())])
    if mlp not in pids:
        miss = [x["name"] for x in p.subs if p.find(mlp, f"sub:{x['id']}") is None] if mlp else []
        return [_item("todo", "Не хватает замеров на главном месте",
                      "Для расчёта нужен отдельный замер каждого саба на MLP. Нет: " + (", ".join(miss) or "—") + ".")]

    low = [(m.meta["snr"], p.pos(pid)["name"], p.sub(sid)["name"]) for (pid, sid), m in mp.items()
           if isinstance(m.meta.get("snr"), (int, float)) and m.meta["snr"] < 25]
    if low:
        v, pn, sn = min(low)
        out.append(_item("warn", "Замеры слишком тихие",
                         f"Наименьший запас над шумом — {v:.0f} дБ ({pn}, {sn}). Прибавьте громкость ресивера, чтобы было хотя бы "
                         "30 дБ, и повторите: иначе программа подстраивается под шум."))
    if len(pids) == 1:
        out.append(_item("info", "Замерена только одна точка",
                         "Разброс между местами (STSV) по одной точке не считается. Добавьте хотя бы ещё одну рядом с главным местом."))

    out += _levels(p)
    parts = [mp[(mlp, x["id"])] for x in p.subs]
    cons = p.cons_list()
    a = max(s.f_lo, max(m.freq[0] for m in parts)); b = min(s.f_hi, min(m.freq[-1] for m in parts))
    if b <= a * 1.2:
        return out
    f = dsp.log_grid(a, b, 48)
    raw = dsp.smooth_db(f, O.predict(parts, None, cons, f, with_hp=True), 12)
    T = O.target_curve(f, s)
    ref = float(np.median(raw - T))

    # --- края диапазона, где сабы уже не играют
    ok = np.flatnonzero(raw - T >= ref - 10)
    hi_ok, lo_ok = float(f[ok[-1]]), float(f[ok[0]])
    if hi_ok < b / 1.06:
        v = float(np.floor(hi_ok / 5) * 5)
        out.append(_item("warn", f"Верхняя граница высоковата: {s.f_hi:g} Гц",
                         f"Выше {hi_ok:.0f} Гц уровень уже на 10 дБ ниже остального: сабы там почти не играют. "
                         "Программа тратит фильтры на спад и опускает из-за него всё остальное.",
                         f"Поставить {v:g} Гц", lambda q, v=v: setattr(q.settings, "f_hi", v)))
    if lo_ok > a * 1.06:
        v = float(np.ceil(lo_ok))
        out.append(_item("warn", f"Нижняя граница низковата: {s.f_lo:g} Гц",
                         f"Ниже {lo_ok:.0f} Гц уровень на 10 дБ ниже остального. Вытянуть его нельзя, только перегрузить сабы.",
                         f"Поставить {v:g} Гц", lambda q, v=v: setattr(q.settings, "f_lo", v)))

    # --- целевой уровень
    cur = float(np.mean(raw - T))
    if s.use_level and (s.level_db > cur + s.level_boost_max + 1 or s.level_db < cur - 15):
        v = float(round(cur - 3))
        why = ("выше, чем сабы дают без фильтров" if s.level_db > cur else "намного ниже — программа срежет сабы и потеряет запас над шумом")
        out.append(_item("warn", f"Целевой уровень {s.level_db:g} дБ не подходит",
                         f"Сейчас без фильтров на главном месте {cur:.0f} дБ. Цель {why}. Фильтры в основном срезают, "
                         "поэтому разумно поставить чуть ниже текущего уровня.",
                         f"Поставить {v:g} дБ", lambda q, v=v: setattr(q.settings, "level_db", v)))

    # --- порт
    for x in p.subs:
        r = p.profiles.get(x["id"]) if p.profiles else None
        c = p.constraints[x["id"]]
        cone = next((m for m in reversed(p.measurements) if m.source == f"nf_cone:{x['id']}" and not m.excluded), None)
        kind = profile.box_kind(cone); lt = bool(x.get("sealed") and c.lt)
        if x.get("sealed") and kind in ("ported", "steep"):
            out.append(_item("error" if lt else "warn", t2(f"«{x['name']}» отмечен закрытым, но не похож на закрытый", f"“{x['name']}” is marked sealed but does not look sealed"),
                             (t2("У диффузора виден провал, как у фазоинвертора. ", "The cone shows a dip, as in a ported box. ") if kind == "ported" else t2("Спад внизу слишком крутой: похоже на встроенный фильтр. ", "The roll-off is too steep: it looks like a built-in filter. "))
                             + t2("Linkwitz transform в таком сабе опасен для динамика. Проверьте галочку «Закрытый» на странице «Замеры».", "A Linkwitz transform is dangerous for the driver in such a sub. Check the Sealed box on the Measurements page."),
                             t2("Выключить Linkwitz transform", "Turn the Linkwitz transform off") if lt else None, (lambda q, sid=x["id"]: setattr(q.constraints[sid], "lt", None)) if lt else None))
        elif not x.get("sealed") and kind == "sealed":
            out.append(_item("info", t2(f"«{x['name']}» похож на закрытый", f"“{x['name']}” looks sealed"),
                             t2("Провала от порта у диффузора нет. Если это закрытый ящик, отметьте «Закрытый» на странице «Замеры».", "There is no port dip at the cone. If the box is sealed, tick Sealed on the Measurements page."),
                             label=t2("Открыть «Замеры»", "Open Measurements"), go="meas"))
        if not x.get("sealed") and r and r.get("subsonic_hz") and not c.subsonic_hz and (dev is None or dev["hpf"]):
            v, nb = r["subsonic_hz"], r.get("noboost_below", 0)

            def act(q, sid=x["id"], v=v, nb=nb):
                q.constraints[sid].subsonic_hz = v; q.constraints[sid].noboost_below = nb
            out.append(_item("warn", f"«{x['name']}»: порт найден, сабсоник не задан",
                             f"Настройка порта {r['fb']:.0f} Гц. Ниже неё динамик ничем не нагружен и легко выходит за ход.",
                             f"Задать {v:g} Гц", act))

    scn = next((x for x in p.scenarios if x["name"] == p.selected), None)
    if scn is None or scn.get("pending"):
        out.append(_item("todo", "Можно считать", "Данных для расчёта достаточно. Запустите «Оптимизацию» или сразу «Фидбэк EQ»."))
        return out
    if len(scn["params"]) != len(p.subs):
        return out

    # --- результат: упёрлись в пределы?
    for x, prm, c in zip(p.subs, scn["params"], cons):
        raw_c = p.constraints[x["id"]]
        if s.use_delay and c.delay_max > 0 and prm["delay_ms"] >= 0.97 * c.delay_max:
            if c.delay_max < raw_c.delay_max - 1e-6:
                out.append(_item("info", f"«{x['name']}»: задержка упёрлась в предел устройства ({c.delay_max:g} мс)",
                                 "Больше устройство не умеет. Помогает перестановка саба или полярность."))
            else:
                v = min(raw_c.delay_max * 2, 20.0)
                if v > raw_c.delay_max:
                    out.append(_item("info", f"«{x['name']}»: задержка упёрлась в предел {c.delay_max:g} мс",
                                     "Возможно, лучший вариант лежит дальше. Стоит расширить предел и пересчитать.",
                                     f"Разрешить до {v:g} мс", lambda q, sid=x["id"], v=v: setattr(q.constraints[sid], "delay_max", v)))
        cuts = [g for _, g, _ in prm["peq"] if g <= -0.97 * c.max_cut]
        if len(cuts) >= 2 and c.max_cut >= raw_c.max_cut - 1e-6 and raw_c.max_cut < 15:
            out.append(_item("info", f"«{x['name']}»: {len(cuts)} среза на пределе {c.max_cut:g} дБ",
                             "Пики выше, чем разрешено срезать одним фильтром. Срезать безопасно, предел можно увеличить.",
                             "Разрешить до 15 дБ", lambda q, sid=x["id"]: setattr(q.constraints[sid], "max_cut", 15.0)))

    # --- самый глубокий провал после расчёта
    def after(pid):
        ms = [mp[(pid, x["id"])] for x in p.subs]
        H = [O.predict([m], [q], [c], f) for m, q, c in zip(ms, scn["params"], cons)]
        L = dsp.smooth_db(f, np.sum(H, 0), 12)
        Lc = dsp.smooth_db(f, np.sum([np.abs(h) for h in H], 0).astype(complex), 12)
        d = L - T
        return d - np.median(d), Lc - L
    try:
        d, loss = after(mlp)
        inner = (f > a * 1.08) & (f < min(b, hi_ok) / 1.08)
        if inner.any():
            i = int(np.argmin(np.where(inner, d, 99)))
            if d[i] < -5:
                others = [float(after(pid)[0][i]) for pid in pids if pid != mlp]
                if loss[i] > 4:
                    txt = (f"Сабы здесь гасят друг друга: теряется {loss[i]:.0f} дБ. Лечится фазой, а не подъёмом: разрешите all-pass, "
                           "полярность и задержку или увеличьте вес «Гашение сабов».")
                elif others and min(others) > -3:
                    txt = ("Провал есть только на главном месте, в других точках его нет. Это отражение в комнате: подъём сожжёт мощность и "
                           "почти не поможет. Сдвиньте кресло или саб на 20–40 см.")
                else:
                    txt = "Поднимать узкий провал фильтром не стоит: он съедает мощность. Помогает перестановка саба или кресла."
                out.append(_item("info", f"Провал {d[i]:.0f} дБ на {f[i]:.0f} Гц", txt))
    except (ValueError, KeyError):
        pass
    eff = scn["metrics"].get("eff", 0)
    if len(p.subs) > 1 and eff > 3:
        out.append(_item("info", f"Сабы теряют {eff:.1f} дБ на гашении",
                         "В среднем по точкам они заметно мешают друг другу. Поднимите вес «Гашение сабов» и пересчитайте.",
                         "Поставить вес 1", lambda q: setattr(q.settings, "w_eff", 1.0)))
    if s.generations * s.restarts > 1500:
        out.append(_item("info", f"Очень долгий поиск: {s.generations * s.restarts} поколений",
                         "Обычно почти весь результат появляется за первые сотни поколений. Начните с 600, а долгий поиск оставьте на финал.",
                         "Поставить 600", lambda q: (setattr(q.settings, "generations", 600), setattr(q.settings, "restarts", 1))))
    if scn.get("mode") != "feedback":
        where = "введите настройки в ваш эквалайзер" if dev else "загрузите фильтры через «Фидбэк EQ» или из файлов"
        out.append(_item("todo", "Проверьте результат замером",
                         f"Сам расчёт ничего не загружает: {where}, затем сделайте контрольный замер."))
    return out
