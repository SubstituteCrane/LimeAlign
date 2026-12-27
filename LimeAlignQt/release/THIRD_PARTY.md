# Third-party components in the ready-made builds

| Component | License | Source |
|---|---|---|
| Qt 6, PySide6, Shiboken6 | LGPL-3.0 | https://code.qt.io |
| Python | PSF License | https://www.python.org |
| NumPy (with OpenBLAS) | BSD-3-Clause | https://github.com/numpy/numpy |
| pyqtgraph | MIT | https://github.com/pyqtgraph/pyqtgraph |
| python-sounddevice | MIT | https://github.com/spatialaudio/python-sounddevice |
| PortAudio | MIT | https://github.com/PortAudio/portaudio |
| cffi, pycparser | MIT, BSD-3-Clause | https://github.com/python-cffi/cffi |
| PyInstaller bootloader | GPL-2.0 with an exception for built programs | https://github.com/pyinstaller/pyinstaller |

The Linux build also carries standard system libraries (X11/xcb, GTK, GLib, fontconfig and others) under their own free licenses.

Qt and PySide6 are separate files in the `_internal` folder, so they can be replaced with your own build, as the LGPL requires.

minidsp-rs is not included. Lime Align only starts it if you install it yourself.
