## What's new since beta 20

**Errors in plain words.** Instead of a line from the sound driver, the window now says what happened, why, and what to do, and a button leads to the right place. For example, when the chosen output has 2 channels and the program is set to 8, it gives both numbers and the settings to change. The original text is still there under Details, ready to copy. An error inside the program no longer passes in silence either.

**Settings have a window of their own.** It opens over the page you are on, and the page stays as it was. Changes are saved at once, as before.

**The generator and the SPL meter stay on top of other windows**, so they remain in sight next to a player or REW. The tick at the bottom turns this off. Both windows now also close with the cross and with Esc: before, they stayed open.

**Text on a Mac has the right size.** macOS counts points differently, and the text came out a quarter smaller than the fields around it. The program also no longer asks macOS for fonts it does not have. This is for running from source: there is no ready build for macOS.

**Microphone calibration files** with a decimal comma (`20,0 -0,5`) and files saved as Unicode text are read correctly.

**Smooth lines on the charts.** Curves used to be drawn with 48 points per octave, and the short straight pieces between them showed as small corners, most of all on a large screen. Now there are 192 points per octave, as many as the built-in measurement stores. This applies to the response and phase charts of the program and to the charts saved as pictures.

**Softer smoothing of the picture.** It now uses a bell-shaped window, the same kind as in REW, instead of one with sharp edges. The usual 1/12 octave is about as strong as before. 1/48 octave used to change nothing at all, and now it works.

**Where there are few points, the line runs smoothly through them**: filters, the target curve, feedback rounds, THD, group delay, the lowest frequencies of REW files. It passes through every point and adds no new peaks.

In the charts only the picture has changed. Measurements, the run, the filters and the figures on the pages are the same as in beta 20. The line itself moves a little: in the example project by about 0.1 dB, and by up to 0.7 dB in narrow dips, where the old chart skipped points. Projects and settings open both ways.

**Coming from an older version?** See the notes of [beta 20](https://github.com/SubstituteCrane/LimeAlign/releases/tag/v1.0-beta20) (even grid, own range on the Levels page) and [beta 19](https://github.com/SubstituteCrane/LimeAlign/releases/tag/v1.0-beta19) (new interface, built-in link to the miniDSP 2x4 HD). The built-in link has still not been tested on a real device: save your configuration in the miniDSP app first, and make the first write to a spare preset with the amplifiers off.

## Which file to download

| File | For |
|---|---|
| `LimeAlign-1.0-beta21-Windows-Setup.exe` | Windows, installer, no administrator rights needed |
| `LimeAlign-1.0-beta21-Windows-Portable.zip` | Windows, unzip and run `LimeAlign.exe` |
| `limealign_1.0-beta21_amd64.deb` | Ubuntu 22.04 or newer |
| `LimeAlign-1.0-beta21-Linux-x64.tar.gz` | Other 64-bit Linux, unpack and run `LimeAlign` |
| `Qt-sources-….tar` | Source code of Qt and PySide6, required by their license. You do not need it to run the program |

Beta: tested on Linux with a simulator. Save your DSP configuration first and start at low volume.
