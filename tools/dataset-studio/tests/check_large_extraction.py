"""Opt-in evaluation on generated media. No external decoder runs in Studio."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dataset_studio.adapters.frames import FrameCache
from dataset_studio.adapters.local import LocalMedia, LocalStore
from dataset_studio.adapters.raw_mov import RawMov
from dataset_studio.services.extraction import Extraction
from dataset_studio.services.videos import Videos
from dataset_studio.services.workspace import Workspace


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def evaluate(generator, root):
    project = root / "project"
    project.mkdir()
    clips = root / "clips"
    clips.mkdir()
    clip = clips / "clock.mov"
    source = [generator, "-nostdin", "-loglevel", "error", "-f", "lavfi",
              "-i", "testsrc2=size=1920x1080:rate=25"]
    encoding = ["-fps_mode", "passthrough", "-threads", "1", "-pix_fmt", "rgb24", "-c:v", "rawvideo"]
    subprocess.run([*source, "-vf", "setpts=N+floor(N/2)", *encoding,
                    "-frames:v", "180", "-use_editlist", "0", clip], check=True, timeout=180)
    check(clip.stat().st_size > 1024**3, "Recording too small")
    print("Recording bytes", clip.stat().st_size)

    workspace = Workspace(LocalStore(project))
    workspace.create("synthetic")
    media = LocalMedia(clips)
    decoder = RawMov()
    _, results = Videos(workspace, media, decoder).register(
        [clip.name], origin="synthetic", created="2026-12-30",
        retain_decision="synthetic-test", expires="never")
    key = results[0]["source_id"]
    cache = FrameCache(project)
    worker = Extraction(workspace, media, decoder, cache)
    for job, settings in [("seek", dict(timestamps_ms=[0, 40, 120, 6000, 10720])),
                          ("interval", dict(interval_ms=3000))]:
        _, result = worker.run(key, job, quota=45_000_000, **settings)
        check(result["status"] == "completed", result)
    frames = sorted(workspace.open()["snapshot"]["frames"], key=lambda frame: frame["index"])
    indices = [0, 1, 2, 50, 100, 150, 179]
    check([frame["index"] for frame in frames] == indices, "Missing or duplicate samples")
    check(len(list(cache.root.glob("*.ppm"))) == len(indices), "Extra cache entries")

    # Regenerate by ordinal directly from the pattern. Never demux the MOV for expected data.
    select = "select=" + "+".join(f"eq(n\\,{index})" for index in indices)
    reference = root / "expected.rgb"
    subprocess.run([*source, "-vf", select, *encoding, "-frames:v", str(len(indices)),
                    "-f", "rawvideo", reference], check=True, timeout=180)
    with reference.open("rb") as pixels:
        for frame in frames:
            index = frame["index"]
            check(frame["time_ms"] == (index + index // 2) * 40, "Wrong source time")
            check((frame["width"], frame["height"]) == (1920, 1080), "Wrong resolution")
            actual = (cache.root / ("image-" + frame["frame_id"] + ".ppm")).read_bytes()
            check(actual == b"P6\n1920 1080\n255\n" + pixels.read(1920 * 1080 * 3), "Wrong pixels")
            print(index, frame["time_ms"], hashlib.sha256(actual).hexdigest())


if __name__ == "__main__":
    generator = Path(sys.argv[1])
    builds = json.loads((ROOT / "docs/candidate-builds.json").read_bytes())
    expected = builds["binary_and_notice_sha256"]["ffmpeg-win-x86_64-v7.1.exe"]
    check(generator.is_absolute(), "Supply an absolute path to the evaluation generator")
    with generator.open("rb") as executable:
        check(hashlib.file_digest(executable, "sha256").hexdigest() == expected, "Wrong generator")
    with tempfile.TemporaryDirectory() as temporary:
        evaluate(generator, Path(temporary))
