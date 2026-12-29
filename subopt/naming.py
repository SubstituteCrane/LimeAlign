"""Recognition of file names: the listening position and the source (sub, sum, near field)."""
from __future__ import annotations

import re

SPEAKER = {"L": r"l|fl|left|левая|лев", "R": r"r|fr|right|правая|прав", "C": r"c|fc|center|centre|центр"}
SUM_WORDS = ("both", "sum", "all", "вместе", "оба", "сумма", "combined", "together")
VERIFY_WORDS = ("verify", "check", "провер", "контрол", "after", "после", "pink", "розов", "rta")
CONE_WORDS = ("cone", "nf", "near", "диффуз", "ближн")
PORT_WORDS = ("port", "порт", "vent")
MLP_WORDS = ("mlp", "main", "главн")
NOISE_WORDS = ("noise", "шум", "floor", "silence", "тишин")

DEFAULT_TEMPLATE = "POS{p}-SUB{s}"


def template_to_regex(template: str) -> re.Pattern:
    """'POS{p}-SUB{s}' -> a regular expression. {p} is the number of the position, {s} the number of the sub."""
    out = ""
    i = 0
    while i < len(template):
        if template.startswith("{p}", i):
            out += r"(?P<p>\d+)"; i += 3
        elif template.startswith("{s}", i):
            out += r"(?P<s>\d+)"; i += 3
        else:
            ch = template[i]
            out += r"[-_ .]?" if ch in "-_ ." else re.escape(ch)
            i += 1
    return re.compile(out, re.IGNORECASE)


GENERIC = [
    re.compile(r"(?:pos|p|point|точка|т)[\s_-]?(?P<p>\d+).*?(?:sub|s|саб)[\s_-]?(?P<s>\d+)", re.I),
    re.compile(r"(?:sub|s|саб)[\s_-]?(?P<s>\d+).*?(?:pos|p|point|точка|т)[\s_-]?(?P<p>\d+)", re.I),
]


def recognize(filename: str, template: str, sub_ids: list[str], sub_names: list[str]) -> dict:
    """Returns {'p': number of the position or None, 'source': ..., 'confidence': 'high'|'medium'|'none'}."""
    stem = filename.rsplit(".", 1)[0]
    low = stem.lower()
    res = {"p": None, "source": None, "confidence": "none", "mlp": any(w in low for w in MLP_WORDS)}

    m = template_to_regex(template).search(stem) if template else None
    if not m:
        for g in GENERIC:
            m = g.search(stem)
            if m:
                break
        conf = "medium" if m else "none"
    else:
        conf = "high"

    sub_idx = None
    if m:
        gd = m.groupdict()
        if gd.get("p"):
            res["p"] = int(gd["p"])
        if gd.get("s"):
            sub_idx = int(gd["s"]) - 1

    # a sub by its name ("svs", "yamaha")
    if sub_idx is None:
        for i, name in enumerate(sub_names):
            key = name.split()[0].lower() if name.strip() else ""
            if key and key in low:
                sub_idx = i; conf = "medium"
                break
    if res["p"] is None:
        mp = re.search(r"(?:pos|point|точка|p)[\s_-]?(\d+)", low)
        if mp:
            res["p"] = int(mp.group(1)); conf = "medium" if conf == "none" else conf
        elif res["mlp"]:
            res["p"] = 1; conf = "medium" if conf == "none" else conf

    sid = sub_ids[sub_idx] if sub_idx is not None and 0 <= sub_idx < len(sub_ids) else None
    if any(w in low for w in NOISE_WORDS) and "pink" not in low and "розов" not in low:
        res["source"] = "noise"; res["confidence"] = "medium"
        return res
    if any(w in low for w in PORT_WORDS) and sid:
        res["source"] = f"nf_port:{sid}"
    elif any(w in low for w in CONE_WORDS) and sid:
        res["source"] = f"nf_cone:{sid}"
    elif any(w in low for w in SUM_WORDS):
        res["source"] = "sum"
    elif any(w in low for w in VERIFY_WORDS):
        res["source"] = "verify"
    elif sid:
        res["source"] = f"sub:{sid}"
    if not res["source"]:                       # a speaker: a separate word such as L or left, in English or Russian
        for k, w in SPEAKER.items():
            if re.search(rf"(?:^|[^a-zа-яё0-9])(?:{w})(?:$|[^a-zа-яё0-9])", low):
                res["source"] = f"spk:{k}"; conf = "medium"
                break
    res["confidence"] = conf if res["source"] else "none"
    return res
