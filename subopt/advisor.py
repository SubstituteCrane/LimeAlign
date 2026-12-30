"""Advisor: reads the measurements, settings and result and suggests by rules what to do next.

This is not a neural network: every piece of advice follows from numbers of the project, no network needed.
Advice may carry an action, a function that changes the project settings. It is called only
when the button is pressed. The advisor writes nothing to the miniDSP.
"""
from __future__ import annotations

import numpy as np

from . import decay, device, dsp, gainmatch, impulse, profile
from . import optimizer as O
from .i18n import t2


def _item(level, title, text, label=None, action=None, go=None):
    """action: a function that changes the project; go: the page the button opens (it changes nothing by itself)."""
    return dict(level=level, title=title, text=text, label=label, action=action, go=go)


def _open_levels():
    return dict(label=t2("Открыть «Общий уровень сабов»", "Open “Sub level matching”"), go="meas")


def _levels(p):
    """Advice about the common level of the subs."""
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
        band = "20–80" if mode == "mlp" else "40–80"
        out.append(_item("warn" if d >= 6 else "info", t2(f"«{q}» тише на {d:.0f} дБ", f"“{q}” is {d:.0f} dB quieter"),
                         t2(f"Это {where}, в полосе {band} Гц. Приведите сабы к общему уровню до расчёта: иначе фильтры уйдут на разницу "
                            "громкости, а тихий саб почти не поможет сгладить провалы. Если сабы разные, начните с ближнего поля и "
                            "варианта «Убавить».",
                            f"This is {where}, in {band} Hz. Match the sub levels before the run: otherwise filters are spent on the loudness "
                            "difference and the quiet sub hardly helps to fill the dips. If the subs differ, start with near field and “Cut”."),
                         **_open_levels()))
        break
    return out


def _after(p, s, scn, cons, mp, mlp):
    """Advice about the computed scenario that comes from its measurements in time and from its reliability."""
    out = []; m = scn.get("metrics") or {}; near = m.get("near")
    if near and (near[0] - m["flat"] > 0.6 or near[1] - m["flat"] > 1.0):
        out.append(_item("warn", t2("Результат держится на мелочах", "The result hangs on small details"),
                         t2(f"Стоит сдвинуть микрофон на 5–10 см, и ровность станет {near[0]:.1f} дБ вместо {m['flat']:.1f}. Ограничьте Q сверху: широкие фильтры надёжнее.",
                            f"Move the microphone by 5–10 cm and the flatness becomes {near[0]:.1f} dB instead of {m['flat']:.1f}. Lower the upper limit of Q: wide filters are more reliable."),
                         t2("Q не выше 4 у всех сабов", "Q up to 4 for all subs"), lambda q: [setattr(c, "peq_q_max", max(c.peq_q_min, min(4.0, c.peq_q_max))) for c in q.constraints.values()]))
    if any(x["allpass"] for x in scn["params"]) and not s.use_time and len(p.subs) > 1:
        try:
            f, u = decay.uniform([mp[(mlp, x["id"])] for x in p.subs]); B = [O.predict([a], None, [c], f, with_hp=False) for a, c in zip(u, cons)]; H = [O.predict([a], [q], [c], f) for a, q, c in zip(u, scn["params"], cons)]
            w0, w1 = impulse.width(f, sum(B)) * 1000, impulse.width(f, sum(H)) * 1000
            if w1 > w0 * 1.25 and w1 > w0 + 6:
                out.append(_item("info", t2("Бас растянулся во времени", "The bass got longer in time"),
                                 t2(f"После фильтров удар длится примерно {w1:.0f} мс вместо {w0:.0f}. Обычно это all-pass. Включите «Не растягивать во времени», пересчитайте и сравните на «Анализ» → «Импульс».",
                                    f"With the filters a hit lasts about {w1:.0f} ms instead of {w0:.0f}. Usually an all-pass does this. Turn on Do not smear in time, run again and compare on Analysis → Impulse."),
                                 t2("Включить", "Turn it on"), lambda q: setattr(q.settings, "use_time", True)))
        except (ValueError, KeyError):
            pass
    if len(p.subs) > 1 and m.get("stsv", 0) > 3 and not (p.places and p.places["meas"]):
        out.append(_item("info", t2(f"Места звучат по-разному: разброс {m['stsv']:.1f} дБ", f"The seats sound different: a spread of {m['stsv']:.1f} dB"),
                         t2("Фильтры здесь помогают мало, перестановка сабов обычно даёт больше. Замерьте саб на нескольких возможных местах, и программа сравнит сочетания.", "Filters help little here; moving the subs usually gives more. Measure a sub at several possible places and the program compares the combinations."),
                         label=t2("Подобрать места", "Find the places"), go="places"))
    return out


def cliff(m):
    """Frequency below which nothing plays at all: everything under it is at least 14 dB quieter than the half octave above it. None: there is no such edge.
    A dip of the room does not count, because the sub is heard again below it."""
    f = dsp.log_grid(max(float(m.freq[0]), 10.0), 60.0, 48)
    if len(f) < 60 or f[0] > 25 or m.freq[-1] < 60:
        return None
    L = dsp.smooth_db(f, np.interp(f, m.freq, np.abs(m.H))); best = (14.0, None)
    for i in range(12, len(f) - 30):
        top = np.median(L[i + 6:i + 30]); d = top - L[:i - 5].max()          # an eighth of an octave on both sides is left for the edge itself
        if d > best[0]:
            best = (float(d), float(f[np.argmax(L > top - 6)]))
    return best[1]


def _cut_start(p, mp):
    """Different subs that begin at the same frequency: the start of the sweep was not played."""
    got = {}
    for (pid, sid), m in mp.items():
        if m.meta.get("origin") == "builtin" and not m.meta.get("lead_s"):
            got.setdefault(pid, []).append(cliff(m))
    for pid, c in got.items():
        if len(c) > 1 and None not in c and max(c) < min(c) * 1.15:
            return [_item("warn", t2(f"Похоже, пропало начало свипа: всё ниже {min(c):.0f} Гц", f"The start of the sweep seems lost: everything below {min(c):.0f} Hz"),
                          t2("Все сабы обрываются на одной и той же частоте, так не бывает. Скорее всего, звук включился позже свипа. Повторите замеры: теперь программа сначала будит сабы тоном и проверяет, что он слышен.",
                             "All subs drop off at the very same frequency, which does not happen. Most likely the sound came on after the sweep had started. Measure again: the program now wakes the subs with a tone first and checks that it is heard."))]
    return []


def _volume(p, mp):
    """The reference chirp always plays at the same level. If at one position it came louder in one sweep than in another, the volume of the receiver was changed between them."""
    out = []
    for q in p.positions:
        got = sorted((m.meta["ref_db"], p.sub(sid)["name"]) for (pid, sid), m in mp.items() if pid == q["id"] and isinstance(m.meta.get("ref_db"), (int, float)))
        if len(got) > 1 and got[-1][0] - got[0][0] > 2:
            out.append((got[-1][0] - got[0][0], q["name"], got[0][1], got[-1][1]))
    if not out:
        return []
    d, pn, a, b = max(out); return [_item("warn", t2("Громкость менялась между замерами", "The volume changed between measurements"),
                                          t2(f"{pn}: опорный сигнал при замере «{b}» пришёл на {d:.1f} дБ громче, чем при замере «{a}». Значит, между ними крутили громкость ресивера или двигали микрофон, и уровни сабов между собой уже неверны. Замерьте сабы в этой точке заново, не трогая громкость.",
                                             f"{pn}: the reference signal came {d:.1f} dB louder while measuring “{b}” than while measuring “{a}”. So the receiver volume or the microphone was moved in between, and the sub levels no longer match each other. Measure the subs at this position again without touching the volume."))]


def _seats(p):
    """Seats that are switched off by their importance."""
    off = [q["name"] for q in p.positions if float(q.get("weight", 1.0)) <= 0]
    return [_item("info", t2("Не все места учитываются", "Not all seats are taken into account"), t2(f"У точек {', '.join(off)} важность 0: расчёт их не видит.", f"Positions {', '.join(off)} have importance 0: the run does not see them."),
                  t2("Вернуть важность 1", "Set the importance to 1"), lambda q: [x.pop("weight", None) for x in q.positions if float(x.get("weight", 1.0)) <= 0])] if off else []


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
    out += _cut_start(p, mp) + _volume(p, mp)
    if len(pids) == 1:
        out.append(_item("info", "Замерена только одна точка",
                         "Разброс между местами (STSV) по одной точке не считается. Добавьте хотя бы ещё одну рядом с главным местом."))

    out += _levels(p) + _seats(p)
    parts = [mp[(mlp, x["id"])] for x in p.subs]
    cons = p.cons_list()
    a = max(s.f_lo, max(m.freq[0] for m in parts)); b = min(s.f_hi, min(m.freq[-1] for m in parts))
    if b <= a * 1.2:
        return out
    f = dsp.log_grid(a, b, 48)
    raw = dsp.smooth_db(f, O.predict(parts, None, cons, f, with_hp=True), 12)
    T = O.target_curve(f, s)
    ref = float(np.median(raw - T))

    # --- edges of the range where the subs no longer play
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

    # --- target level
    cur = float(np.mean(raw - T))
    if s.use_level and (s.level_db > cur + s.level_boost_max + 1 or s.level_db < cur - 15):
        v = float(round(cur - 3))
        why = ("выше, чем сабы дают без фильтров" if s.level_db > cur else "намного ниже — программа срежет сабы и потеряет запас над шумом")
        out.append(_item("warn", f"Целевой уровень {s.level_db:g} дБ не подходит",
                         f"Сейчас без фильтров на главном месте {cur:.0f} дБ. Цель {why}. Фильтры в основном срезают, "
                         "поэтому разумно поставить чуть ниже текущего уровня.",
                         f"Поставить {v:g} дБ", lambda q, v=v: setattr(q.settings, "level_db", v)))

    # --- port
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

    # --- result: did we hit the limits?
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

    # --- the deepest dip after the run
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
    out += _after(p, s, scn, cons, mp, mlp)
    if s.generations > 500:
        out.append(_item("info", f"Очень долгий поиск: {s.generations} поколений",
                         t2("После поиска идёт точная доводка, поэтому много поколений почти ничего не дают. Хватает 150, а чтобы выжать больше, лучше прибавить перезапусков.", "Fine tuning follows the search, so many generations give almost nothing. 150 is enough; to squeeze out more, raise the restarts instead."),
                         t2("Поставить 150 и 6 перезапусков", "Set 150 and 6 restarts"), lambda q: (setattr(q.settings, "generations", 150), setattr(q.settings, "restarts", max(6, q.settings.restarts)))))
    if scn.get("mode") != "feedback":
        where = "введите настройки в ваш эквалайзер" if dev else "загрузите фильтры через «Фидбэк EQ» или из файлов"
        out.append(_item("todo", "Проверьте результат замером",
                         f"Сам расчёт ничего не загружает: {where}, затем сделайте контрольный замер."))
    return out
