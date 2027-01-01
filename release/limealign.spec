# PyInstaller:  pyinstaller --noconfirm release/limealign.spec   ->  dist/LimeAlign/
import os
import sys

ROOT = os.path.dirname(SPECPATH)
a = Analysis(
    [os.path.join(ROOT, "limealign_qt.py")],
    pathex=[ROOT],
    datas=[(os.path.join(ROOT, d), d) for d in ("assets", "data") if os.path.isdir(os.path.join(ROOT, d))] + [(os.path.join(ROOT, "README.md"), "."), (os.path.join(ROOT, "LICENSE"), ".")] + ([(os.path.join(SPECPATH, "70-limealign-minidsp.rules"), ".")] if sys.platform.startswith("linux") else []),
    hiddenimports=["sounddevice", "PySide6.QtSvg"] + ([] if sys.platform.startswith("linux") else ["hid"]),         # imported only when needed
    runtime_hooks=[os.path.join(SPECPATH, "rthook_portaudio.py")],
    excludes=["tkinter", "matplotlib", "scipy", "PIL", "pandas", "IPython", "pytest", "setuptools", "pip", "PyQt5", "PyQt6", "PySide2",
              "numba", "llvmlite", "chardet", "charset_normalizer", "requests", "yaml", "cv2", "cupy", "pyqtgraph.opengl", "pyqtgraph.jupyter", "pyqtgraph.examples", "numpy.f2py",
              "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtNetwork"] + (["hid"] if sys.platform.startswith("linux") else []),
)
# Qt ships its texts in every language; the program needs Russian only (English is built in)
a.datas = [x for x in a.datas if "translations" not in x[0].replace("\\", "/").split("/") or os.path.basename(x[0]) == "qtbase_ru.qm"]
# ALSA must be the system one: it loads the PipeWire/PulseAudio plugins of that very system
a.binaries = [x for x in a.binaries if not os.path.basename(x[0]).startswith("libasound.so")]
# license texts of everything that went in; the build stops if one is missing
sys.path.insert(0, SPECPATH)
import licenses
a.datas += licenses.collect(a.binaries, os.path.join(workpath, "texts", "licenses"))
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="LimeAlign", console=False, upx=False,
          icon=os.path.join(ROOT, "assets", "icon.ico"))
COLLECT(exe, a.binaries, a.datas, name="LimeAlign", upx=False)
