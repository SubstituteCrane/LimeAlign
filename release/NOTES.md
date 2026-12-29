## What's new

- **Fine tuning.** A second method now follows the search and polishes all the numbers at once. In the bundled example the bass at the main seat gets flatter in about the same time, and fewer generations are needed.
- **Where to put the subs.** A new window on Measurements: measure one sub at several possible places, and the program compares all combinations.
- **Importance** of each seat: 2 counts twice, 0 is ignored.
- **Reliability.** Under the chart you see what happens to the flatness if the microphone moves by 5–10 cm.
- **Do not smear in time.** A new option for the run: an all-pass stays only when it clearly helps.
- **Impulse.** Arrival is now the moment by which half of the energy has come, marked on the chart. Curves can be hidden, and Before and After can be compared at equal loudness. Curves can be hidden on Group delay too.
- **Sub limits** are back in the settings of the run, with a button that applies them to all subs.
- **Search settings** have clearer names, hints and the real number of candidates.
- **Charts.** In the hint at the cursor dashed lines have a square with one pale half.
- **Hardware** can be reset to the defaults. Levels, calibration and projects stay.
- **Licenses.** Every build now carries the license texts of all its parts: *Help → About → Licenses*.
- A picture greets you at the very first start and lives in About.
- Help, Bass physics and Advice are updated. All comments in the code are in English.

Projects from earlier versions open as before, and their scenarios do not change. A new run will give different filters.

## Which file to download

| File | For |
|---|---|
| `LimeAlign-1.0-beta12-Windows-Setup.exe` | Windows, installer, no administrator rights needed |
| `LimeAlign-1.0-beta12-Windows-Portable.zip` | Windows, unzip and run `LimeAlign.exe` |
| `limealign_1.0-beta12_amd64.deb` | Ubuntu 22.04 or newer |
| `LimeAlign-1.0-beta12-Linux-x64.tar.gz` | Other 64-bit Linux, unpack and run `LimeAlign` |
| `Qt-sources-….tar` | Source code of Qt and PySide6, required by their license. You do not need it to run the program |

Beta: tested on Linux with a simulator. Save your DSP configuration first and start at low volume.
