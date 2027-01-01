"""License texts for the built program. Called from limealign.spec; the build stops if a part comes without its text."""
import glob
import os
import shutil
import subprocess
import sys
import sysconfig
from importlib import metadata

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else SPECPATH      # noqa: F821
# Python packages inside the program: name on PyPI -> name of the file with the text
PACKAGES = {"numpy": "NumPy (with OpenBLAS)", "pyqtgraph": "pyqtgraph", "sounddevice": "python-sounddevice", "cffi": "cffi", "pycparser": "pycparser"}
if not sys.platform.startswith("linux"):         # in Linux the link to the miniDSP needs no library
    PACKAGES["hidapi"] = "hidapi"


def package_text(name):
    """All license files of an installed package, joined."""
    out = []
    try:
        files = metadata.distribution(name).files or []
    except metadata.PackageNotFoundError:
        return ""
    for f in files:
        low = f.name.lower()
        if low.startswith(("license", "licence", "copying", "notice")) and not low.endswith((".py", ".pyc")) and os.path.isfile(f.locate()):
            with open(f.locate(), encoding="utf-8", errors="replace") as fh:
                out.append((str(f), fh.read()))
    return "\n\n".join((f"===== {n} =====\n\n" if len(out) > 1 else "") + x for n, x in out)


def python_text():
    for d in (sysconfig.get_path("stdlib"), sys.base_prefix, os.path.join(sys.base_prefix, "Lib")):
        for n in ("LICENSE.txt", "LICENSE"):
            p = os.path.join(d, n)
            if os.path.isfile(p):
                with open(p, encoding="utf-8", errors="replace") as fh:
                    return fh.read()
    return ""


def system_text(binaries):
    """Linux only: copyright files of the system packages whose libraries went into the program."""
    done, out, lost = set(), [], []
    for dest, src, _kind in binaries:
        if not src.startswith(("/usr/lib/", "/lib/")):
            continue
        names = {src, os.path.realpath(src)}; names |= {x[4:] for x in names if x.startswith("/usr/lib/")} | {"/usr" + x for x in names if x.startswith("/lib/")}; pkg = None
        for x in sorted(names):
            r = subprocess.run(["dpkg", "-S", x], capture_output=True, text=True)
            own = [z for z in r.stdout.splitlines() if ": " in z and "diversion" not in z]
            if own:
                pkg = own[0].split(":")[0].split(",")[0]; break
        if pkg is None:
            lost.append(os.path.basename(src)); continue
        if pkg in done:
            continue
        done.add(pkg); p = f"/usr/share/doc/{pkg}/copyright"
        if not os.path.isfile(p):
            lost.append(pkg); continue
        with open(p, encoding="utf-8", errors="replace") as fh:
            out.append(f"===== {pkg} =====\n\n{fh.read()}")
    return "\n\n".join(out), lost


def collect(binaries, folder):
    """Write all texts to the folder. Returns entries for a.datas."""
    shutil.rmtree(folder, ignore_errors=True); os.makedirs(folder); bad = []

    def put(name, text):
        if len(text.strip()) < 200:
            bad.append(name); return
        with open(os.path.join(folder, name + ".txt"), "w", encoding="utf-8") as fh:
            fh.write(text)
    for p in glob.glob(os.path.join(HERE, "licenses", "*.txt")):
        shutil.copy(p, folder)
    for k, n in PACKAGES.items():
        put(n, package_text(k))
    put("Python", python_text())
    if sys.platform.startswith("linux"):
        text, lost = system_text(binaries); put("Linux system libraries", text)
        if lost:                                # a warning, not a stop: these come from the build machine, not from the program's own list
            print("::warning::no license text for system libraries: " + ", ".join(lost))
    files = {os.path.basename(p) for p in glob.glob(os.path.join(folder, "*.txt"))}
    bad += [n for n in ("Qt, PySide6, Shiboken6 - LGPL-3.0.txt", "PortAudio.txt", "PyInstaller.txt") if n not in files]
    asio = [d for d, _s, _k in binaries if "asio" in os.path.basename(d).lower()]
    if asio and not any("ASIO" in n for n in files):
        bad.append("ASIO")
    if bad:
        raise SystemExit("No license text for: " + "; ".join(bad))
    with open(os.path.join(HERE, "THIRD_PARTY.md"), encoding="utf-8") as fh:
        text = fh.read()
    v = lambda n: metadata.version(n)
    text += "\n## Versions in this build\n\n" + "\n".join(f"- {n} {x}" for n, x in [("Python", sys.version.split()[0])] + [(k, v(k)) for k in ("PySide6_Essentials", "shiboken6", *PACKAGES)]) + "\n" + ("\nPortAudio is included in two variants; the one with ASIO support is: " + ", ".join(sorted(os.path.basename(x) for x in asio)) + "\n" if asio else "")
    path = os.path.join(folder, "..", "THIRD_PARTY.md")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    print(f"licenses: {len(files)} texts"); return [(os.path.join("licenses", n), os.path.join(folder, n), "DATA") for n in sorted(files)] + [("THIRD_PARTY.md", os.path.abspath(path), "DATA")]
