## What's new since beta 16

**One chart for the whole program.** Every chart now works the same way and remembers how you set it up.

- **Right-click menu** (or the “⋯” button): smoothing for the picture only, colours, hiding curves, zoom, copying as a picture or as numbers. Each page adds its own items, for example *Target level here* on Optimization.
- **Names above the chart.** Click to hide a curve, double-click to leave only that one, hover to highlight it.
- **A sub has one colour everywhere.** Seats have their own colours, so a sub is no longer mistaken for a seat.
- **Compare.** Freeze a curve and keep changing the rest, or show the difference of two curves.
- **Marks A and B** (Shift and click), **notes**, a zoom frame, and a fixed 50 dB scale for fair comparison by eye.
- **The hint at the cursor explains.** It gives the shift between the subs in degrees and milliseconds, and says whether together they are louder or quieter than one of them.
- **Causes of peaks and dips** at the main seat: the subs cancel each other, or the room does it.
- **All positions** can show the spread between the seats and their mean.
- **Harmonics** have names now.

**Filters by hand.** *Optimization → Filters → right click → Edit by hand.* Drag the bands with the mouse, set delay, gain and polarity, and see the response of the whole system change at once. Lock what you like, and *Fill in the rest* finds everything else. The first change makes a copy, so the original scenario stays as it was. Undo and redo work.

**Running microphone graph** on *Microphone* and *Feedback EQ*: level, background noise and overload. It runs during measurements, or whenever you switch it on. Nothing is recorded.

**Advice** warns when the receiver volume was changed between the measurements of one seat. This works for sweeps made with this version.

Also: the target level can be dragged on the chart. The filter chart is shown first, and the table is in its menu. The F11 button is now called *Full screen*.

Projects from earlier versions open as before.

## Which file to download

| File | For |
|---|---|
| `LimeAlign-1.0-beta17-Windows-Setup.exe` | Windows, installer, no administrator rights needed |
| `LimeAlign-1.0-beta17-Windows-Portable.zip` | Windows, unzip and run `LimeAlign.exe` |
| `limealign_1.0-beta17_amd64.deb` | Ubuntu 22.04 or newer |
| `LimeAlign-1.0-beta17-Linux-x64.tar.gz` | Other 64-bit Linux, unpack and run `LimeAlign` |
| `Qt-sources-….tar` | Source code of Qt and PySide6, required by their license. You do not need it to run the program |

Beta: tested on Linux with a simulator. Save your DSP configuration first and start at low volume.
