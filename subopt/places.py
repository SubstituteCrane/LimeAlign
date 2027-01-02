"""Where to put the subs: every place is measured with one sub, then the program adds the measurements up in all combinations.

This works because sound waves simply add. The answer is a prediction: after moving the subs they are measured again."""
from __future__ import annotations

import copy
import re
from dataclasses import replace
from itertools import combinations, permutations

import numpy as np

from . import optimizer as O, pool
from .polish import polish_many
from .rew_io import Measurement, load_measurement

ANY = "*"                     # key of the sub when all subs are the same
FULL = 6                      # how many of the best combinations get the full run


def empty(n=2):
    return dict(n=n, same=True, sid=None, items=[], meas=[])


def to_dict(q):
    return dict(q, meas=[m.to_dict() for m in q["meas"]]) if q else None


def from_dict(d):
    return dict({**empty(), **d}, meas=[Measurement.from_dict(m) for m in d.get("meas", [])]) if d else None


def add_place(q, name):
    k = 1 + max([int(x["id"][1:]) for x in q["items"]] or [0]); q["items"].append(dict(id=f"q{k}", name=name.format(k))); return q["items"][-1]


def put(q, m, place, sid, pid):
    """Store a measurement, replacing the previous one of the same sub, place and seat."""
    m.source, m.pos = f"place:{place}:{sid}", pid; q["meas"] = [x for x in q["meas"] if not (x.source == m.source and x.pos == pid)] + [m]


def get(q, place, sid, pid):
    return next((m for m in q["meas"] if m.source == f"place:{place}:{sid}" and m.pos == pid), None)


NAME = dict(place=r"(?:place|spot|loc|место|мест)[\s_-]*(\d+)", pos=r"(?:pos|point|seat|точка|(?<![a-zа-я])p)[\s_-]*(\d+)", sub=r"(?:sub|саб)[\s_-]*(\d+)")


def read_files(project, paths):
    """PLACE2-POS1.txt, for different subs PLACE2-POS1-SUB1.txt. Returns (how many were added, problems: a name if it does not fit, (path, error) if the file cannot be read)."""
    q = project.places; ok, bad = 0, []
    for fn in paths:
        name = re.split(r"[\\/]", fn)[-1]; g = {k: re.search(v, name, re.I) for k, v in NAME.items()}; n = {k: int(v.group(1)) if v else None for k, v in g.items()}
        if not n["place"] or not (q["same"] or n["sub"] and n["sub"] <= len(project.subs)):
            bad.append(name); continue
        try:
            project._n += 1; m = load_measurement(fn, f"m{project._n}")
        except Exception as e:              # noqa: BLE001 — the reason goes to the user
            bad.append((fn, e)); continue
        if not m.meta.get("has_phase", True):
            bad.append(name); continue
        while len(q["items"]) < min(n["place"], 12):
            add_place(q, q.get("word", "{}"))
        if n["place"] > len(q["items"]):
            bad.append(name); continue
        put(q, m, q["items"][n["place"] - 1]["id"], ANY if q["same"] else project.subs[n["sub"] - 1]["id"], project.ensure_pos(n["pos"] or 1)); ok += 1
    return ok, bad


def seats(project):
    """Seats that take part, the main one first."""
    mlp = project.mlp_id(); w = project.pos_weights(); return [mlp] * bool(mlp) + [p["id"] for p in project.positions if p["id"] != mlp and not p.get("extra") and w[p["id"]] > 0]


def usable(project):
    """(seats, combinations). A seat counts when it is measured at every place in use; the main seat is a must.
    A combination is a list of (place, sub key)."""
    q = project.places; mlp = project.mlp_id(); keys = [ANY] if q["same"] else [s["id"] for s in project.subs]
    if not mlp:
        return [], []
    have = {k: [x["id"] for x in q["items"] if get(q, x["id"], k, mlp)] for k in keys}
    pids = [p for p in seats(project) if all(get(q, x, k, p) for k in keys for x in have[k])]
    if q["same"]:
        return pids, [[(x, ANY) for x in c] for c in combinations(have[ANY], int(q["n"]))]
    allp = sorted({x for v in have.values() for x in v}); out = [list(zip(c, keys)) for c in permutations(allp, len(keys)) if all(x in have[k] for x, k in zip(c, keys))]
    return pids, out


class Quick(O.Problem):
    """First look at a combination: only delay and polarity. Peaks count little, an equalizer removes them; dips stay."""

    def cost(self, X):
        m = self.metrics(X); d = m["L"][:, 0] - self.T; d = d - d.mean(1, keepdims=True); wf, ws, we = self.weights
        return wf * (np.sqrt((np.minimum(d, 0) ** 2).mean(1)) + 0.25 * np.sqrt((np.maximum(d, 0) ** 2).mean(1))) + ws * m["stsv"] + we * m["eff"]


def _setup(project, combo, pids):
    """Measurements, sub ids and limits of one combination, ready for Problem."""
    q = project.places; base = project.cons_list(); ids = [s["id"] for s in project.subs]; sid = q["sid"] if q["sid"] in ids else ids[0]; subs = [f"s{i + 1}" for i in range(len(combo))]
    mp = {(p, s): get(q, x, k, p) for p in pids for s, (x, k) in zip(subs, combo)}; cons = [copy.copy(base[ids.index(sid if k == ANY else k)]) for _x, k in combo]
    return mp, subs, cons


def _low(mp, pids, subs, s):
    """Output at the very bottom before any filters, dB."""
    f = np.geomspace(s.f_lo, s.f_lo * 1.6, 12); return float(np.mean([20 * np.log10(sum(np.interp(f, mp[(p, x)].freq, np.abs(mp[(p, x)].H)) for x in subs) + 1e-12).mean() for p in pids]))


def _look(_send, stop, P):
    """Quick look at one combination: its score."""
    crowd = []; O.differential_evolution(P.cost, P.lo, P.hi, 40, 8, 1, P.encode_identity(), crowd=crowd); return polish_many(P, crowd, stop, 3, 1)[1]


def _full(_send, stop, P):
    return O.run(P, stop=stop)


def _each(p, fn, jobs, stop, finished):
    """Every job in the copies of the program, or here one after another."""
    if p is not None:
        return p.run(fn, jobs, stop=stop, finished=finished)
    out = []
    for i, a in enumerate(jobs):
        if stop() and (out or fn is _look):
            break
        out.append(fn(None, stop, *a)); finished(i, out[-1])
    return out


def search(project, progress=None, stop=None):
    """All combinations quickly, the best ones in full. Returns a list of results, the best first."""
    stop = stop or (lambda: False); progress = progress or (lambda k, n, full: None); n = pool.workers(len(usable(project)[1]))
    if n:
        try:
            with pool.Pool(n) as p:
                return _search(project, progress, stop, p)
        except pool.Unavailable:
            pass
    return _search(project, progress, stop, None)


def _search(project, progress, stop, p):
    pids, L = usable(project); mlp = project.mlp_id(); s = copy.deepcopy(project.settings); w = project.pos_weights()
    if not L:
        return []
    qs = replace(s, use_peq=False, use_allpass=False, use_gain=False, common=None, use_time=False, tol_hold=False, use_zone=False, use_level=False); fs = replace(s, generations=60, restarts=1, use_zone=False)

    def make(cls, c, st):
        mp, subs, cons = _setup(project, c, pids); return cls(mp, pids, subs, mlp, cons, st, w)

    def tick(n, full):
        k = iter(range(1, n + 1)); return lambda _i, _r: progress(next(k), n, full)
    f = _each(p, _look, ((make(Quick, c, qs),) for c in L), stop, tick(len(L), False)); quick = sorted((v, i, L[i]) for i, v in enumerate(f) if v is not None); top = [c for _v, _i, c in quick[:FULL]]
    P = [make(O.Problem, c, fs) for c in top]; res = _each(p, _full, ((x,) for x in P), stop, tick(len(P), True)); out = []
    for c, x, r in zip(top, P, res):
        if r is not None:
            m = r["metrics"]; wf, ws, we = x.weights; mp, subs, _c = _setup(project, c, pids); out.append(dict(combo=c, params=r["params"], metrics=m, positions=r["positions"], low=_low(mp, pids, subs, s), score=wf * m["flat"] + ws * m["stsv"] + we * m["eff"]))
    out.sort(key=lambda z: z["score"]); hi = max((z["low"] for z in out), default=0.0)
    for z in out:
        z["low"] -= hi
    return out


def build(project, res, scenario="1", mode_title="", created=""):
    """A new ordinary project with the subs standing at the chosen places."""
    from .project import Project
    q = project.places; p = Project(); p.name = project.name; p.positions = copy.deepcopy(project.positions); p.mlp_user = project.mlp_user; p.settings = copy.deepcopy(project.settings); p.template = project.template; names = {x["id"]: x["name"] for x in q["items"]}; ids = [s["id"] for s in project.subs]; mp, subs, cons = _setup(project, res["combo"], res["positions"]); p.subs, p.constraints = [], {}
    for j, (s, (x, k)) in enumerate(zip(subs, res["combo"])):
        src = project.sub(q["sid"] if k == ANY and q["sid"] in ids else ids[0] if k == ANY else k); p.add_sub(names[x] if k == ANY else f"{src['name']} · {names[x]}"); new = p.subs[-1]; new["sealed"] = src.get("sealed", False)
        if k != ANY:
            new.update({a: b for a, b in src.items() if a not in ("id", "name", "color")})
        p.constraints[new["id"]] = copy.deepcopy(project.constraints[src["id"]])
        for pid in seats(project):
            m = get(q, x, k, pid)
            if m is not None:
                p._n += 1; m = copy.deepcopy(m); m.id = f"m{p._n}"; m.source, m.auto = f"sub:{new['id']}", False; p.measurements.append(m)
    from dataclasses import asdict
    p.scenarios = [dict(name=scenario, mode=p.settings.mode, mode_title=mode_title, params=copy.deepcopy(res["params"]), metrics=res["metrics"], positions=res["positions"], settings=asdict(p.settings), constraints={k: asdict(v) for k, v in p.constraints.items()}, created=created)]; p.selected = scenario; p.places = copy.deepcopy(q); return p
