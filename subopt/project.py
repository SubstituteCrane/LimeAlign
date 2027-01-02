"""Project: subs, positions, measurements, limits, scenarios, history. Stored in one .limealign file (gzip + JSON)."""
from __future__ import annotations

import copy
import gzip
import json
import time
from dataclasses import asdict, fields, replace

from . import gainmatch, places
from .rew_io import Measurement, curve_key, load_measurement
from .naming import recognize, DEFAULT_TEMPLATE
from .optimizer import SubConstraint, OptSettings, lt_gain
from .i18n import t2

COLORS = ["#5aa9ff", "#f5a04a", "#7ee2a0", "#d68cff", "#ff8a8a", "#f5e06a"]
FORMAT = "subopt-project"
VERSION = 1
HISTORY_LIMIT = 15
CURVE = ("freq", "re", "im")


def pack_history(history, measurements):
    """The history for a file: a version names the curves ("curve") instead of repeating them. Returns (history, curves that are not among the measurements).
    measurements: those of the project as they go into the file."""
    have = {curve_key(*(m[k] for k in CURVE)) for m in measurements}; extra = {}; out = []
    for h in history:
        ms = []
        for m in h["data"]["measurements"]:
            if m["curve"] not in have:
                extra[m["curve"]] = {k: m[k] for k in CURVE}
            ms.append({k: v for k, v in m.items() if k not in CURVE})
        out.append(dict(h, data=dict(h["data"], measurements=ms)))
    return out, extra


def unpack_history(d):
    """The history from a file, of the present kind or of beta 17 and older, where every version has the curves inside. Equal curves become one object.
    A version whose curve is not in the file is left out: an older program may have saved the file without them."""
    pool = {curve_key(*(m[k] for k in CURVE)): {k: m[k] for k in CURVE} for m in d["measurements"]}; pool.update(d.get("curves") or {}); out = []
    for h in d.get("history", []):
        ms = []
        for m in h["data"]["measurements"]:
            if "freq" in m:
                k = curve_key(*(m[x] for x in CURVE)); c = pool.setdefault(k, {x: m[x] for x in CURVE})
            else:
                k = m.get("curve"); c = pool.get(k)
            if c is None:
                break
            ms.append(dict(m, curve=k, **c))
        else:
            out.append(dict(h, data=dict(h["data"], measurements=ms)))
    return out


class Project:
    def __init__(self):
        self.name = t2("Новый проект", "New project")
        self.subs = [dict(id="s1", name=t2("Саб 1", "Sub 1"), output="Output 1", color=COLORS[0]),
                     dict(id="s2", name=t2("Саб 2", "Sub 2"), output="Output 2", color=COLORS[1])]
        self.positions = []            # dict(id, name, mlp)
        self.measurements: list[Measurement] = []
        self.constraints = {"s1": SubConstraint(), "s2": SubConstraint()}
        self.settings = OptSettings()
        self.template = DEFAULT_TEMPLATE
        self.scenarios = []            # dict(name, mode, mode_title, params, metrics, settings, created)
        self.selected = None
        self.profiles = {}             # sub_id -> dict
        self.history = []              # dict(time, label, data)
        self.trim = {}                 # sub_id -> dB: level matching at the DSP output, added during upload
        self.matched = None            # how the levels were matched: dict(mode, gains, in_dsp)
        self.bands = {}                # own range for comparing the levels: "mlp" or "near" -> dict(on, lo, hi); empty: the usual one
        self.notes: dict = {}          # notes on charts: chart → [[Hz, text]]
        self._n = 0
        self.places = None             # trial places for the subs, see places.py; None when not used
        self.mlp_user = False          # the user chose the main seat by hand

    # ---------- reference lists ----------
    def sub(self, sid):
        return next((s for s in self.subs if s["id"] == sid), None)

    def pos(self, pid):
        return next((p for p in self.positions if p["id"] == pid), None)

    def mlp_id(self):
        p = next((p for p in self.positions if p.get("mlp")), None)
        return p["id"] if p else None

    def set_mlp(self, pid, user=False):
        if user:
            self.mlp_user = True
        for p in self.positions:
            p["mlp"] = p["id"] == pid
            if p["mlp"]:
                p.pop("extra", None)
                if float(p.get("weight", 1.0)) <= 0:        # the main seat always counts
                    p.pop("weight")

    def add_sub(self, name=None):
        k = 1
        while any(s["id"] == f"s{k}" for s in self.subs):
            k += 1
        sid = f"s{k}"
        self.subs.append(dict(id=sid, name=name or f"{t2('Саб', 'Sub')} {k}", output=f"Output {len(self.subs) + 1}",
                              color=COLORS[(k - 1) % len(COLORS)]))
        self.constraints[sid] = SubConstraint()
        return sid

    def remove_sub(self, sid):
        self.subs = [s for s in self.subs if s["id"] != sid]
        self.constraints.pop(sid, None); self.trim.pop(sid, None)
        for m in self.measurements:
            if m.source and m.source.endswith(":" + sid):
                m.source = None

    def ensure_pos(self, num: int):
        pid = f"p{num}"
        if not self.pos(pid):
            self.positions.append(dict(id=pid, name=f"P{num}", mlp=False))
            self.positions.sort(key=lambda p: int(p["id"][1:]) if p["id"][1:].isdigit() else 999)
            if not self.mlp_user or not self.mlp_id():
                self.set_mlp(self.positions[0]["id"])
        return pid

    def add_position(self):
        k = 1
        while self.pos(f"p{k}"):
            k += 1
        return self.ensure_pos(k)

    def remove_position(self, pid):
        self.positions = [p for p in self.positions if p["id"] != pid]
        for m in self.measurements:
            if m.pos == pid:
                m.pos = None
        if self.positions and not self.mlp_id():
            self.set_mlp(self.positions[0]["id"])

    def swap_positions(self, a, b):
        for m in self.measurements:
            if m.pos == a:
                m.pos = b
            elif m.pos == b:
                m.pos = a

    # ---------- measurements ----------
    def add_files(self, paths):
        """(measurements that were added, [(path, error), …])"""
        added, errors = [], []
        for p in paths:
            self._n += 1
            try:
                m = load_measurement(p, f"m{self._n}")
            except Exception as e:      # noqa: BLE001 — show the reason to the user
                errors.append((p, e))
                continue
            self.measurements.append(m); added.append(m)
            self.label(m)
        return added, errors

    def label(self, m: Measurement):
        r = recognize(m.filename, self.template, [s["id"] for s in self.subs], [s["name"] for s in self.subs])
        m.pos = self.ensure_pos(r["p"]) if r["p"] else None
        m.source = r["source"]
        m.meta["confidence"] = r["confidence"]
        m.auto = True

    def relabel_all(self):
        for m in self.measurements:
            if m.auto:
                self.label(m)

    def find(self, pid, source):
        return next((m for m in self.measurements
                     if not m.excluded and m.pos == pid and m.source == source), None)

    def opt_inputs(self):
        """Positions where all subs are measured, and a dictionary (position, sub) -> measurement. Extra positions of the map only when the zone is optimized."""
        mp, pids = {}, []
        for p in self.positions:
            if p.get("extra") and not p.get("mlp") and not self.settings.use_zone:
                continue
            if not p.get("mlp") and float(p.get("weight", 1.0)) <= 0:          # importance 0: the seat is ignored
                continue
            row = {s["id"]: self.find(p["id"], f"sub:{s['id']}") for s in self.subs}
            if all(row.values()):
                pids.append(p["id"])
                for sid, m in row.items():
                    mp[(p["id"], sid)] = m
        return pids, mp

    def done_of(self):
        """How many of the needed measurements there are: every sub alone at every ordinary position -> (done, needed)."""
        q = [(x["id"], s["id"]) for x in self.positions if not x.get("extra") for s in self.subs]; return sum(self.find(a, f"sub:{b}") is not None for a, b in q), len(q)

    def pos_weights(self):
        """Importance of each seat; 1 unless the user changed it."""
        return {p["id"]: float(p.get("weight", 1.0)) for p in self.positions}

    def cons_list(self):
        """Current limits in the order of the subs: for a Generic EQ cut down to what the device can do."""
        from . import device
        cons = [self.constraints[s["id"]] for s in self.subs]
        cons = [c if s.get("sealed") or not c.lt else replace(c, lt=None) for s, c in zip(self.subs, cons)]     # the Linkwitz transform is only for a sealed box
        dev = device.active(self.settings)
        return [device.limit(c, dev, self.settings) for c in cons] if dev else cons

    def with_trim(self, params):
        """Parameters to write to the DSP: scenario gain + level matching − headroom for the Linkwitz transform (one for all)."""
        h = self.room()
        return [dict(q, trim=self.trim.get(s["id"], 0.0), gain_db=round(float(q.get("gain_db", 0.0)) + self.trim.get(s["id"], 0.0) - h, 2))
                for s, q in zip(self.subs, params)]

    def room(self):
        """How much to lower all subs so that the boost of the Linkwitz transform does not hit the digital limit."""
        return round(max([lt_gain(c) for c in self.cons_list()] or [0.0]), 1) if self.settings.room_db else 0.0

    # ---------- saving ----------
    def to_dict(self, with_history=True):
        d = dict(format=FORMAT, version=VERSION, name=self.name, subs=self.subs, positions=self.positions,
                 measurements=[m.to_dict() for m in self.measurements],
                 constraints={k: asdict(v) for k, v in self.constraints.items()},
                 settings=asdict(self.settings), template=self.template,
                 scenarios=self.scenarios, selected=self.selected, profiles=self.profiles, n=self._n, mlp_user=self.mlp_user,
                 trim=self.trim, matched=self.matched, bands=self.bands, notes={k: v for k, v in self.notes.items() if v})
        if self.places:
            d["places"] = places.to_dict(self.places)
        if with_history:
            d["history"], d["curves"] = pack_history(self.history, d["measurements"])
        return d

    @staticmethod
    def from_dict(d) -> "Project":
        if d.get("format") != FORMAT:
            raise ValueError("это не файл проекта Lime Align")
        p = Project()
        p.name = d.get("name", p.name); p.subs = d["subs"]; p.positions = d["positions"]
        p.measurements = [Measurement.from_dict(x) for x in d["measurements"]]
        cn = {f.name for f in fields(SubConstraint)}; sn = {f.name for f in fields(OptSettings)}
        p.constraints = {k: SubConstraint(**{a: b for a, b in v.items() if a in cn}) for k, v in d["constraints"].items()}
        p.settings = OptSettings(**{a: b for a, b in d["settings"].items() if a in sn})
        p.template = d.get("template", DEFAULT_TEMPLATE)
        p.scenarios = d.get("scenarios", []); p.selected = d.get("selected")
        p.profiles = d.get("profiles", {}); p.history = unpack_history(d); p._n = d.get("n", len(p.measurements))
        p.mlp_user = d.get("mlp_user", False)
        p.trim = d.get("trim") or {}; p.matched = d.get("matched"); p.bands = gainmatch.read_bands(d.get("bands")); p.notes = {k: [list(x) for x in v] for k, v in (d.get("notes") or {}).items()}; p.places = places.from_dict(d.get("places"))
        for sc in p.scenarios:
            for prm in sc["params"]:
                prm["allpass"] = [tuple(x) for x in prm["allpass"]]
                prm["peq"] = [tuple(x) for x in prm["peq"]]
                if prm.get("common"):
                    prm["common"] = {k: [tuple(x) for x in v] for k, v in prm["common"].items()}
        return p

    def save(self, path):
        data = json.dumps(self.to_dict(), ensure_ascii=False).encode("utf-8")
        with gzip.open(path, "wb", compresslevel=6) as fh:
            fh.write(data)

    @staticmethod
    def load(path) -> "Project":
        with gzip.open(path, "rb") as fh:
            return Project.from_dict(json.loads(fh.read().decode("utf-8")))

    # ---------- settings template (without measurements) ----------
    def to_template(self, hardware=None) -> dict:
        return dict(format="limealign-template", version=1, subs=copy.deepcopy(self.subs),
                    positions=[dict(id=p["id"], name=p["name"], mlp=p.get("mlp", False)) for p in self.positions],
                    constraints={k: asdict(v) for k, v in self.constraints.items()},
                    settings=asdict(self.settings), template=self.template, hardware=hardware)

    def apply_template(self, d: dict):
        """Apply a template: subs (names, outputs, miniDSP inputs), positions, limits, settings.
        Measurements of the project are not touched; subs and positions they refer to are not deleted."""
        if d.get("format") not in ("limealign-template", "sublime-template"):
            raise ValueError("это не файл шаблона Lime Align")
        for i, sd in enumerate(d.get("subs", [])):
            cur = self.sub(sd["id"])
            if cur is None:
                self.subs.append(dict(sd))
            else:
                cur.update({k: v for k, v in sd.items() if k != "id"})
        for pd in d.get("positions", []):
            cur = self.pos(pd["id"])
            if cur is None:
                self.positions.append(dict(pd))
            else:
                cur["name"] = pd["name"]
        if any(p.get("mlp") for p in d.get("positions", [])):
            self.set_mlp(next(p["id"] for p in d["positions"] if p.get("mlp")), user=True)
        names = {f.name for f in fields(SubConstraint)}
        for k, v in d.get("constraints", {}).items():
            self.constraints[k] = SubConstraint(**{a: b for a, b in v.items() if a in names})
        for sb in self.subs:
            self.constraints.setdefault(sb["id"], SubConstraint())
        names = {f.name for f in fields(OptSettings)}
        self.settings = OptSettings(**{a: b for a, b in d.get("settings", {}).items() if a in names})
        self.template = d.get("template", self.template)
        return d.get("hardware")

    # ---------- history ----------
    def snapshot(self, label):
        d = copy.copy(self); d.measurements = []; d.places = None          # trial places are large and do not belong to a version
        d = copy.deepcopy(d.to_dict(with_history=False)); d["measurements"] = [m.frozen() for m in self.measurements]
        self.history.append(dict(time=time.strftime("%d.%m %H:%M"), label=label, data=d))
        self.history = self.history[-HISTORY_LIMIT:]

    def restore(self, idx) -> "Project":
        h = self.history[idx]
        # own copies: editing the restored project must not change the version it came from; the curves are long and are only read
        d = {k: copy.deepcopy(v) for k, v in h["data"].items() if k != "measurements"}
        d["measurements"] = [dict(m, meta=copy.deepcopy(m.get("meta", {}))) for m in h["data"]["measurements"]]
        p = Project.from_dict(d)
        p.history = self.history; p.places = self.places
        return p
