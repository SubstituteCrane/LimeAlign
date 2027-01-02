<p align="center"><img src="docs/logo.png" width="320" alt="A subwoofer with a lime instead of a cone"></p>

<h1 align="center">Lime Align</h1>

<p align="center"><b>Makes several subwoofers work as one: measures them, calculates the filters, writes them to your miniDSP, then measures again to check that it worked.</b></p>

<p align="center">Free · Windows and Linux · Offline · English and Russian<br>
<a href="https://github.com/SubstituteCrane/LimeAlign/releases">Download</a> · <a href="#a-typical-session">How to use it</a> · <a href="#without-a-minidsp">Without a miniDSP</a> · <a href="README.ru.md">По-русски</a></p>

![The Run step: the bass before the filters (dashed) and after them (white)](docs/optimization.png)

> **Beta.** So far it has been tested mostly on the built-in simulator, so reports from real rooms are very welcome. Save your miniDSP configuration to a file first and start at low volume: filters cannot be read back from a miniDSP.

## Why it exists

Two or more subs can give much better bass than one, but only if they are aligned with each other. Otherwise they cancel at some frequencies, boom at others, and every seat sounds different.

The usual way is long: measure, export, calculate in another program, export again, import into the miniDSP, measure again, find that reality differs from the prediction, start over.

**Lime Align was built around closing that loop.** Direct control of the miniDSP is what the project started from, and the rest grew around it.

## The core: a closed loop with your miniDSP

```mermaid
flowchart LR
    A[Measure<br>each sub] --> B[Calculate<br>filters]
    B --> C[Write to<br>the miniDSP]
    C --> D[Measure<br>again]
    D --> E{Matches the<br>prediction?}
    E -- yes --> F[Done]
    E -- no --> G[Refine<br>the model]
    G --> B
```

With a miniDSP connected over USB, the program does the work that is normally done by hand:

- **Mutes the other subs** and measures each one alone, then all of them together.
- **Matches the levels** of the subs by writing the output gains.
- **Writes the result** to the preset you choose: PEQ, all-pass, delay, polarity, gain and subsonic filter for each sub.
- **Feedback EQ** measures what really came out and compares it with the prediction. If they differ, it corrects its model, recalculates, writes and measures again, for as many rounds as you allow. If it cannot reach the tolerance, it says so and keeps the last filters it measured.
- **Rolls back** in one click. The filters go, the matched levels stay.

Before every write the program asks and shows the preset number. Outputs without subs and other presets are not touched. The input is changed only if you turn on the shared PEQ.

![Feedback EQ: the second round matches the prediction](docs/feedback.png)

*The simulator with a hidden error added on purpose: one output is 1.6 ms late and 2 dB quieter. Round 1 finds the mismatch, round 2 matches the prediction.*

Choose the link in Settings:

- **[minidsp-rs](https://github.com/mrene/minidsp-rs)**, a separate free program. Lime Align starts it, and it talks to the device. This is the default.
- **Built-in link**, for the miniDSP 2x4 HD only. Nothing to install. It is new and has not been tested on a real device yet, so make the first write to a spare preset with the amplifiers off. The protocol comes from minidsp-rs (Apache-2.0), rewritten in Python. On Linux the `.deb` package sets up USB access by itself; with the `.tar.gz`, copy `70-limealign-minidsp.rules` from the `_internal` folder to `/etc/udev/rules.d` once and plug the miniDSP in again.

| | |
|---|---|
| Designed for | miniDSP 2x4 HD |
| Subs controlled automatically | up to 4, on outputs 1 to 4 |
| Other models | those supported by minidsp-rs may work, but have not been tested. Set the right DSP rate in Settings |

## Without a miniDSP

The calculation is the same. Only the way the filters reach your equalizer changes.

| Your equalizer | How it works |
|---|---|
| **Equalizer APO** (Windows) | Fully automatic, with the same feedback loop, for subs connected to the computer's sound card |
| **Any other DSP, receiver or subwoofer app** | Describe it once: how many bands, which limits and steps. The program then finds only settings you can really dial in, and you type them in |
| **Files only** | Export biquads for miniDSP, filters for REW and Equalizer APO, or a summary to type in |

## What else it does

### Measurement

- **Room plan**: place the subs and the seats on it, and the program shows where the microphone goes next.
- **Levels**: the subs are compared frequency by frequency, at 20–80 Hz or in a range you set on the chart. Turn the loud ones down, the quiet ones up, or type your own gains.
- Built-in sweep measurement with a USB microphone such as a UMIK, with a timing reference so the delays are real.
- A wake-up tone before every sweep. The program checks that the sub plays from the very start and that the timing chirp was really heard, and stops if not.
- Two calibration files: 90° for the seats and 0° for close to the cone. The program picks the right one.
- Imports REW measurements (text with phase, impulse as WAV) and `.frd`. Positions and subs are recognized from the file names.
- Checks the files and warns about missing phase, smoothing, a missing timing reference or a cut tail.
- Shows a running graph of what the microphone hears, with the background noise and overload. Nothing is recorded.
- Notices when the receiver volume was changed between measurements.
- Guides you through all the seats in the right order. A table of seats and subs shows all measurements at once: what is there and what is still missing.
- WASAPI exclusive mode on Windows, to bypass the system mixer.

![The Measurements step: the room plan and the table of measurements](docs/measurements.png)

### Run

- The settings read as one sentence above the chart: the goal, the range, what may change. Click the underlined words to change them, or press the wrench button for all settings at once.
- Finds delay, polarity, all-pass, PEQ and gain for all subs at once. You choose what may change.
- Weighs three goals: a flat response at the main seat, small differences between seats, and as little cancellation between the subs as possible. Ready modes or your own weights.
- Limits for each sub: maximum boost and cut, no boost below a frequency, subsonic, number of filters, delay.
- **Shared PEQ**: the subs are first aligned with their own filters, then one common PEQ on the input evens out the sum.
- **Target curve**: flat, house curve, from a file (Dirac Live, REW, `.frd`, `.csv`) or your own, drawn by dragging points. The tolerance band shows what counts as fine, and the program can aim to stay inside it.
- **Fine tuning** follows the search and polishes all the numbers at once.
- **Importance** of each seat: the sofa can count more than the chair in the corner.
- **Reliability**: shows what happens to the result if the microphone moves by 5–10 cm.
- **Do not smear in time**: an option that keeps an all-pass only when it clearly helps. The PEQ gets the places of the ones taken out.
- **Filters by hand**: drag the bands with the mouse and see the response of the whole system change at once. Lock what you like and let the program find the rest. The original scenario is never touched.
- **Causes**: the largest peaks and dips are labelled. You see whether the subs cancel each other there, which can be fixed, or the room does it, which a filter cannot fix.
- **Phase view** shows where the subs help each other and where they cancel.
- Every run is kept as a scenario, so you can compare several and upload any of them.

![Editing the filters by hand: the response of the system on the left, the filters on the right](docs/manual.png)

### Charts

Curves are drawn with 192 points per octave, so the lines are smooth. All charts work the same way. A right click opens the menu: smoothing, colours, hiding curves, frozen copies for comparison, the difference of two curves, two marks with the distance between them, notes, copying as a picture or as numbers. The hint at the cursor says in plain words what the subs do to each other at that frequency.

### Where to put the subs

Measure one sub at every place where it could stand. The program adds the measurements up in all combinations and shows the best ones: how flat, how alike the seats are, and how much output is left at the bottom. Identical subs need only one to be measured.

![Comparing places for the subs](docs/places.png)

*Shown in the simulator, with made-up responses for the places.*

### Subs and speakers

- **Sub profile**: measured close to the cone and the port, it finds the port tuning and sets safe limits.
- **Linkwitz transform** calculator for sealed subs, with the boost and power it costs.
- **Stage center**: finds which speaker arrives earlier or plays louder, and by how much.
- **Blend with the speakers**: aligns the subs with the main speakers around the crossover.

### Analysis, before and after

Impulse with the arrival of each sub, waterfall, spectrogram, decay time (T60), clarity (C80), group delay, harmonics and THD of each sub. There is also an experimental map of the bass between the measured seats.

![Waterfall before and after](docs/waterfall.png)

### Help along the way

- **Advice** looks at your project and says what to do next or what looks wrong, often with a button that fixes it.
- **Bass physics** is a searchable guide of twelve articles, from the basics to the numbers: room modes, what an equalizer can and cannot fix, placement, crossovers, myths.
- **SPL meter** with a live spectrum, and a **tone generator** that can play on one chosen sub. Both windows stay on top of the others; a tick turns this off.
- **Errors in plain words**: the window says what happened, why, and what to do, and a button leads to the place where it is fixed.
- **Simulator**: try everything, uploads and feedback included, with no hardware and no sound.

![Bass physics, the article on placement](docs/bass-physics.png)

## What to expect

The bundled example has two subs and three seats. One run with the shared PEQ gives this prediction:

| | Before | After |
|---|---|---|
| Deviation from flat at the main seat, 20–120 Hz | 4.8 dB | 0.7 dB |
| Difference between the seats | 2.0 dB | 1.5 dB |
| Strongest cancellation between the subs | 8.9 dB | 1.3 dB |

Your room will give different numbers. Some things no filter can fix: a deep dip caused by the room itself is better solved by moving a sub or the seat. The program says so instead of pouring power into the dip.

## What you need

- Two or more subwoofers. One also works, for PEQ only.
- A measurement microphone, or measurements made in REW.
- For automatic control: a miniDSP 2x4 HD, another miniDSP with [minidsp-rs](https://github.com/mrene/minidsp-rs), or Equalizer APO.
- Windows, or Ubuntu 22.04 or newer. Other 64-bit Linux systems can use the `.tar.gz`.

## A typical session

The five steps are on the left, each showing what is already done. The main button at the bottom always says what to do next.

1. **Preparation.** Crossovers on the subs at maximum, room correction in the receiver off, volume set and not touched again. The checklist is on the same page.
2. **Levels.** The program measures the subs in turn and shows the difference. One room peak does not decide. Usually the subs are compared at 20–80 Hz; **My own range** compares them where you need it. Choose how to match them.
3. **Measurements.** The side seats first and the main seat last. Leave the microphone there.
4. **Run.** Press *Run*, look at the prediction and upload the filters.
5. **Verification.** Feedback EQ measures what came out and corrects it. A plain verification measurement is there too.
6. **At the end, restore the crossover** in the receiver, blend with the speakers and run room correction on the receiver, if it has one. To it, your subs are now one even sub.

![The Levels step: one sub is 4 dB louder than the other](docs/levels.png)

To look around first, click the project name at the top and choose *Open the example*. To try the upload and feedback as well, press *Turn on the simulator* at the bottom of the Preparation step.

## Download

Ready-made builds are in [Releases](https://github.com/SubstituteCrane/LimeAlign/releases). They do not need Python.

- **Windows**: an installer, or a portable zip.
- **Ubuntu 22.04 or newer**: a `.deb` package.
- **Other Linux**: a `.tar.gz`.

Windows may warn about an unknown publisher, because the program has no paid signature: press *More info*, then *Run anyway*.

## What it is not

- **Not a replacement for REW.** REW measures and shows everything. Lime Align does one job.
- **Not full-range room correction.** It works on the bass. Dirac, Audyssey or YPAO can take over from there.

## How the calculation works

The program takes the measurement of each sub with phase and adds them up as the room does. It tries many combinations of settings, scores each one, and mixes the best ones into new candidates, generation after generation. This is called differential evolution. Then a second method, a quasi-Newton descent, moves all the numbers together to the bottom of the best hollows found. The whole search is repeated several times from different starts, and the best result wins. These restarts run side by side, one per processor core, so a run takes seconds. No sound is played during a run and nothing is written. The same measurements and settings give the same result in the same version.

## Privacy and safety

- Works offline. It opens your browser only when you press a button for the project page.
- Needs no administrator rights.
- Hardware access is off until you turn it on.
- Limits on boost, a subsonic filter and warnings about risky settings help protect the drivers, but the volume is up to you.
- During a calculation the program starts copies of itself to use all processor cores. They get numbers and return numbers, and close when the run ends. Apart from that it only ever starts `minidsp-rs`, the tool you point it to. With the built-in link it does not start that either.
- `check_safety.py` scans the source for network access and dangerous calls.
- Settings are kept in `.limealign_qt.json` in your home folder, and each project in a single `.limealign` file.

## Planned

- CamillaDSP support.
- Tests with more miniDSP models.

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

<details>
<summary>Build it yourself</summary>

    pip install -r requirements.txt pyinstaller
    pyinstaller --noconfirm release/limealign.spec

GitHub Actions does the same for Windows and Ubuntu: *Actions → Build → Run workflow*. It tests the builds and puts the files into a draft release. The text of the release comes from `release/NOTES.md`.

</details>

## Feedback

Tried it in a real room? Please open an [issue](https://github.com/SubstituteCrane/LimeAlign/issues) and tell which equalizer and subs you have, what worked and what did not. A project file helps a lot. It holds your measurements and the names you gave them, so look through it before sharing.

## License

[GNU GPL 3.0](LICENSE). Author: SubstituteCrane. The code was written with AI help (Claude). Components of the ready-made builds are listed in [release/THIRD_PARTY.md](release/THIRD_PARTY.md).

miniDSP, REW, UMIK, Equalizer APO, Dirac Live, Audyssey, YPAO and other names are trademarks of their owners. This project is not affiliated with them.
