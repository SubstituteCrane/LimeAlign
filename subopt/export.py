"""Export of filters: miniDSP biquads, summary, CSV, REW, Equalizer APO."""
from __future__ import annotations

import csv
import os

from . import device, dsp
from .i18n import tr
from .optimizer import common_of


def _clean(name: str) -> str:
    keep = "".join(ch if ch.isalnum() or ch in " _-" else "_" for ch in name)
    return keep.strip().replace(" ", "_") or "sub"


def biquads(p: dict, fs: float, c=None):
    """List of (type, description, b, a) in the order of the file: Linkwitz transform, all-pass, PEQ. Shared filters are not included."""
    out = []
    if c is not None and c.lt:
        b, a = dsp.normalized(*dsp.lt_coeffs(c.lt, fs))
        out.append(("LT", f"Linkwitz transform  {c.lt[0]:g} Hz Q={c.lt[1]:g} -> {c.lt[2]:g} Hz Q={c.lt[3]:g}", b, a))
    for f, q in p["allpass"]:
        b, a = dsp.normalized(*dsp.allpass_coeffs(f, q, fs))
        out.append(("AP", f"All-pass  F={f:7.1f} Hz  Q={q:.2f}", b, a))
    for f, g, q in p["peq"]:
        b, a = dsp.normalized(*dsp.peq_coeffs(f, g, q, fs))
        out.append(("PK", f"PEQ       F={f:7.1f} Hz  Gain={g:+5.1f} dB  Q={q:.2f}", b, a))
    return out


def minidsp_text(p: dict, fs: float, c=None) -> str:
    """miniDSP format: a1 and a2 have the opposite sign to the standard notation."""
    lines = []
    bq = biquads(p, fs, c)
    for i, (_, _, b, a) in enumerate(bq, 1):
        last = i == len(bq)
        lines += [f"biquad{i},", f"b0={b[0]:.15f},", f"b1={b[1]:.15f},", f"b2={b[2]:.15f},",
                  f"a1={-a[1]:.15f},", f"a2={-a[2]:.15f}" + ("" if last else ",")]
    return "\n".join(lines) + "\n"


def summary_text(scn: dict, subs: list[dict], cons: list, fs: float) -> str:
    m = scn["metrics"]
    dev = (scn.get("settings") or {}).get("device")
    if dev and dev.get("enabled"):
        dev = {**device.DEFAULT, **dev}
        t = [f"Lime Align — сценарий «{scn['name']}»", device.describe(dev),
             f"Неровность на MLP: {m['base_flat']:.1f} -> {m['flat']:.1f} дБ; STSV: {m['base_stsv']:.1f} -> {m['stsv']:.1f} дБ", "",
             *device.table(subs, scn["params"], cons, dev).split("\n"), "",
             "Q — по формулам RBJ, как «Generic» в REW. Если устройство считает Q иначе, ориентируйтесь на ширину в октавах."]
        return "\n".join(tr(x) for x in t) + "\n"
    t = [f"Lime Align — сценарий «{scn['name']}» (режим: {scn.get('mode_title', scn.get('mode'))})",
         f"Частота дискретизации фильтров: {fs / 1000:g} кГц",
         f"Неровность на MLP: {m['base_flat']:.1f} -> {m['flat']:.1f} дБ; STSV: {m['base_stsv']:.1f} -> {m['stsv']:.1f} дБ; "
         f"гашение: {m['base_eff']:.1f} -> {m['eff']:.1f} дБ", ""]
    com = common_of(scn["params"])
    if com:
        t += ["Общее для всех сабов (вход miniDSP):", *("    " + d for _, d, _, _ in biquads(com, fs)), ""]
    for s, p, c in zip(subs, scn["params"], cons):
        t.append(f"{s['name']} ({s.get('output', '')})")
        t.append(f"  Задержка: {p['delay_ms']:.2f} мс")
        t.append(f"  Полярность: {'ИНВЕРСИЯ (180°)' if p['invert'] else 'нормальная (0°)'}")
        t.append(f"  Gain: {p.get('gain_db', 0):+.1f} дБ" + (f" (в том числе выравнивание уровней {p['trim']:+.1f} дБ)" if p.get("trim") else ""))
        if c.subsonic_hz:
            t.append(f"  Сабсоник (блок кроссовера, вручную): HPF {c.subsonic_hz:g} Гц {c.subsonic_kind}")
        t.append("  Биквады (в порядке файла):")
        for _, desc, _, _ in biquads(p, fs, c):
            t.append("    " + desc)
        t.append("")
    t.append("Gain, задержку, полярность и сабсоник вводят в miniDSP вручную: файлы biquad их не содержат.")
    return "\n".join(tr(x) for x in t) + "\n"


def write_params_csv(path, scn, subs):
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["sub", "type", "freq_hz", "gain_db", "q", "delay_ms", "invert", "sub_gain_db"])
        com = common_of(scn["params"]) or dict(allpass=[], peq=[])
        for f, q in com["allpass"]:
            w.writerow(["shared", "allpass", f, "", q, "", "", ""])
        for f, g, q in com["peq"]:
            w.writerow(["shared", "peq", f, g, q, "", "", ""])
        for s, p in zip(subs, scn["params"]):
            w.writerow([s["name"], "delay", "", "", "", p["delay_ms"], int(p["invert"]), p.get("gain_db", 0)])
            for f, q in p["allpass"]:
                w.writerow([s["name"], "allpass", f, "", q, "", "", ""])
            for f, g, q in p["peq"]:
                w.writerow([s["name"], "peq", f, g, q, "", "", ""])


def rew_text(p: dict, name: str) -> str:
    t = [f"Filter Settings file", "", f"Lime Align: {name}", "Notes: all-pass фильтры REW не импортирует, они перечислены в комментариях", ""]
    for i, (f, g, q) in enumerate(p["peq"], 1):
        t.append(f"Filter {i:2d}: ON  PK       Fc {f:8.2f} Hz  Gain {g:6.2f} dB  Q {q:6.3f}")
    for f, q in p["allpass"]:
        t.append(f"# All-pass Fc {f:.1f} Hz Q {q:.2f}")
    return "\n".join(t) + "\n"


def apo_text(p: dict, name: str, channel: str, c=None) -> str:
    from .apo import channel_text, cons_dict
    return "\n".join([f"# Lime Align: {name}"] + channel_text(channel, p, cons_dict(c) if c else {})) + "\n"


def export_filters(folder: str, scn: dict, subs: list[dict], cons: list, fs: float, what: set[str]) -> list[str]:
    os.makedirs(folder, exist_ok=True)
    written = []
    base = _clean(scn["name"])
    if "minidsp" in what:
        com = common_of(scn["params"])
        if com:
            fn = os.path.join(folder, f"{base}_Input_shared_{fs / 1000:g}k.txt")
            open(fn, "w", encoding="utf-8").write(minidsp_text(com, fs)); written.append(fn)
        for i, (s, p) in enumerate(zip(subs, scn["params"]), 1):
            fn = os.path.join(folder, f"{base}_Output{i}_{_clean(s['name'])}_{fs / 1000:g}k.txt")
            open(fn, "w", encoding="utf-8").write(minidsp_text(p, fs, cons[i - 1])); written.append(fn)
    if "summary" in what:
        fn = os.path.join(folder, f"{base}_settings.txt")
        open(fn, "w", encoding="utf-8").write(summary_text(scn, subs, cons, fs)); written.append(fn)
    if "csv" in what:
        fn = os.path.join(folder, f"{base}_filters.csv"); write_params_csv(fn, scn, subs); written.append(fn)
    if "rew" in what:
        com = common_of(scn["params"])
        for s, p in ([(dict(name="Input_shared"), com)] if com else []) + list(zip(subs, scn["params"])):
            fn = os.path.join(folder, f"{base}_REW_{_clean(s['name'])}.txt")
            open(fn, "w", encoding="utf-8").write(rew_text(p, s["name"])); written.append(fn)
    if "apo" in what:
        fn = os.path.join(folder, f"{base}_EqualizerAPO.txt")
        chans = ["LFE", "SL", "SR", "RL", "RR"]
        txt = "\n".join(apo_text(p, s["name"], chans[i] if i < len(chans) else f"{i + 4}", cons[i])
                        for i, (s, p) in enumerate(zip(subs, scn["params"])))
        open(fn, "w", encoding="utf-8").write(txt); written.append(fn)
    return written
