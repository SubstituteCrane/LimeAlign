## What's new since beta 19

**An even logarithmic grid on all frequency charts.** The lines now stand at 20, 30, 40 … 90, 100, 200 and so on, over the whole range from 1 Hz to 40 kHz. Before, some were missing (70 and 90) and some were extra (15, 120 and 150), so the grid looked uneven. Zoom in and finer lines appear between them.

**Match the sub levels in a range of your own.** On the Levels page the subs are still compared at 20–80 Hz (40–80 Hz in the near field). Turn on “My own range” to compare them elsewhere: drag the two handles on the chart or type the frequencies, from 10 to 300 Hz. The page shows how far apart the subs are there and in the usual range, and warns when the range is so narrow that one room peak may decide. The range is saved in the project, separately for the main seat and the near field. Beta 19 opens such projects, but ignores the range and drops it when it saves them.

**A wrench for Settings** at the bottom left, the same as on the button with all settings of the run.

The run and the filters are calculated as in beta 19, and with the usual range so are the levels.

**Coming from beta 18?** The new interface, the built-in link to the miniDSP 2x4 HD and the other changes are described in the [notes of beta 19](https://github.com/SubstituteCrane/LimeAlign/releases/tag/v1.0-beta19). The built-in link has still not been tested on a real device: save your configuration in the miniDSP app first, and make the first write to a spare preset with the amplifiers off.

## Which file to download

| File | For |
|---|---|
| `LimeAlign-1.0-beta20-Windows-Setup.exe` | Windows, installer, no administrator rights needed |
| `LimeAlign-1.0-beta20-Windows-Portable.zip` | Windows, unzip and run `LimeAlign.exe` |
| `limealign_1.0-beta20_amd64.deb` | Ubuntu 22.04 or newer |
| `LimeAlign-1.0-beta20-Linux-x64.tar.gz` | Other 64-bit Linux, unpack and run `LimeAlign` |
| `Qt-sources-….tar` | Source code of Qt and PySide6, required by their license. You do not need it to run the program |

Beta: tested on Linux with a simulator. Save your DSP configuration first and start at low volume.
