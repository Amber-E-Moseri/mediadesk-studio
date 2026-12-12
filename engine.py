"""Local media processing engine. Standard library only; uses installed FFmpeg."""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
import zipfile
from pathlib import Path

VIDEO = {
    "MP4 (H.264)": ("mp4", "libx264"),
    "MP4 (H.265)": ("mp4", "libx265"),
    "MKV (H.264)": ("mkv", "libx264"),
    "WebM (VP9)": ("webm", "libvpx-vp9"),
}
AUDIO = {
    "MP3": ("mp3", "libmp3lame"),
    "M4A (AAC)": ("m4a", "aac"),
    "WAV": ("wav", "pcm_s16le"),
    "FLAC": ("flac", "flac"),
}
IMAGE = {"JPG": ("jpg", "mjpeg"), "PNG": ("png", "png"), "WebP": ("webp", "libwebp")}
# CRF values per quality preset: (H.264, H.265, VP9)
PRESETS = {
    "High quality": (20, 22, 24),
    "Balanced": (24, 28, 32),
    "Maximum compression": (28, 32, 38),
}
JPG_QUALITY = {"High quality": 2, "Balanced": 4, "Maximum compression": 7}
WEBP_QUALITY = {"High quality": 90, "Balanced": 78, "Maximum compression": 60}
TEMP_PREFIX = ".mediadesk-"
EXE = ".exe" if os.name == "nt" else ""


class Cancelled(Exception):
    pass


def popen_options(low_priority=False):
    """Hide console windows on Windows; optionally run encoders below normal priority
    so the laptop stays responsive during long encodes."""
    if os.name != "nt":
        return {}
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if low_priority:
        flags |= getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0x4000)
    return {"creationflags": flags}


def _common_ffmpeg_dirs():
    """Typical Windows install locations (winget, Chocolatey, Scoop, manual)."""
    if os.name != "nt":
        return []
    env = os.environ.get
    dirs = [
        Path(env("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links",
        Path(env("ProgramData", r"C:\ProgramData")) / "chocolatey" / "bin",
        Path.home() / "scoop" / "shims",
        Path(r"C:\ffmpeg\bin"),
        Path(env("ProgramFiles", r"C:\Program Files")) / "ffmpeg" / "bin",
        Path(__file__).resolve().parent / "ffmpeg" / "bin",
        Path(__file__).resolve().parent,
    ]
    winget = Path(env("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
    if winget.is_dir():
        dirs += sorted(winget.glob("*FFmpeg*/*/bin"), reverse=True)
    return dirs


def resolve_tools(custom=""):
    if custom:
        p = Path(custom).expanduser()
        if p.is_dir():
            p = p / ("ffmpeg" + EXE)
        q = p.with_name("ffprobe" + EXE)
        if p.is_file() and q.is_file():
            return str(p), str(q)
        raise RuntimeError(
            "Choose the FFmpeg executable or its bin folder containing both ffmpeg and ffprobe."
        )
    f, p = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if f and p:
        return f, p
    for d in _common_ffmpeg_dirs():
        f, p = d / ("ffmpeg" + EXE), d / ("ffprobe" + EXE)
        if f.is_file() and p.is_file():
            return str(f), str(p)
    raise RuntimeError(
        "FFmpeg and ffprobe not found. Use Settings to select the existing FFmpeg "
        "executable or bin folder."
    )


def probe(path, ffprobe):
    r = subprocess.run(
        [ffprobe, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        **popen_options(),
    )
    if r.returncode:
        raise RuntimeError(r.stderr.strip() or "Could not read media.")
    d = json.loads(r.stdout or "{}")
    streams = d.get("streams", [])
    fmt = d.get("format", {})
    v = next(
        (
            s
            for s in streams
            if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    try:
        duration = float(fmt.get("duration", 0))
    except (TypeError, ValueError):
        duration = 0
    return {"duration": duration, "video": v, "audio": a, "format": fmt.get("format_name", "")}


def unique_path(folder, stem, extension):
    folder = Path(folder)
    n = 1
    while True:
        p = folder / (stem + (f" ({n})" if n > 1 else "") + "." + extension)
        if not p.exists():
            return p
        n += 1


def output_extension(options):
    table = {"Video": VIDEO, "Audio": AUDIO, "Image": IMAGE}[options["mode"]]
    return table[options["format"]][0]


def _cap_scale(cap, even):
    """Scale so the SHORTER side is at most `cap` pixels (so 480 means 480p for both
    landscape and portrait recordings). Never enlarges. Optionally rounds to even sizes."""
    factor = f"min(1,{int(cap)}/min(iw,ih))"
    if even:
        return f"scale=w='trunc(iw*{factor}/2)*2':h='trunc(ih*{factor}/2)*2'"
    return f"scale=w='max(1,trunc(iw*{factor}))':h='max(1,trunc(ih*{factor}))'"


def command(ffmpeg, source, target, info, options):
    mode = options["mode"]
    fmt = options["format"]
    quality = options.get("quality", "Balanced")
    q = PRESETS[quality]
    cap = options.get("resolution", "Original")
    cmd = [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error"]
    cmd += ["-progress", "pipe:1", "-nostats", "-n", "-i", str(source)]

    if mode == "Video":
        if not info["video"]:
            raise RuntimeError("No video stream found.")
        ext, codec = VIDEO[fmt]
        cmd += ["-map", "0:V:0", "-map", "0:a:0?", "-sn", "-dn", "-c:v", codec] if options.get("target_bytes") else ["-map", "0:V:0", "-map", "0:a?", "-sn", "-dn", "-c:v", codec]
        if codec == "libvpx-vp9":
            cmd += ["-crf", str(q[2]), "-b:v", "0", "-deadline", "good", "-cpu-used", "2"]
            # row-mt lets VP9 use all CPU cores (several times faster on laptops).
            cmd += ["-row-mt", "1", "-pix_fmt", "yuv420p", "-c:a", "libopus"]
        else:
            crf = q[1] if codec == "libx265" else q[0]
            cmd += ["-crf", str(crf), "-preset", options.get("speed", "medium")]
            cmd += ["-pix_fmt", "yuv420p", "-c:a", "aac"]
        if codec == "libx265":
            cmd += ["-x265-params", "log-level=error"]
            if ext == "mp4":
                cmd += ["-tag:v", "hvc1"]
        if options.get("target_bytes"):
            # Average bitrate budget, with container headroom. Actual size is checked before publishing.
            video_kbps = target_video_bitrate(options["target_bytes"], info["duration"], int(options.get("bitrate", "96")) if info["audio"] else 0)
            for flag in ("-crf", "-b:v"):
                if flag in cmd:
                    i = cmd.index(flag)
                    del cmd[i:i+2]
            cmd += ["-b:v", f"{video_kbps}k"]
        if cap != "Original":
            cmd += ["-vf", _cap_scale(cap, even=True)]
        else:
            cmd += ["-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2"]
        cmd += ["-b:a", str(options.get("bitrate", "96")) + "k"]
        if ext == "mp4":
            cmd += ["-movflags", "+faststart"]

    elif mode == "Audio":
        if not info["audio"]:
            raise RuntimeError("No audio stream found.")
        ext, codec = AUDIO[fmt]
        cmd += ["-map", "0:a:0", "-vn", "-sn", "-dn", "-c:a", codec]
        if fmt in ("MP3", "M4A (AAC)"):
            cmd += ["-b:a", str(options.get("bitrate", "128")) + "k"]

    elif mode == "Image":
        if not info["video"]:
            raise RuntimeError("No image/video stream found.")
        ext, codec = IMAGE[fmt]
        scale = _cap_scale(cap, even=False) if cap != "Original" else None
        if fmt == "JPG":
            # JPG has no transparency: flatten onto white instead of exposing hidden colours.
            # Full-colour (4:4:4) keeps slide text crisp at High quality; 4:2:0 is smaller.
            pre = (scale + ",") if scale else ""
            chroma = "yuvj444p" if quality == "High quality" else "yuvj420p"
            graph = (
                f"[0:V:0]{pre}format=rgba,split[a][b];"
                "[a]lutrgb=r=255:g=255:b=255:a=255[bg];"
                f"[bg][b]overlay=format=rgb,format={chroma}[out]"
            )
            cmd += ["-filter_complex", graph, "-map", "[out]"]
        else:
            cmd += ["-map", "0:V:0"]
            if scale:
                cmd += ["-vf", scale]
        cmd += ["-frames:v", "1", "-an", "-c:v", codec, "-update", "1"]
        if fmt == "JPG":
            cmd += ["-q:v", str(JPG_QUALITY[quality])]
        if fmt == "WebP":
            cmd += ["-quality", str(WEBP_QUALITY[quality])]
    else:
        raise ValueError("Unknown media mode")
    return cmd + [str(target)]


def run_process(args, cancel, progress=None, duration=0, low_priority=False, telemetry=None):
    # File-backed stderr prevents pipe deadlocks, even with noisy encoders.
    with tempfile.TemporaryFile() as err:
        p = subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=err,
            text=True,
            encoding="utf-8",
            errors="replace",
            **popen_options(low_priority),
        )
        finished = threading.Event()

        def watch():
            while not finished.wait(0.2):
                if cancel.is_set() and p.poll() is None:
                    p.terminate()
                    try:
                        p.wait(3)
                    except subprocess.TimeoutExpired:
                        p.kill()
                    return

        w = threading.Thread(target=watch, daemon=True)
        w.start()
        try:
            snapshot = {}
            for line in p.stdout:
                key, sep, value = line.strip().partition("=")
                if not sep:
                    continue
                snapshot[key] = value
                if key != "progress":
                    continue
                try:
                    seconds = max(0.0, float(snapshot.get("out_time_us", "0")) / 1e6)
                except (ValueError, TypeError):
                    seconds = None
                if progress and duration and seconds is not None:
                    progress(min(99.5, max(0, seconds / duration * 100)))
                if telemetry:
                    def number(key):
                        try:
                            v = float(snapshot.get(key, "").rstrip("x"))
                            return v if v >= 0 and v < float("inf") else None
                        except (ValueError, TypeError):
                            return None
                    telemetry({"seconds": seconds, "duration": duration,
                               "speed": number("speed"), "fps": number("fps"),
                               "bytes": number("total_size")})
                snapshot = {}
            code = p.wait()
        finally:
            finished.set()
            p.stdout.close()
            w.join(timeout=4)
        if cancel.is_set():
            raise Cancelled("Cancelled")
        if code:
            err.seek(0)
            raise RuntimeError(
                err.read().decode("utf-8", "replace")[-2500:].strip() or f"FFmpeg failed ({code})."
            )


def _claim(tmp, final, folder, stem, ext):
    """Move the finished temp file to a fresh name without ever overwriting anything.
    Uses a hard link or a Windows rename (both instant and refuse existing targets);
    falls back to an exclusive copy on drives that support neither (e.g. exFAT USB)."""
    while True:
        try:
            os.link(tmp, final)
            return final
        except FileExistsError:
            final = unique_path(folder, stem, ext)
            continue
        except OSError:
            pass
        if os.name == "nt":
            try:
                os.rename(tmp, final)  # On Windows this fails if final exists.
                return final
            except FileExistsError:
                final = unique_path(folder, stem, ext)
                continue
            except OSError:
                pass
        try:
            with final.open("xb") as dest, tmp.open("rb") as src:
                shutil.copyfileobj(src, dest, 4 * 1024 * 1024)
            return final
        except FileExistsError:
            final = unique_path(folder, stem, ext)
        except BaseException:
            final.unlink(missing_ok=True)
            raise


def cleanup_stale_temps(folder, older_than_hours=12):
    """Remove temp files left behind by a crash or power loss. Active temp files are
    written continuously, so anything untouched for hours is abandoned."""
    removed = 0
    try:
        cutoff = time.time() - older_than_hours * 3600
        for p in Path(folder).glob(TEMP_PREFIX + "*"):
            if p.is_file() and p.stat().st_mtime < cutoff:
                p.unlink(missing_ok=True)
                removed += 1
    except OSError:
        pass
    return removed


def free_space(folder):
    folder = Path(folder)
    while not folder.exists() and folder != folder.parent:
        folder = folder.parent
    try:
        return shutil.disk_usage(folder).free
    except OSError:
        return None


class NotSmaller(RuntimeError):
    pass


def stream_duration(info, mode):
    """Use selected audio duration, not the video/container duration, for extraction."""
    if mode == "Audio":
        try:
            seconds = float((info.get("audio") or {}).get("duration"))
            if math.isfinite(seconds) and seconds > 0:
                return seconds
        except (TypeError, ValueError):
            pass
        if info.get("video"):
            return 0  # audio duration unknown; don't compare against unrelated video duration
    seconds = info.get("duration", 0)
    return seconds if math.isfinite(seconds) and seconds > 0 else 0


def preflight(info, options, original_size):
    mode = options["mode"]
    if mode == "Audio" and not info.get("audio"):
        raise ValueError("No audio stream found. Select a recording with audio.")
    if mode == "Video" and not info.get("video"):
        raise ValueError("No video stream found. Use the Audio workspace for audio files.")
    if mode == "Audio" and options.get("require_smaller") and options["format"] == "MP3":
        seconds = stream_duration(info, mode)
        predicted = seconds * int(options.get("bitrate", "128")) * 1000 / 8
        # CBR estimates are not exact. Reject only clearly oversized choices.
        if seconds and predicted > original_size * 1.05:
            raise NotSmaller(f"Not smaller (preflight): estimated MP3 {predicted/1048576:.1f} MB exceeds source {original_size/1048576:.1f} MB. Choose Convert · allow larger or a lower bitrate. No encoding performed.")



def target_video_bitrate(target_bytes, seconds, audio_kbps):
    if seconds <= 0 or target_bytes <= 0:
        raise ValueError("A known duration and positive target size are required.")
    rate = int(target_bytes * 8 * 0.94 / seconds / 1000 - audio_kbps)
    if rate < 64:
        raise ValueError("Target too small for video plus audio. Increase target size or lower audio bitrate.")
    return rate


def process_media(source, folder, options, tools, cancel, notify=lambda phase, pct: None, telemetry=None):
    source = Path(source)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    ffmpeg, ffprobe = tools
    if cancel.is_set():
        raise Cancelled("Cancelled")
    info = probe(source, ffprobe)
    mode = options["mode"]
    options = dict(options)
    original_size = source.stat().st_size
    if options.get("target_reduction"):
        options["target_bytes"] = int(original_size * (1 - float(options["target_reduction"])/100))
    if options.get("target_bytes"):
        if mode != "Video" or options["target_bytes"] >= original_size:
            raise ValueError("Target must be below the original file size, in Video mode.")
        options["require_smaller"] = True
    preflight(info, options, original_size)
    expected_duration = stream_duration(info, mode)
    ext = output_extension(options)
    stem = source.stem + ("_compressed" if mode == "Video" else "_converted")
    final = unique_path(folder, stem, ext)
    tmp = folder / f"{TEMP_PREFIX}{uuid.uuid4().hex}.{ext}"
    stage = "Encoding"
    try:
        notify("Encoding", 0)
        run_process(
            command(ffmpeg, source, tmp, info, options),
            cancel,
            lambda p: notify("Encoding", p),
            expected_duration,
            low_priority=True,
            telemetry=(lambda data: telemetry("Encoding", data)) if telemetry else None,
        )
        if options.get("require_smaller") and tmp.stat().st_size >= original_size:
            raise NotSmaller(f"Not smaller: encoded {tmp.stat().st_size/1048576:.1f} MB vs source {original_size/1048576:.1f} MB. Output discarded; original retained. Try a size target or lower bitrate, or Convert · allow larger.")
        target_missed = bool(options.get("target_bytes") and tmp.stat().st_size > options["target_bytes"])
        stage = "Verifying"
        notify("Verifying", 0)
        new = probe(tmp, ffprobe)
        if mode == "Video" and (not new["video"] or (info["audio"] and not new["audio"])):
            raise RuntimeError("Output is missing video or audio.")
        if mode == "Audio" and not new["audio"]:
            raise RuntimeError("Output has no audio.")
        if mode == "Image" and not new["video"]:
            raise RuntimeError("Output has no image.")
        if (
            mode != "Image"
            and expected_duration
            and abs(stream_duration(new, mode) - expected_duration) > max(1.0, expected_duration * 0.001)
        ):
            raise RuntimeError(
                f"Duration differs: expected {expected_duration:.2f}s vs {stream_duration(new, mode):.2f}s"
            )
        if options.get("decode", True):
            run_process(
                [ffmpeg, "-hide_banner", "-nostdin", "-v", "error", "-xerror"]
                + ["-progress", "pipe:1", "-nostats", "-i", str(tmp)]
                + ["-map", "0:V?", "-map", "0:a?", "-f", "null", "-"],
                cancel,
                lambda p: notify("Verifying", p),
                new["duration"],
                low_priority=True,
                telemetry=(lambda data: telemetry("Verifying", data)) if telemetry else None,
            )
        if cancel.is_set():
            raise Cancelled("Cancelled")
        stage = "Saving"
        if target_missed:
            stem += "_target_missed"
            final = unique_path(folder, stem, ext)
        final = _claim(tmp, final, folder, stem, ext)
        notify("Done", 100)
        return {
            "path": final,
            "original": source.stat().st_size,
            "size": final.stat().st_size,
            "duration": new["duration"],
            "target_missed": target_missed,
            "target_bytes": options.get("target_bytes"),
        }
    except (Cancelled, NotSmaller):
        raise
    except Exception as e:
        raise RuntimeError(f"{stage}: {e}") from e
    finally:
        tmp.unlink(missing_ok=True)


def archive_files(sources, folder, cancel, notify=lambda phase, pct: None):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    sources = [Path(s) for s in sources]
    total = sum(s.stat().st_size for s in sources)
    done = 0
    dest = unique_path(folder, "MediaDesk_archive", "zip")
    used = set()
    with dest.open("xb") as output:
        try:
            with zipfile.ZipFile(
                output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True
            ) as z:
                for s in sources:
                    name = s.name
                    i = 2
                    while name.casefold() in used:
                        name = f"{s.stem} ({i}){s.suffix}"
                        i += 1
                    used.add(name.casefold())
                    with s.open("rb") as src, z.open(name, "w", force_zip64=True) as dst:
                        while True:
                            if cancel.is_set():
                                raise Cancelled("Cancelled")
                            b = src.read(1024 * 1024)
                            if not b:
                                break
                            dst.write(b)
                            done += len(b)
                            notify("Archiving", 100 * done / max(1, total))
            output.flush()
        except BaseException:
            output.close()
            dest.unlink(missing_ok=True)
            raise
    try:
        notify("Checking", 100)
        with zipfile.ZipFile(dest) as z:
            if z.testzip():
                raise RuntimeError("ZIP integrity check failed.")
        if cancel.is_set():
            raise Cancelled("Cancelled")
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    return {"path": dest, "original": total, "size": dest.stat().st_size, "duration": 0}


class KeepAwake:
    """Stop Windows from sleeping during long batches (screen may still turn off).
    Call from the GUI thread; no effect on other platforms."""

    ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001

    def __init__(self):
        self.active = False

    def set(self, on):
        if os.name != "nt" or on == self.active:
            return
        try:
            import ctypes

            flags = self.ES_CONTINUOUS | (self.ES_SYSTEM_REQUIRED if on else 0)
            ctypes.windll.kernel32.SetThreadExecutionState(flags)
            self.active = on
        except Exception:
            pass
