# Linux: sounddevice looks for PortAudio in the system. The build carries its own copy, so show it first.
import ctypes.util
import glob
import os
import sys

if sys.platform.startswith("linux"):
    _own = glob.glob(os.path.join(sys._MEIPASS, "libportaudio*.so*"))
    _find = ctypes.util.find_library
    if _own:
        ctypes.util.find_library = lambda name: _own[0] if name == "portaudio" else _find(name)
