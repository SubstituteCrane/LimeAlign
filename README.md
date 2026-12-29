[По-русски](README.ru.md)

# Lime Align

Free automation tool for aligning multiple subwoofers using miniDSP or any DSP.

Most tools stop at the prediction. Lime Align closes the loop: it measures the subs, calculates delay, polarity, all-pass and PEQ, uploads the filters, measures again and corrects the difference until the result matches the calculation, or tells you that it could not get there.

> **Beta.** Save your miniDSP configuration to a file first and start at low volume. Filters cannot be read back from a miniDSP.

## What it does

- **Measures** each sub with a USB microphone, muting the others by itself. REW text exports with phase work too.
- **Matches levels** of the subs, near field or at the main seat.
- **Calculates** filters for the main seat and the other seats, and shows the prediction before anything is written.
- **Feedback EQ**: uploads, measures, compares with the prediction, corrects and repeats.
- **Rolls back** in one click. The matched levels stay.
- **Shared PEQ** (optional): the subs are aligned with their own filters, then one common PEQ on the input evens out the sum.
- **Target curve**: flat, house curve, from a file (Dirac, REW, .frd, .csv) or your own by dragging points, with a visible tolerance band.
- **Linkwitz transform** calculator for sealed subs, with boost limit and subsonic.
- **Phase view**: all subs together, each sub, or the difference between them with zones where they help or cancel.
- **Speakers**: finds the stage center and blends the subs with the main speakers at the crossover.
- **Analysis**: impulse, waterfall, spectrogram, T60, C80, group delay, harmonics and THD of each sub, and an experimental zone map between the measured positions.
- **Bass physics**: a built-in, searchable guide to subs and rooms, from the basics to the numbers, in English and Russian.
- **SPL meter** with a live spectrum, and a **generator** that plays on the sub you choose.

It is not a REW replacement and not room correction. It gets several subs to behave like one, and your receiver can take over from there.

## What it can control

| | How |
|---|---|
| miniDSP | Automatically over USB, through the separate free program [minidsp-rs](https://github.com/mrene/minidsp-rs), or with exported files |
| Equalizer APO (Windows) | Automatically, for subs connected to the computer's sound card |
| Anything else | Describe your equalizer (bands, limits, steps) and type the settings in |

## Download

Ready-made builds for Windows and Ubuntu 22.04 or newer are in [Releases](https://github.com/SubstituteCrane/LimeAlign/releases). They do not need Python. Windows may warn about an unknown publisher because the program has no paid signature: press *More info*, then *Run anyway*.

## Run from source

Python 3.10 or newer.

Windows:

    py -m pip install -r requirements.txt
    py limealign_qt.py

Linux:

    sudo apt install python3-venv libportaudio2 libxcb-cursor0
    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt
    .venv/bin/python limealign_qt.py

## First steps

Press **?** at the top right: the whole workflow, how to export from REW, how everything works. To try it without any hardware, press *Open the example*, then the gear, allow access and choose *Simulator*.

## Privacy and safety

The program works offline and needs no administrator rights. It only starts minidsp-rs, if you point it to that program, and only opens the project or releases page in your browser when you press the button. `check_safety.py` checks the source for network access and dangerous calls. Settings are kept in `.limealign_qt.json` in your home folder.

## Build it yourself

    pip install -r requirements.txt pyinstaller
    pyinstaller --noconfirm release/limealign.spec

GitHub Actions does the same for Windows and Ubuntu: *Actions → Build → Run workflow*. Pushing a tag with the version, such as `v1.0-beta11`, also prepares a draft release.

## License

[GNU GPL 3.0](LICENSE). Author: SubstituteCrane. The code was written with AI help (Claude). Components of the ready-made builds are listed in [release/THIRD_PARTY.md](release/THIRD_PARTY.md).

miniDSP, REW, Equalizer APO and other names are trademarks of their owners. This project is not affiliated with them.
