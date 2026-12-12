MEDIADESK STUDIO 1.7 — REFERENCE UI EDITION

Name retained: MediaDesk Studio. This update adapts the supplied video and
transcription screenshots into the working desktop application, not a mockup.

Install: extract the complete folder, then double-click Launch_MediaDesk.bat.
Requires Python 3.10+ with Tkinter, FFmpeg and ffprobe. No new pip packages.
Do not replace files of a currently running job.

Changes:
- Dark teal rail, mint logo, rounded surfaces, green action buttons, pale gray
  background and persistent breadcrumb header.
- Video file queue, summary cards, right-hand settings and bottom progress
  strip retained. Compact speed, current-stage ETA and elapsed time preserved.
- Transcription now opens within the same main window and retains its queue
  and key while switching workspaces. Navigation is disabled during paid calls.
- Video settings scroll if the available height is insufficient.
- Kept explicit redo, processing mode, target size and Deepgram cost review.
  These additional controls intentionally differ from the older screenshots.
- All media processing remains local; transcription sends audio to Deepgram
  only after approval. API keys are session-only, never stored in settings.

Testing: existing engine and v1.5 offline regression suites passed, plus the
new embedded-navigation smoke test. Real media sample conversion and compression
passed. No live Deepgram requests. Linux/Tk tests only; Windows appearance and
performance may differ. Preview screenshots use a demonstration queue row, not
an actual completed job. No GPU encoding, new cloud hosting or repository push.

--- Earlier versions / usage reference ---

MEDIADESK STUDIO 1.4 — LIVE SPEED MONITOR

New in this release
-------------------
The dark monitor shows actual FFmpeg progress, processing speed (media seconds
per wall-clock second), approximate remaining time for the current encode or
verification stage, elapsed batch time, and processed media duration. Speed
and ETA are unavailable until FFmpeg supplies usable progress. Estimates can
change, and exclude later stages and queued files. The separate batch bar is
approximate (weighted by input size and a verification-stage allowance).

Fast is the default for new settings and the teaching preset. Saved preferences
are respected. Veryfast is the quickest exposed H.264/H.265 software preset;
slower presets generally improve compression efficiency. VP9 uses its own
encoder settings. Full decode verification is an additional pass, not part of
encoding. No GPU encoding is added or claimed.

Installation: extract this ZIP to a new folder, then run Launch_MediaDesk.bat.
Do not replace files belonging to a running job. Requires Python 3.10+ with
Tkinter and existing FFmpeg/ffprobe. All processing is local.

MEDIADESK | LOCAL FILE TOOLS
Version 1.4 Studio — portable Python application

GET STARTED (WINDOWS)
1. Extract the entire ZIP to a permanent folder, e.g. Documents\MediaDesk.
2. Double-click Launch_MediaDesk.bat. Keep engine.py and MediaDesk.py together.
3. Click + Add files (multiple selection) or Add folder (top-level only).
4. On the right, pick Video, Audio, Image or ZIP, choose the format and where to save, then click Start.
5. Open output folder to find your results. Double-click any input row to inspect its metadata, or a failed row to see its error.

REQUIREMENTS
- Python 3.10 or newer with Tkinter (included in the standard Windows installer).
  If Python is missing, install it from https://www.python.org/downloads/windows/.
- FFmpeg and ffprobe installed for media operations. Your laptop may already have these.
  MediaDesk looks on PATH and in common install locations (winget, Chocolatey, Scoop, C:\ffmpeg\bin,
  or an ffmpeg\bin folder placed next to MediaDesk.py).
  If not found automatically, open Settings and select your existing ffmpeg.exe; ffprobe.exe must be next to it.
  ZIP creation does not need FFmpeg. Some FFmpeg builds omit optional encoders such as HEVC, VP9 or WebP.
- This is a portable source-based application, not a compiled Windows EXE. No pip packages, AI account, Docker, API keys or uploads are required.

TEACHING RECORDINGS
Click Teaching video preset for MP4 / H.265 / CRF 28 / maximum 480p / AAC 96 kbps.
The app never upscales videos. A 360p video stays at 360p (even dimensions are used).
"Max resolution" limits the shorter side, so a portrait 1080×1920 phone video at 480 becomes 480×852, not 270×480.
Select H.264 instead for broader playback compatibility. HEVC is often slower and not universally playable.
The actual reduction depends on the input. Some outputs may be larger, especially already-compressed files.
To preserve fine slide text, select Original resolution or 720p and a higher-quality preset.
Always sample the result on your intended device before deleting your originals.

WHAT IT DOES
Video: MP4 (H.264 or H.265), MKV (H.264), WebM (VP9). Embedded audio tracks are retained and re-encoded; subtitles and data tracks are omitted. No separate audio files are created in Video mode.
Audio: MP3, M4A/AAC, WAV, FLAC. Converts or extracts the first audio stream only when you explicitly select Audio.
Image: JPG, PNG, WebP. Produces a still image from the first frame; animation and image metadata are not guaranteed to survive. JPG cannot retain transparency, so transparent areas are filled with white.
ZIP: one lossless archive of selected files; already-compressed files may shrink little. Folder hierarchy is not preserved because files are selected individually or from one top-level folder.

SAFETY AND PERFORMANCE
- Originals are never overwritten. Output filenames gain _compressed or _converted, plus a number if needed.
- Blank destination creates MediaDesk_Output next to the first selected input.
- A temporary media file is created in the output directory and then renamed into place (no second copy on NTFS drives). MediaDesk warns before starting if free space looks too low. Crash-left temporary files are not automatically deleted, to avoid interfering with another MediaDesk instance. Remove abandoned .mediadesk-* files only after confirming no processing is running. Cancel removes unfinished temporary files and leaves completed outputs intact.
- Files are processed sequentially to reduce memory and CPU contention. FFmpeg runs at below-normal priority so the laptop stays usable, and Windows is kept from sleeping while a batch runs (the screen may still turn off). Keep the laptop plugged in for long batches.
- The progress bar shows the whole batch, with an estimated time remaining. Long HEVC encodes may take a long time; progress is based on encoded media timestamps, not file size.
- Full decode verification is enabled by default and takes additional time. Duration and expected streams are checked even if full decode is disabled. Decode verification does not prove slide readability or playback compatibility.
- ZIP integrity checking reads the finished archive and may briefly delay cancellation.
- Your last-used options, output folder and FFmpeg location are remembered in %LOCALAPPDATA%\MediaDesk\settings.json.
- No PDF/Office document conversion, PDF compression, archive extraction, DRM removal, or cloud features in this release.

TESTING
All eleven media format paths, downscaling, no-upscaling, portrait downscaling, JPG transparency, 5.1-to-MP3, duplicate-name protection, ZIP integrity, stale-temp cleanup, pre-start and mid-encode cancellation, original preservation, and GUI batch runs (progress, cancel, saved settings) were tested using synthetic samples in a Linux runtime with FFmpeg and Tkinter. The Windows launcher and actual laptop environment have not been tested here. Run a short test video before starting multi-hour recordings.

OPTIONAL SELF-TEST
Open a terminal in this folder and run: python test_engine.py
This creates temporary synthetic media, tests supported encoders and cleans up afterward. It does not process your personal files.

WHAT'S NEW IN 1.4
- Dedicated Video, Audio, Images and Archives workspaces.
- Live queue and last-run savings statistics.
- Improved output-location controls and minimum-window layout.
- Free-space warning uses the total input size, not only the largest input. This is still an estimate; output may be larger.
- Automatic stale-temp removal disabled to avoid cross-instance conflicts.
- Existing engine, formats and Windows launcher retained.

WHAT'S NEW IN 1.2 — redesigned window
- Sharp text on high-DPI laptop screens (the old window was scaled up by Windows and looked blurry).
- Two-panel layout: a large file list on the left, all options in one card on the right.
- Video / Audio / Image / ZIP is a one-click switch; only the options that apply are shown.
- Clear empty state, file count and total size, coloured results (green done, red failed, amber larger).
- Lighter, cleaner styling with white input fields and a single prominent Start button.

WHAT'S NEW IN 1.1
- Portrait videos: the resolution cap now applies to the shorter side (previously portrait recordings were shrunk far too much).
- Transparent PNG → JPG now gives a white background instead of black or stray colours.
- Faster finishing: outputs are renamed into place rather than copied, saving time and disk space on large recordings.
- WebM (VP9) encodes use all CPU cores and a widely compatible pixel format.
- Whole-batch progress bar with time remaining; total time shown at the end.
- Windows will not sleep during a batch; FFmpeg runs at lower priority so the laptop stays responsive.
- Low-disk-space warning before starting; stale-temp cleanup helper (automatic use disabled in 1.4 for multi-instance safety).
- Options (operation, format, quality, resolution, bitrate, speed) are remembered between sessions.
- FFmpeg auto-detection in common Windows install locations.
- Add folder skips hidden and system files (desktop.ini, Thumbs.db). Delete key removes selected rows.
- Larger outputs are allowed only when not using a smaller-file requirement. Compression rejects them; a verified smaller video that misses the target is retained with a warning.
- File details now show frame rate and audio channels. Sizes use the same units as Windows Explorer.
- A ZIP failure now marks every file in the archive, not just the first.
- Launcher checks for Python 3.10+ with Tkinter and explains how to fix it.
- Code reformatted for readability; self-test expanded.

Version 1.5: see START_HERE.txt for new behavior.
