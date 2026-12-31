"""Opt-in Windows CLI comparison against sequential decoding of generated MP4s."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CompressedTests(unittest.TestCase):
    def command(self, *args, expected=0):
        result = subprocess.run([sys.executable, "-I", "-B", ROOT / "studio.py", "project", *args],
                                capture_output=True, timeout=90)
        self.assertEqual(result.returncode, expected, result.stderr)
        self.assertNotIn(b"private", result.stdout + result.stderr)
        if args[0] == "extract":
            self.assertIn(b'"phase": "verify"', result.stderr)
        return json.loads(result.stdout)

    def test_mp4(self):
        lock = json.loads((ROOT / "dependencies.lock.json").read_bytes())
        self.assertTrue(FF.is_absolute())
        with FF.open("rb") as stream:
            self.assertEqual(hashlib.file_digest(stream, "sha256").hexdigest(),
                             lock["external"]["ffmpeg-win-x86_64-v7.1.exe"])
        for codec, tag in [("libx264", "avc1"), ("libx265", "hvc1")]:
            with self.subTest(codec=codec), tempfile.TemporaryDirectory() as temporary:
                self.exercise(Path(temporary), codec, tag)

    def exercise(self, root, codec, tag):
        project = root / "project"
        project.mkdir()
        media = root / "media"
        media.mkdir()
        clip = media / "private.mp4"
        ffmpeg = [FF, "-nostdin", "-loglevel", "error"]
        subprocess.run([*ffmpeg, "-f", "lavfi", "-i", "anullsrc=d=3", "-f", "lavfi", "-i",
                        "testsrc2=size=128x64:rate=25", "-map", "0:a", "-map", "1:v",
                        "-vf", "setpts=N+floor(N/2)", "-fps_mode", "passthrough", "-frames:v", "50",
                        "-threads", "1", "-c:v", codec, "-tag:v", tag, "-g", "10", "-bf", "2",
                        "-use_editlist", "0", clip], check=True, timeout=60, stderr=subprocess.PIPE)
        # A short, bounded reference decoded from the beginning without a seek or PTS filter.
        reference = subprocess.check_output(
            [*ffmpeg, "-i", clip, "-map", "0:v", "-fps_mode", "passthrough", "-pix_fmt", "rgb24",
             "-threads", "1", "-f", "rawvideo", "pipe:1"], timeout=60)
        size = 128 * 64 * 3
        self.assertEqual(len(reference), size * 50)
        self.command("create", project, "review")
        imported = self.command("import", project, "--media-root", media, clip.name,
                                "--origin", "synthetic", "--created", "2026-12-30",
                                "--retain-decision", "test", "--expires", "never")["results"][0]
        self.assertEqual(imported["video"]["stream"], 1)
        args = ["extract", project, imported["source_id"], "seek", "--media-root", media,
                "--ffmpeg", FF, "--timestamps-ms", "0", "40", "80", "120", "1360", "2920"]
        failed = self.command(*args, "--quota-bytes", str(size + 100), expected=1)
        self.assertEqual(failed["frames"], 1)
        self.assertIn("quota", failed["results"][0]["message"])
        result = self.command(*args, "--quota-bytes", "200000")
        self.assertEqual(result["frames"], 5)
        self.assertEqual(result["jobs"]["seek"], "completed")
        self.command("extract", project, imported["source_id"], "periodic", "--media-root",
                     media, "--ffmpeg", FF, "--interval-ms", "1200", "--quota-bytes", "200000")
        frames = self.command("frames", project, "--state", "ready")["frames"]
        detail = self.command("inspect-frame", project, frames[0]["frame_id"])
        self.assertEqual([item["job_id"] for item in detail["extractions"]], ["periodic", "seek"])
        self.assertEqual(sorted(frame["index"] for frame in frames), [0, 1, 2, 20, 23, 40, 49])
        cache = project / "studio-frames"
        self.assertEqual(len(list(cache.glob("*.ppm"))), 7)
        for frame in frames:
            index = frame["index"]
            self.assertEqual(frame["time_ms"], (index + index // 2) * 40)
            pixels = (project / frame["image_path"]).read_bytes()
            self.assertEqual(pixels, b"P6\n128 64\n255\n" + reference[index * size:(index + 1) * size])


if __name__ == "__main__":
    FF = Path(sys.argv.pop(1))
    unittest.main()
