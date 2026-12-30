## An important fix for miniDSP users

**Measurements with a miniDSP controlled over USB could lose the lowest bass.** Before every sweep the program selected the miniDSP preset again. This resets the device, its outputs stay silent for a few seconds, and the start of the sweep was lost. All subs then seemed to stop at the same frequency, for example at 28 Hz.

**If you measured with beta 14 or earlier and a miniDSP over USB, measure again**, then run the optimization again. Imported REW files are not affected.

## What's new since beta 14

- **Harmonics and THD redone.** The old charts fell apart into scraps when the sub played quietly, and room noise could pass for distortion. Now the noise is averaged, drawn as a grey area, and never counted. Where distortion is hidden by noise you see “less than …”, not 0 %. The program says when the volume is too low for a fair picture. All subs share one scale, so no curve is cut off. Existing measurements are shown better too; measure again for the most exact result.
- **Microphone page.** The chart follows the chosen position and shows the measurements that the run will use. A line above it tells if something is missing.
- The preset is selected only when it is not on already. After a write the program waits until the miniDSP plays again.
- **A wake-up tone before every sweep.** It wakes the receiver and subs in auto standby. The program checks that the tone was heard from the start, and measures again if it was not. The length is set in *Hardware → Sweep*.
- **A strict check of the timing chirp.** If the chirp was not heard, the measurement stops. Earlier a lost chirp could sometimes pass and give wrong delays.
- **Fairer level matching at the main seat.** The subs are compared at every frequency from 20 to 80 Hz, and the typical difference is used. Earlier one strong room peak could decide, and a sub was turned down too much.
- **Your own gains.** *Measurements → Sub level matching → My own values* sets the gain of every sub by hand.
- **Advice** warns about old measurements where all subs drop off at the same low frequency.

Projects from earlier versions open as before.

## Which file to download

| File | For |
|---|---|
| `LimeAlign-1.0-beta16-Windows-Setup.exe` | Windows, installer, no administrator rights needed |
| `LimeAlign-1.0-beta16-Windows-Portable.zip` | Windows, unzip and run `LimeAlign.exe` |
| `limealign_1.0-beta16_amd64.deb` | Ubuntu 22.04 or newer |
| `LimeAlign-1.0-beta16-Linux-x64.tar.gz` | Other 64-bit Linux, unpack and run `LimeAlign` |
| `Qt-sources-….tar` | Source code of Qt and PySide6, required by their license. You do not need it to run the program |

Beta: tested on Linux with a simulator. Save your DSP configuration first and start at low volume.
