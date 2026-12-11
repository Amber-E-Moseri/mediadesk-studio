"""Small, offline end-to-end smoke tests; does not touch personal media."""

import hashlib
import os
import subprocess
import tempfile
import threading
import time
import zipfile
from pathlib import Path

import engine


def make(ff, args, path):
    subprocess.run([ff, "-v", "error", "-y"] + args + [str(path)], check=True)


def pixel(ff, path):
    raw = subprocess.run(
        [ff, "-v", "error", "-i", str(path), "-vf", "format=rgb24,crop=1:1:5:5"]
        + ["-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True,
        check=True,
    ).stdout
    return tuple(raw[:3])


def main():
    tools = engine.resolve_tools()
    ff, fp = tools
    with tempfile.TemporaryDirectory() as t:
        root = Path(t)
        source = root / "sample.mp4"
        out = root / "out"
        cancel = threading.Event()
        make(
            ff,
            [
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=640x360:rate=15",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:sample_rate=44100",
                "-t",
                "2",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
            ],
            source,
        )
        original = hashlib.sha256(source.read_bytes()).hexdigest()
        defaults = dict(
            quality="Balanced", resolution="480", bitrate="96", speed="veryfast", decode=True
        )
        formats = [("Video", f) for f in engine.VIDEO] + [("Audio", f) for f in engine.AUDIO]
        formats += [("Image", f) for f in engine.IMAGE]
        for mode, fmt in formats:
            r = engine.process_media(
                source, out, dict(defaults, mode=mode, format=fmt), tools, cancel
            )
            p = engine.probe(r["path"], fp)
            assert r["path"].exists() and r["size"] > 0
            if mode == "Video":
                assert p["video"]["height"] == 360 and p["audio"] and abs(p["duration"] - 2) < 0.2
                assert p["video"].get("pix_fmt") == "yuv420p", p["video"].get("pix_fmt")
            print("PASS", fmt, r["size"], flush=True)

        r = engine.process_media(
            source,
            out,
            dict(defaults, mode="Video", format="MP4 (H.264)", resolution="240"),
            tools,
            cancel,
        )
        assert engine.probe(r["path"], fp)["video"]["height"] == 240
        assert (
            r["path"].name == "sample_compressed (3).mp4"
        )  # H.264 and H.265 runs came first, r["path"].name
        print("PASS downscale and duplicate filename protection", flush=True)

        portrait = root / "portrait.mp4"
        make(
            ff,
            [
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=720x1280:rate=15",
                "-t",
                "1",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
            ],
            portrait,
        )
        r = engine.process_media(
            portrait, out, dict(defaults, mode="Video", format="MP4 (H.264)"), tools, cancel
        )
        v = engine.probe(r["path"], fp)["video"]
        assert (v["width"], v["height"]) == (480, 852), (v["width"], v["height"])
        print("PASS portrait video capped on short side (720x1280 -> 480x852)", flush=True)

        logo = root / "logo.png"
        make(
            ff, ["-f", "lavfi", "-i", "color=c=red@0.0:s=64x64,format=rgba", "-frames:v", "1"], logo
        )
        r = engine.process_media(
            logo,
            out,
            dict(defaults, mode="Image", format="JPG", resolution="Original"),
            tools,
            cancel,
        )
        assert all(c > 245 for c in pixel(ff, r["path"])), pixel(ff, r["path"])
        r = engine.process_media(
            source,
            out,
            dict(defaults, mode="Image", format="JPG", resolution="Original"),
            tools,
            cancel,
        )
        assert engine.probe(r["path"], fp)["video"]["width"] == 640
        print("PASS transparent PNG -> JPG on white; opaque frames unchanged", flush=True)

        surround = root / "surround.flac"
        make(
            ff,
            [
                "-f",
                "lavfi",
                "-i",
                "sine=f=440:d=2",
                "-af",
                "pan=5.1|c0=c0|c1=c0|c2=c0|c3=c0|c4=c0|c5=c0",
            ],
            surround,
        )
        r = engine.process_media(
            surround, out, dict(defaults, mode="Audio", format="MP3"), tools, cancel
        )
        assert engine.probe(r["path"], fp)["audio"]
        print("PASS 5.1 audio -> MP3", flush=True)

        r = engine.archive_files([source], out, cancel)
        assert zipfile.ZipFile(r["path"]).read(source.name) == source.read_bytes()
        print("PASS ZIP integrity", flush=True)

        stale = out / (engine.TEMP_PREFIX + "old.mp4")
        fresh = out / (engine.TEMP_PREFIX + "new.mp4")
        stale.write_bytes(b"x")
        fresh.write_bytes(b"x")
        os.utime(stale, (time.time() - 86400, time.time() - 86400))
        assert engine.cleanup_stale_temps(out) == 1 and fresh.exists() and not stale.exists()
        fresh.unlink()
        assert engine.free_space(out / "not-yet-created") > 0
        print("PASS stale temp cleanup and free-space check", flush=True)

        cancel.set()
        try:
            engine.process_media(
                source, out, dict(defaults, mode="Video", format="MP4 (H.264)"), tools, cancel
            )
            raise AssertionError("Expected cancellation")
        except engine.Cancelled:
            print("PASS pre-start cancellation", flush=True)
        cancel.clear()

        # Cancel mid-encode: no partial output, no temp files.
        before = set(out.iterdir())
        long_src = root / "long.mp4"
        make(
            ff,
            [
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=1280x720:rate=30",
                "-t",
                "20",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
            ],
            long_src,
        )
        timer = threading.Timer(1.0, cancel.set)
        timer.start()
        try:
            engine.process_media(
                long_src,
                out,
                dict(
                    defaults,
                    mode="Video",
                    format="MP4 (H.265)",
                    resolution="Original",
                    speed="slow",
                ),
                tools,
                cancel,
            )
            raise AssertionError("Expected cancellation")
        except engine.Cancelled:
            pass
        assert set(out.iterdir()) == before, set(out.iterdir()) - before
        print("PASS mid-encode cancellation leaves nothing behind", flush=True)

        assert hashlib.sha256(source.read_bytes()).hexdigest() == original
        assert not list(out.glob(engine.TEMP_PREFIX + "*"))
        print("PASS original unchanged, no temp files", flush=True)
    print("\nAll tests passed.")


if __name__ == "__main__":
    main()
