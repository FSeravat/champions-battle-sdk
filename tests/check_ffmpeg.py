"""Optional FCT-42 reference experiment. No SDK dependency or user media."""
import argparse
import subprocess
import tempfile
from fractions import Fraction
from pathlib import Path


def run(executable, *args, failure=None):
    result = subprocess.run(
        [executable, "-nostdin", "-hide_banner", "-loglevel", "error", "-xerror", *args],
        capture_output=True, text=True, timeout=30,
    )
    if failure is None:
        if result.returncode:
            raise RuntimeError(f"{executable} failed ({result.returncode}): {result.stderr}")
    elif not result.returncode or failure not in result.stderr or result.stdout:
        raise ValueError(f"Expected rejection with {failure!r}, got {result!r}")
    return result.stdout


def probe(generator, decoder, directory):
    for codec, encoder, containers in (
        ("h264", "libx264", ("mp4", "mkv")),
        ("hevc", "libx265", ("mp4", "mkv")),
        ("vp8", "libvpx", ("mkv", "webm")),
        ("vp9", "libvpx-vp9", ("mkv", "webm")),
        ("libaom-av1", "libaom-av1", ("webm",)),
    ):
        for container in containers:
            clip = directory / f"{codec}.{container}"
            run(generator, "-f", "lavfi", "-i", "testsrc2=size=64x64:rate=25",
                "-vf", "setpts=N*(N+1)/2", "-frames:v", "3", "-fps_mode", "passthrough",
                "-c:v", encoder, "-threads", "1",
                *(("-use_editlist", "0") if container == "mp4" else ()), clip)
            output = run(decoder, "-protocol_whitelist", "file", "-threads", "1",
                         "-c:v", codec, "-copyts", "-i", clip, "-map", "0:v:0",
                         "-fps_mode", "passthrough", "-enc_time_base", "demux",
                         "-f", "framecrc", "-")
            lines = output.splitlines()
            time_base = next(Fraction(line.split()[-1]) for line in lines if line.startswith("#tb 0:"))
            frames = [line.split(",") for line in lines if not line.startswith("#")]
            pts = [int(row[2]) for row in frames]
            times = [(stamp - pts[0]) * time_base * 1000 for stamp in pts]
            if times != [0, 40, 120] or any(int(row[4]) != 6144 for row in frames):
                raise ValueError(f"Unexpected frame timing or size for {clip.name}: {output}")
            print(clip.name, "OK (0, 40, 120 ms)")

    for name, contents, error in (
        ("empty.mp4", b"", "Invalid data found"),
        ("invalid.webm", b"invalid", "Invalid data found"),
        ("missing.mkv", None, "No such file or directory"),
    ):
        clip = directory / name
        if contents is not None:
            clip.write_bytes(contents)
        run(decoder, "-protocol_whitelist", "file", "-i", clip, "-f", "framecrc", "-",
            failure=error)
        print(name, "rejected:", error)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("generator", type=Path)
    parser.add_argument("decoder", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        probe(args.generator.resolve(strict=True), args.decoder.resolve(strict=True), Path(tmp))
