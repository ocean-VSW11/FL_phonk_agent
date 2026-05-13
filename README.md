# Phonk House MIDI Agent

A local, browser-based Phonk / Drift Phonk MIDI sketchpad for quickly generating FL Studio-ready MIDI ideas and matching them with samples from your own library.

The project is intentionally lightweight: the main app is a single HTML file, and the sample scanner is a dependency-free Python script.

## What It Does

- Generates Phonk / Drift Phonk MIDI sketches in the browser.
- Exports one combined MIDI file or separated stem MIDI files.
- Previews the generated pattern on a simple piano-roll style grid.
- Scans your local sample packs and classifies kicks, hats, cowbells, basses, vocals, FX, loops, and melodic one-shots.
- Recommends a sample kit based on the current key, BPM, preset, energy, and tags.
- Copies the selected samples into a clean `output/kits/<kit_name>/` folder for use in FL Studio.

## Project Status

This is a practical local music-production helper, not a polished SaaS app. It is designed for producers who want fast MIDI starting points and a lightweight way to organize local phonk samples.

The repository does not include commercial sample packs. Bring your own samples.

## Repository Layout

```text
FL_phonk_agent/
├─ phonk_midi_agent.html          # Main browser app
├─ tools/
│  └─ sample_indexer.py           # Sample scanner and kit builder
├─ sample/
│  └─ .gitkeep                    # Put your local sample packs here
├─ output/
│  ├─ .gitkeep                    # Generated indexes and reports go here
│  └─ kits/
│     └─ .gitkeep                 # Generated sample kits go here
├─ README.md
├─ LICENSE
├─ .gitattributes
└─ .gitignore
```

## Requirements

- A modern browser: Chrome, Edge, Firefox, or Safari.
- Python 3.10 or newer for sample scanning and kit generation.
- No Python package install is required. `tools/sample_indexer.py` only uses the Python standard library.

## Quick Start

### 1. Clone The Repository

```bash
git clone https://github.com/<your-name>/<your-repo>.git
cd <your-repo>
```

### 2. Add Your Samples

Place your sample packs inside:

```text
sample/
```

Example:

```text
sample/
└─ My Phonk Sample Pack/
   ├─ One Shots/
   └─ Loops/
```

### 3. Build The Sample Index

On macOS / Linux:

```bash
python3 ./tools/sample_indexer.py \
  --root ./sample \
  --json ./output/sample_index.json \
  --html ./output/sample_scan_report.html
```

On Windows PowerShell:

```powershell
py -3 .\tools\sample_indexer.py `
  --root .\sample `
  --json .\output\sample_index.json `
  --html .\output\sample_scan_report.html
```

This creates:

- `output/sample_index.json`
- `output/sample_scan_report.html`

### 4. Open The App

You can double-click:

```text
phonk_midi_agent.html
```

If your browser blocks local file access to `output/sample_index.json`, start a local static server from the project root.

macOS / Linux:

```bash
python3 -m http.server 8000
```

Windows PowerShell:

```powershell
py -3 -m http.server 8000
```

Then open:

```text
http://localhost:8000/phonk_midi_agent.html
```

## Generate A Sample Kit

The app can copy a recommended set of samples into `output/kits/`. The command below is an example. The browser app can generate a similar command for the current preset, BPM, key, and seed.

macOS / Linux:

```bash
python3 ./tools/sample_indexer.py \
  --root ./sample \
  --json ./output/sample_index.json \
  --html ./output/sample_scan_report.html \
  --kit ./output/kits/kit_dark_drift_e_128bpm_phonk-001 \
  --key E \
  --bpm 128 \
  --tags dark,dirty,drift \
  --seed phonk-001
```

Windows PowerShell:

```powershell
py -3 .\tools\sample_indexer.py `
  --root .\sample `
  --json .\output\sample_index.json `
  --html .\output\sample_scan_report.html `
  --kit .\output\kits\kit_dark_drift_e_128bpm_phonk-001 `
  --key E `
  --bpm 128 `
  --tags dark,dirty,drift `
  --seed phonk-001
```

The kit folder includes subfolders such as:

- `kick/`
- `snare_clap/`
- `hat/`
- `cowbell/`
- `bass/`
- `lead_synth/`
- `fx/`
- `loops_optional/`

It also writes a `manifest.json` so you can see which original sample each copied file came from.

## Path Rules

Run commands from the project root. This keeps the project portable across Windows, macOS, and Linux.

| Use case | Recommended path |
| --- | --- |
| Sample scanner | `./tools/sample_indexer.py` or `.\tools\sample_indexer.py` |
| Sample folder | `./sample` or `.\sample` |
| Generated index | `./output/sample_index.json` or `.\output\sample_index.json` |
| Generated kits | `./output/kits/<kit_name>` or `.\output\kits\<kit_name>` |

Avoid hard-coded machine-specific paths such as:

```text
/Users/name/project/...
C:\Users\name\project\...
```

## Git And Sample Packs

The default `.gitignore` keeps the repository clean:

- Local sample packs are ignored.
- Generated sample indexes and reports are ignored.
- Generated kit folders are ignored.
- macOS and Python cache files are ignored.

This protects you from accidentally committing large audio files, commercial sample packs, or generated files with local absolute paths.

If you want to publish demo samples, put only small, redistributable audio files in a separate folder and update `.gitignore` intentionally.

If you want to version a private large sample library, consider Git LFS:

```bash
git lfs install
git lfs track "*.wav"
git lfs track "*.mp3"
git lfs track "*.flac"
git lfs track "*.aif"
git lfs track "*.aiff"
git add .gitattributes
```

## Workflow With FL Studio

1. Generate a MIDI sketch in `phonk_midi_agent.html`.
2. Download the combined MIDI for a quick full idea, or download stems for separate tracks.
3. Generate a sample kit from the current preset.
4. Drag MIDI files and kit samples into FL Studio.
5. Replace the guide sounds with your own sampler or instrument setup.
6. Adjust pitch, swing, velocity, arrangement, and mixing by ear.

## Troubleshooting

### The Browser Does Not Load `sample_index.json`

Browsers sometimes block `file://` reads. Use one of these options:

- Select `output/sample_index.json` manually in the app.
- Run a local server with `python3 -m http.server 8000` or `py -3 -m http.server 8000`.

### The Scanner Finds Zero Samples

Check that your audio files are inside `sample/` and use one of these extensions:

```text
.wav .mp3 .flac .aif .aiff .ogg
```

Then run the scanner again from the project root.

### The Kit Recommendation Looks Wrong

Open:

```text
output/sample_scan_report.html
```

The scanner classifies files mostly from folder names and file names. Clear names such as `Kick`, `Snare`, `Cowbell`, `Bass Loops`, `Vocal Chops`, and `FX` will produce better results.

## License

MIT License. See `LICENSE`.
