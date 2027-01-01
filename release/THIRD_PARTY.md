# Third-party components in the ready-made builds

| Component | License | Source |
|---|---|---|
| Qt 6, PySide6, Shiboken6 | LGPL-3.0 | https://code.qt.io |
| Python | PSF License | https://www.python.org |
| NumPy (with OpenBLAS) | BSD-3-Clause | https://github.com/numpy/numpy |
| pyqtgraph | MIT | https://github.com/pyqtgraph/pyqtgraph |
| python-sounddevice | MIT | https://github.com/spatialaudio/python-sounddevice |
| PortAudio | MIT | https://github.com/PortAudio/portaudio |
| ASIO support inside PortAudio (Windows only, not used by the program) | Steinberg ASIO license or GPL-3.0 | https://www.steinberg.net/developers/ |
| cffi, pycparser | MIT, BSD-3-Clause | https://github.com/python-cffi/cffi |
| minidsp-rs: the miniDSP 2x4 HD protocol, rewritten in Python and changed (`subopt/minidsp_usb.py`) | Apache-2.0 | https://github.com/mrene/minidsp-rs |
| hidapi and its Python module (Windows only) | BSD-3-Clause or the original HIDAPI license | https://github.com/libusb/hidapi, https://github.com/trezor/cython-hidapi |
| PyInstaller bootloader | GPL-2.0 with an exception for built programs | https://github.com/pyinstaller/pyinstaller |

The Linux build also carries standard system libraries (X11/xcb, GTK, GLib, fontconfig and others) under their own free licenses.

The full texts are in the `licenses` folder of the program and in *Help → About → Licenses*. Parts of Qt written by others are listed at https://doc.qt.io/qt-6/licenses-used-in-qt.html.

Qt and PySide6 are used under the LGPL-3.0. The matching source code is attached to each release as `Qt-sources`. They are separate files in the `_internal` folder, so they can be replaced with your own build, as the LGPL requires.

The minidsp-rs program itself is not included. Lime Align only starts it if you install it yourself and choose it in Settings.
