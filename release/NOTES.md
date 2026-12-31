## What's new since beta 17

**Faster on large projects.**

- **Saving no longer freezes the window.** The version history kept a full copy of all measurements in every version; now each measurement is stored once. In a test project with 24 measurements and 15 versions, saving went from 3.4 s to 0.1 s and the file from 6.7 MB to 0.4 MB. Autosave is faster in the same way.
- **The cursor moves smoothly** on charts with many curves.
- **Analysis → Impulse** redraws more than twice as fast.

**Fixed**

- The program froze when a frequency chart was zoomed far out. The frequency axis now stops at 1 Hz and 40 kHz.
- After going back to a version from the history, editing the project also changed that saved version.

**Projects.** Files from earlier versions open as before, with their history. Beta 17 can open a project saved by beta 18, but it cannot restore versions from its history. If you then change or delete measurements and save it in beta 17, versions that used the old measurements are lost.

## Which file to download

| File | For |
|---|---|
| `LimeAlign-1.0-beta18-Windows-Setup.exe` | Windows, installer, no administrator rights needed |
| `LimeAlign-1.0-beta18-Windows-Portable.zip` | Windows, unzip and run `LimeAlign.exe` |
| `limealign_1.0-beta18_amd64.deb` | Ubuntu 22.04 or newer |
| `LimeAlign-1.0-beta18-Linux-x64.tar.gz` | Other 64-bit Linux, unpack and run `LimeAlign` |
| `Qt-sources-….tar` | Source code of Qt and PySide6, required by their license. You do not need it to run the program |

Beta: tested on Linux with a simulator. Save your DSP configuration first and start at low volume.
