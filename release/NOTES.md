## What's new since beta 18

**A new interface.** Five steps on the left lead from the first measurement to the check of the result: Preparation, Levels, Measurements, Run, Verification. Each step shows what is already done, and one main button at the bottom says what to do next. All charts, the analysis and the filter search are still there.

| Before | Now |
|---|---|
| Measurements: subs, positions, outputs | Step 1, Preparation, with a plan of the room |
| Matching the sub levels | Step 2, Levels |
| Microphone, and the list of files | Step 3, Measurements |
| Optimization | Step 4, Run. The underlined words above the chart are the settings; the wrench button opens all of them |
| Feedback EQ | Step 5, Verification |
| Hardware | Settings |
| SPL meter and generator | The line at the top, on every page |
| Panels, full screen, theme, language | The View menu, the last button at the top right |

After measuring the levels the program no longer asks in a separate window: choose the way on the Levels page and press Match.

**Built-in link to the miniDSP 2x4 HD.** Settings → Link → Built-in. Nothing to install. **It is new and has not been tested on a real device yet.** Save your configuration in the miniDSP app first, and make the first write to a spare preset with the amplifiers off. minidsp-rs stays the default.

**"Do not smear in time" gives a flatter result.** When an all-pass filter turns out to be useless, its place now goes to the PEQ, and a second pass finds the best use for it. In 12 synthetic rooms the average deviation went from 1.88 to 1.62 dB. A run with this option takes about twice as long. Runs without it give the same result as in beta 18.

**Smaller changes**

- The grid of the charts is easier to see in both themes.
- The program uses less of the processor while it is idle.

**Projects.** Files and settings from beta 18 open as before, and beta 18 opens projects saved by this version.

## Which file to download

| File | For |
|---|---|
| `LimeAlign-1.0-beta19-Windows-Setup.exe` | Windows, installer, no administrator rights needed |
| `LimeAlign-1.0-beta19-Windows-Portable.zip` | Windows, unzip and run `LimeAlign.exe` |
| `limealign_1.0-beta19_amd64.deb` | Ubuntu 22.04 or newer |
| `LimeAlign-1.0-beta19-Linux-x64.tar.gz` | Other 64-bit Linux, unpack and run `LimeAlign` |
| `Qt-sources-….tar` | Source code of Qt and PySide6, required by their license. You do not need it to run the program |

Beta: tested on Linux with a simulator. Save your DSP configuration first and start at low volume.
