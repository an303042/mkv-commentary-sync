# MKV Commentary Sync

<p align="center">
  <img src="assets/icons/app_icon.png" alt="MKV Commentary Sync icon" width="160">
</p>

Adds commentary or dub tracks from one MKV edition of a film to another edition, with timing offset and simple linear drift automatically detected and corrected.

Different releases of the same film often have slightly different runtimes — longer studio logos, alternate intros, frame-rate speed differences, or minor editorial changes. Naively dropping an audio track into the wrong edition can start in sync but drift out over time. This tool compares reference audio from both files, measures the offset, applies timestamp drift correction when the mismatch is linear, and muxes the selected source track(s) into the target. No audio or video is re-encoded.

<p align="center">
  <img src="assets/screenshots/gui-overview.png" alt="The main window with a source and a target file loaded. Numbered callouts: 1 source file, 2 target file, 3 reference tracks for sync detection, 4 tracks to mux, 5 output file, 6 output track layout, 7 reorder and reset buttons, 8 Advanced settings, 9 Analyze &amp; Mux button.">
</p>

---

## Download

**[→ Download the latest release](../../releases/latest)** — grab the file for your platform from the Assets section. No Python installation required.

| Platform | File |
|---|---|
| Windows | `mkvsyncdub-windows.exe` |
| macOS (Apple Silicon) | `mkvsyncdub-macos.zip` |
| Linux (x86-64, Ubuntu 20.04 / Debian 11 or newer) | `mkvsyncdub-linux.tar.gz` |

> **macOS:** Unzip the download to get **MKV Commentary Sync.app**, and drag it to Applications if you like. The first time you open it, macOS blocks it because it isn't notarized. On macOS 15 (Sequoia) and later, go to **System Settings → Privacy & Security** and click **Open Anyway**; on older versions, right-click the app → **Open** → **Open**. After that it opens normally. ffmpeg and MKVToolNix installed with Homebrew (or MacPorts, or the MKVToolNix app in Applications) are found automatically.
>
> **Linux:** Needs glibc 2.31 or newer (Ubuntu 20.04, Debian 11, Fedora 32 or later). Install the two tools, extract, and run it from a terminal (file managers usually won't start a program on double-click):
> ```
> sudo apt install ffmpeg mkvtoolnix
> tar -xzf mkvsyncdub-linux.tar.gz
> ./mkvsyncdub
> ```
> The first start takes a few seconds while it unpacks itself. To run it from anywhere, move it onto your PATH, for example `mv mkvsyncdub ~/.local/bin/`.

---

## External requirements

The tool requires two external binaries. **These are not bundled** — they must be installed separately.

| Tool | Purpose | Windows | macOS | Linux |
|---|---|---|---|---|
| **ffmpeg** (incl. `ffprobe`) | Audio extraction (`ffmpeg`), frame-rate and duration detection (`ffprobe`) | `winget install Gyan.FFmpeg` | `brew install ffmpeg` | `sudo apt install ffmpeg` |
| **MKVToolNix** (`mkvmerge`) | Track identification and muxing | `winget install MKVToolNix.MKVToolNix` | `brew install mkvtoolnix` | `sudo apt install mkvtoolnix` |

Both must be on PATH, or their paths set manually in the Advanced panel. The path fields accept either the executable itself (for example `C:\Program Files\MKVToolNix\mkvmerge.exe`) or the install folder that contains it (for example `C:\Program Files\MKVToolNix`). `ffprobe` is looked up next to the configured `ffmpeg`, so when you set the ffmpeg path manually, keep `ffprobe` in the same folder (standard ffmpeg builds already do).

The GUI checks for both tools on launch and shows a banner for any that are missing. On Windows it offers a **Download ffmpeg** button (downloads ffmpeg and ffprobe automatically); on macOS and Linux it offers **How to install →** instead. For MKVToolNix it offers **Get MKVToolNix →**, which opens the download page.

---

## Running from source

```
pip install -r requirements.txt
```

**GUI** (no arguments):
```
python main.py
```

In the GUI (see the annotated screenshot at the top):

1. Choose the **source** file that contains the audio track(s) you want to copy.
2. Choose the **target** file that should receive those track(s).
3. Pick one source and one target **Reference Track** for sync detection. Use matching-language tracks when possible.
4. Check one or more **Tracks to Mux** from the source file — audio and/or subtitle tracks. Commentary audio and commentary subtitle tracks are pre-selected.
5. Optionally adjust the **Output File** layout: it lists every track the output will contain (target tracks plus the added source tracks). Reorder tracks by dragging or with ▲/▼, untick **Keep** to drop a track, double-click **Lang** or **Name** to edit them, and set the **Default**, **Forced** and **Commentary** flags (one default per track type). **Reset** returns to the default layout. Chapters, attachments and tags of the target are kept. Hover over any part of the window for a short explanation.

   Source subtitles get exactly the same timing correction as source audio (offset and drift), since both share the source file's timeline. The **Offset** column shows **auto** for every source track: the detected offset is applied for you, so there is nothing to fill in. Optionally, double-click it to add an extra per-track adjustment in ms on top of the detected offset (shown as e.g. `auto +120 ms`), for a track that was already slightly off in the source. When the total shift is negative, mkvmerge drops any subtitle line that would start before 0:00; the log warns about such lines before muxing.
6. Click **Analyze & Mux**.

**CLI:**
```
python main.py --source <source.mkv> --target <target.mkv> [options]
```

---

## Building the standalone binaries

Releases are built automatically via GitHub Actions on every version tag — no local build needed to ship.

To build locally on Windows you need **Python 3.11, 3.12 or 3.13** (`build.bat` checks). It uses `.venv` when it exists:
```
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
build.bat
```
Output: `dist/mkvsyncdub.exe`. (The same spec builds `dist/MKV Commentary Sync.app` on macOS and `dist/mkvsyncdub` on Linux; the release workflow zips the app and puts the Linux binary in a `.tar.gz`. The Linux release is built inside a Debian 11 container (glibc 2.31) so it runs on older distributions too.) `build.bat` does a clean build by default, installs PyInstaller if it's missing, and finishes by starting the packaged GUI off-screen to check that it launches. Use `build.bat fast` for a quicker incremental rebuild when dependencies haven't changed.

PySide6 is pinned to 6.9.3 in `requirements.txt` because Qt 6.10 and later break QtGui in frozen builds. `mkvsyncdub.spec` leaves out Qt parts the app doesn't use (software OpenGL, translations, networking, extra image formats) to keep the binaries small.

### App icon assets

The icons live in `assets/icons/`:

- `app_icon.png` — the window icon, both when running from source and in packaged builds (the only icon file bundled inside the app).
- `app_icon.ico` — embedded into the Windows `.exe`.
- `app_icon.icns` — the macOS `.app` icon (made from `app_icon.png`).

Because both `build.bat` and the GitHub release workflow build through `mkvsyncdub.spec`, the same icon assets are used in both places automatically.

The GitHub repository page icon itself is not controlled by the repo files. To brand that side too, set the repo or org avatar and the repository social preview image in GitHub settings.

---

## CLI options

If `--track-id` is omitted, the CLI lists available source audio tracks and prompts you to choose. The CLI muxes one selected source audio track per run, uses the first audio track in each file as the sync reference, and always uses automatic NCC validation. It keeps all target tracks unchanged and appends the source track at the end. Use the GUI when you need to choose different reference tracks, mux several tracks or subtitles in one pass, or edit the output layout.

The standalone Windows `.exe` also accepts these options: run it from a terminal with arguments and it opens its own console window for the output. On macOS, run the program inside the app from Terminal, for example `"/Applications/MKV Commentary Sync.app/Contents/MacOS/mkvsyncdub" --source …`; on Linux, run `./mkvsyncdub` with the options.

| Option | Default | Description |
|---|---|---|
| `--source PATH` | — | MKV with the commentary track |
| `--target PATH` | — | MKV to mux the track into |
| `--track-id INT` | (prompt) | Track ID to mux (from `mkvmerge --identify`) |
| `--output PATH` | `<target>_with_commentary.mkv` | Output file path |
| `--sample-start INT` | `120` | Seconds into the film to begin sampling (skips logos) |
| `--sample-duration INT` | `300` | Seconds of audio to use per sample point |
| `--sample-rate INT` | `8000` | Sample rate for correlation audio (Hz) |
| `--ffmpeg-path PATH` | `ffmpeg` | Path to ffmpeg binary |
| `--mkvmerge-path PATH` | `mkvmerge` | Path to mkvmerge binary |
| `--dry-run` | — | Print the detected offset and mkvmerge command without executing |
| `--verbose` | — | Accepted, but currently has no effect: full progress is always printed |

---

## How it works

**Step 1 — Frame rate check.** ffprobe reads the video frame rate from both files. Matching frame rates usually mean a fixed delay is enough. A mismatch (> 0.01 fps), such as 24.000 vs. 23.976, is treated as a drift hint instead of an automatic failure.

**Step 2 — Reference-track correlation.** The tool extracts short mono audio segments from the selected reference tracks. In the GUI, these can be any source/target audio tracks; in the CLI, they default to the first audio track in each file. Each sample uses normalized cross-correlation to find the lag where both waveforms best align.

**Step 3 — Validation of the readings.** The tool samples up to five points across the shorter file: the **Sample Start** position, then 25%, 40%, 60% and 75% of the way through (points that would run past the end are skipped). Each point gives a provisional offset. By default (**Automatic** NCC validation) the tool:

- drops points where either file is near-silent, or where the NCC is below a hard floor of `0.01`;
- looks for the largest group of at least **3** readings that agree on one timing model (a constant delay, or a straight line for drift), preferring readings with higher NCC and a more distinct correlation peak;
- discards readings that don't fit that model, but **stops** if a strong, distinct reading contradicts it, because that usually means the editions differ partway through. A single strong outlier is tolerated (and reported in the log) when it is off by at most 200 ms and the points just before and after it both agree with the model.

With automatic validation turned off, a fixed **Manual Min. NCC** threshold decides which points are kept instead (see below). Either way, fewer than 3 usable points stops the run.

**Step 4 — Constant delay or drift.** The tool fits `offset(t) = slope * t + base` to the kept readings. The fit must be within 50 ms of every reading (200 ms when a frame-rate mismatch predicts drift of roughly that size); otherwise the editions likely differ mid-film (extended scene, alternate cut, missing logo, etc.) and a single delay or stretch cannot fix the whole file. If the slope is under 0.5 ms per second, the median offset becomes a constant delay. Otherwise the slope is converted into an `mkvmerge --sync` timestamp ratio, which handles simple uniform speed differences without re-encoding.

**Step 5 — Mux.** mkvmerge stream-copies the target and adds the selected source track(s) with `--sync <id>:<offset_ms>`, or `--sync <id>:<offset_ms>,<ratio>` when drift correction is needed. In the GUI, the **Output File** layout decides which tracks are kept, their order, names, languages and flags, and adds any per-track **Offset** adjustment to the detected offset. The CLI keeps the target as it is and appends the source track at the end. No audio or video is decoded or re-encoded.

### Sign convention

| Offset | Meaning | mkvmerge effect |
|---|---|---|
| Positive | The same film audio comes **earlier** in the source than in the target (e.g. the target has a longer intro) | Source tracks delayed to match |
| Negative | The same film audio comes **later** in the source than in the target (e.g. the source has a longer studio logo) | Source tracks moved earlier to match |

### Notes on correlation confidence

The normalized cross-correlation (NCC) value reflects how similar the two audio waveforms are at each sample point. Different Blu-ray, WEB, stereo, and surround masters can have different loudness, EQ, channel layout, or dynamic range processing, which can push NCC well below 0.5 while still producing the correct lag. That's why the default **Automatic** validation doesn't rely on one NCC cut-off. It checks audio energy, how distinct the correlation peak is, and whether the points agree with each other (see Step 3 above). The CLI always uses automatic validation.

In the GUI you can untick **Automatic (recommended)** under **NCC validation** in Advanced to use a fixed **Manual Min. NCC** instead (default `0.02`). Points below it are excluded, and the remaining points are used as they are, without the agreement check.

If too few sample points are usable, the audio segments may be silent, the chosen reference tracks may not contain matching content, or the editions may differ. In the GUI, try choosing a better-matching source/target reference track pair or adjusting **Sample Start** / **Sample Duration**. Switching to a lower manual Min. NCC is a last resort, because it also turns off the automatic safety checks.

---

## Adding multiple tracks

The GUI can mux several source audio and subtitle tracks in one run. All selected tracks receive the same detected delay and drift correction, so this works best when those source tracks are already synchronized with each other. If one track was already slightly off in the source, double-click its **Offset** cell in the Output File layout to add an extra delay to that track only.

The CLI muxes one source audio track per run. To add more than one track from the CLI, run it repeatedly and use the previous output as the next target:

```bash
python main.py --source src.mkv --target target.mkv --track-id 2 --output pass1.mkv
python main.py --source src.mkv --target pass1.mkv --track-id 3 --output final.mkv
```

---

## Project structure

```
mkv-commentary-sync/
├── main.py                 # Entry point — GUI if no args, CLI otherwise
├── core/
│   ├── detect_offset.py    # Audio extraction, cross-correlation, automatic validation
│   ├── downloader.py       # ffmpeg auto-download (Windows), MKVToolNix browser link
│   ├── track_utils.py      # mkvmerge --identify parsing, ffprobe helpers
│   ├── output_plan.py      # Output file layout: track order, flags, per-track mkvmerge options
│   ├── subtitle_check.py   # Warns about subtitle lines a negative shift would drop
│   ├── mux.py              # mkvmerge command construction + execution
│   ├── tool_paths.py       # Resolves configured ffmpeg/mkvmerge paths
│   └── app_assets.py       # Finds the icon files in source and packaged builds
├── gui/
│   ├── main_window.py      # PySide6 main window
│   ├── output_plan_widget.py  # Output File layout editor
│   └── worker.py           # QThread pipeline worker
├── assets/icons/           # App icons (app_icon.png, .ico, .icns)
├── tests/                  # Unit tests (drift math, validation, output plan, tool paths, …)
├── .github/workflows/
│   └── release.yml         # Builds the Windows .exe, macOS .app (zip) and Linux tar.gz on tag push
├── mkvsyncdub.spec         # PyInstaller build spec
├── build.bat               # Local Windows build script
└── requirements.txt
```
