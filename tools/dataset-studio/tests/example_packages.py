"""Materialize the two synthetic contract examples outside the checkout."""
import shutil
import struct
import sys
import zlib
from pathlib import Path

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
# One 4x2 grayscale source frame, row-major 8-bit pixels.
PIXELS = bytes(range(8))


def png(width, height, pixels):
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data)))

    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    rows = b"".join(b"\0" + pixels[i:i + width] for i in range(0, len(pixels), width))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(rows, level=0)) + chunk(b"IEND", b""))


def materialize(root):
    for name in ("local", "redistributable"):
        package = root / name
        package.mkdir(parents=True)
        shutil.copyfile(EXAMPLES / f"{name}.manifest.json", package / "manifest.json")
        for file in ("samples.jsonl", "samples.csv", "README.md"):
            shutil.copyfile(EXAMPLES / file, package / file)
        images = package / "images"
        images.mkdir()
        (images / "crop-label-a.png").write_bytes(png(4, 2, PIXELS))
        (images / "crop-label-b.png").write_bytes(png(1, 1, PIXELS[-1:]))


if __name__ == "__main__":
    destination = Path(sys.argv[1]).resolve()
    if destination.is_relative_to(EXAMPLES.parents[2]):
        raise SystemExit("Choose a destination outside the checkout")
    materialize(destination)
    print(destination)
