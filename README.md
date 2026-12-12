# MediaDesk Studio

**Compress. Convert. Transcribe.**

A local Windows media utility with FFmpeg-powered compression, conversion and optional Deepgram prerecorded transcription.

## Get started

Install Python 3 and FFmpeg (including ffprobe), extract the application, and double-click `Launch_MediaDesk.bat`. See [START_HERE.txt](START_HERE.txt) and [README.txt](README.txt) for setup and detailed options.

## Features

- MP4 compression (H.264/HEVC), quality or target-size modes and rejection of larger compression outputs.
- Audio conversion including M4A to MP3, image conversion and ZIP creation.
- Pending-only batch queue, deliberate redo, progress monitoring and output verification.
- Optional Deepgram transcription, cost approval, duplicate prevention and local exports.

Media operations run on the device. Approved transcription sends audio to Deepgram and may incur API charges. Enter your own key in the transcription workspace or set `DEEPGRAM_API_KEY` locally. Never commit credentials, personal media, or transcripts.

## Version 1.8

The processing report is accessible from the progress card. Audio extraction validates the selected audio track, clearly oversized MP3 compression requests are rejected before encoding, and verified smaller video outputs that miss a size target are saved with an explicit warning.

See [release notes](RELEASE_1.8.txt), [test results](TEST_RESULTS_1.8.txt) and the included test scripts. Existing tests were run in a Linux environment; Windows-specific and live Deepgram testing remain outstanding. This release is source-based, not a standalone compiled executable.

## Repository

No license has been selected; public visibility alone does not grant an open-source license.
