"""Self-test of the built program: limealign --selftest [report file]. No sound, no hardware, user settings stay as they are."""
from __future__ import annotations

import os
import platform
import sys
import tempfile
import time
import traceback


def run(args):
    out = []; code = 1; tmp = tempfile.mkdtemp(prefix="limealign_test_"); say = out.append
    try:
        from . import base as B, hw as H, main as M
        H.CONFIG = os.path.join(tmp, "settings.json"); H.OLD_CONFIG = os.path.join(tmp, "none.json")
        say(f"{B.APP} {B.VERSION} · Python {platform.python_version()} · {platform.platform()}")
        from subopt import optimizer as O, pool
        from subopt.audio_io import SoundCard, _sd
        say("PortAudio: " + _sd().get_portaudio_version()[1]); say(f"sound devices: {len(SoundCard.devices())}")
        from subopt.minidsp_usb import PORT, frame, packets
        if [frame(x).hex() for x in packets(["output 0 mute on", "input 1 gain -- -6.000"])] != ["0913800002010000009f", "091380001b0000c0c037"]:
            raise RuntimeError("wrong miniDSP packets")
        say(f"miniDSP link: OK, 2x4 HD found: {len(PORT.paths())}")          # only looks at the list, opens nothing
        cfg = H.Config(); app = M.make_app(cfg); M.Main.may_exit = lambda s, busy: True

        def pump(until, limit):
            end = time.time() + limit
            while not until() and time.time() < end:
                app.processEvents(); time.sleep(0.01)
            if not until():
                raise RuntimeError("timeout")
        for lang in ("ru", "en"):
            cfg.lang = B.LANG = M.I18.LANG = lang; M.qt_texts(app)
            if lang == "ru" and app.tr_.isEmpty():
                raise RuntimeError("Qt translation is missing")
            w = M.Main(cfg); w.show(); w.set_project(M.demo())
            if len(w.project.measurements) != 6 or app.windowIcon().isNull():
                raise RuntimeError("data files are missing")
            if lang == "ru":
                p, s = w.project, w.project.settings; s.generations, s.restarts = 60, 3; pids, mp = p.opt_inputs(); a = (mp, pids, [x["id"] for x in p.subs], p.mlp_id(), p.cons_list(), s, p.pos_weights())
                was, pool.allowed = pool.allowed, False; one = O.run(O.Problem(*a))["params"]; pool.allowed, pool.force = was, 2; heard = []
                with pool.Pool(2) as q:
                    res = q.run(O._search_job, ((O.Problem(*a), r, None, 60, False, False, 20) for r in range(3)), lambda *m: heard.append(m))
                two = O.apply_level(O.Problem(*a), min(res, key=lambda x: x[1])[0])[0]
                if one != two or not heard:
                    raise RuntimeError("copies of the program give a different result")
                say(f"copies of the program: OK, cores: {pool.cores()}"); w.set_project(M.demo())
            for k in w.pages:
                w.show_page(k); t0 = time.time(); pump(lambda: time.time() - t0 > 0.1, 5)
            if lang == "en":
                w.show_page("opt"); o = w.pages["opt"]; o.f["generations"].setValue(50); o.start(); pump(lambda: not o.busy(), 120); m = o.scn()["metrics"]
                say(f"optimization: flatness {m['base_flat']:.1f} -> {m['flat']:.1f} dB")
                if not m["flat"] < m["base_flat"]:
                    raise RuntimeError("optimization did not improve the response")
                for k in ("water", "spec", "gd", "harm", "zone"):
                    w.show_page("an"); w.pages["an"].kind.set(k); app.processEvents()
                from .lt import LtDialog
                from .physics import articles
                for q in articles():
                    w.show_physics(q[0]); app.processEvents()
                for k in ("sum", "sub", "diff"):
                    w.show_page("opt"); o.vph.setChecked(True); o.phk.set(k); app.processEvents()
                d = LtDialog(w, w.project.subs[0], None); d.show(); app.processEvents(); d.close(); s = w.project.settings; s.target = "points"; s.target_own = [[20.0, 4.0], [60.0, 2.0], [150.0, 0.0]]; s.tol_hold = True
                w.cfg.hw["shared"] = "subs"; w.show_page("opt"); w.hw_changed(); o.start(); pump(lambda: not o.busy(), 120)
                if not o.scn()["params"][0].get("common"):
                    raise RuntimeError("shared PEQ was not found")
                p = os.path.join(tmp, "a.limealign"); w.project.save(p)
                if len(M.Project.load(p).scenarios) != 2:
                    raise RuntimeError("project was not saved")
            w.replacing = True; w.close()
        if getattr(sys, "frozen", False):
            from .guide import license_files
            n = len(license_files()); say(f"license texts: {n}")
            if n < 10:
                raise RuntimeError("license texts are missing")
        say("OK"); code = 0
    except Exception:                           # noqa: BLE001 — the report is the whole point
        say(traceback.format_exc()); say("FAILED")
    text = "\n".join(out) + "\n"
    if args:
        with open(args[0], "w", encoding="utf-8") as fh:
            fh.write(text)
    if sys.stdout is not None:                  # a windowed program in Windows does not have it
        print(text, flush=True)
    return code
