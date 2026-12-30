## What's new since beta 12

- **All processor cores at work.** Restarts are computed side by side, each on its own core. Choosing places for the subs uses all cores too.
- **The calculation itself is about twice as fast**, on any computer and in every mode.
- **Better results by default.** A run now makes 6 restarts instead of 2 and keeps the best one. In tests the best of six was clearly better than the best of two.
- **The result does not depend on the processor.** The same measurements and settings give the same filters with one core or with many.
- **More precise filter model.** Low filters at a high sample rate no longer lose digits to rounding.

While a run lasts, the task manager shows several Lime Align: these are copies of the program itself. They use no network and close when the run ends. If an antivirus blocks them, the program computes everything in one process, only slower.

Projects from earlier versions open as before and keep their own number of restarts. To use the new default there, set *Restarts* to 6 on Optimization. A new run may give slightly different filters than beta 12.

## Which file to download

| File | For |
|---|---|
| `LimeAlign-1.0-beta14-Windows-Setup.exe` | Windows, installer, no administrator rights needed |
| `LimeAlign-1.0-beta14-Windows-Portable.zip` | Windows, unzip and run `LimeAlign.exe` |
| `limealign_1.0-beta14_amd64.deb` | Ubuntu 22.04 or newer |
| `LimeAlign-1.0-beta14-Linux-x64.tar.gz` | Other 64-bit Linux, unpack and run `LimeAlign` |
| `Qt-sources-….tar` | Source code of Qt and PySide6, required by their license. You do not need it to run the program |

Beta: tested on Linux with a simulator. Save your DSP configuration first and start at low volume.
