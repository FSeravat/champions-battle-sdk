"""Publish one approved OCR snapshot through a local package writer."""

from collections import defaultdict
from contextlib import AbstractContextManager
import csv
from hashlib import sha256
import io
import json
import struct
from typing import Iterable, Protocol
import zlib

from dataset_studio.domain.project import SCHEMA, identifier, integer, require
from dataset_studio.domain.provenance import utc_day
from dataset_studio.services.provenance import snapshot_lineage
from dataset_studio.services.selection import Images
from dataset_studio.services.validation import STALE, crop, revalidate
from dataset_studio.services.workspace import Workspace, encode

COLUMNS = ("schema_version sample_id revision frame_id left top right bottom category_id "
           "language layout_id review type type_version text image sha256 split").split()


class Package(Protocol):
    def write(self, name: str, blocks: Iterable[bytes]) -> str: ...
    def verify(self) -> None: ...
    def publish(self) -> None: ...


class Destination(Protocol):
    def stage(self, check) -> AbstractContextManager[Package]: ...


def png_chunk(tag, data):
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))


def png(rgb, stride, box):
    """Filter 0, RGB8. Compress original scanlines in bounded batches."""
    left, top, right, bottom = box
    header = struct.pack(">IIBBBBB", right - left, bottom - top, 8, 2, 0, 0, 0)
    yield b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", header)
    encoder = zlib.compressobj()
    width = (right - left) * 3
    for start in range(top, bottom, 32):
        pixels = crop(rgb, stride, (left, start, right, min(start + 32, bottom)))
        lines = (b"\0" + pixels[i:i + width] for i in range(0, len(pixels), width))
        data = encoder.compress(b"".join(lines))
        if data:
            yield png_chunk(b"IDAT", data)
    yield png_chunk(b"IDAT", encoder.flush())
    yield png_chunk(b"IEND", b"")


def json_line(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                       separators=(",", ":")) + "\n").encode("utf-8")


def csv_table(rows):
    line = io.StringIO(newline="")
    writer = csv.writer(line, quoting=csv.QUOTE_ALL, lineterminator="\n")
    writer.writerow(COLUMNS)
    yield line.getvalue().encode("utf-8")
    for row in rows:
        a = row["annotation"]
        line.seek(0)
        line.truncate()
        writer.writerow([a["schema_version"], a["sample_id"], a["revision"], a["frame_id"],
                         *a["box"], a["category_id"], a["language"], a["layout_id"],
                         a["review"], a["type"], a["type_version"], a["payload"]["text"],
                         row["image"], row["sha256"], row["split"]])
        yield line.getvalue().encode("utf-8")


def usage(distribution):
    restriction = ("Local evaluation only. Do not redistribute." if distribution == "local" else
                   "Redistribute only within the current media and label grants.")
    return f"""# Reviewed OCR dataset 0.1.0

{restriction}
Confirm current authorization and expiry before every use. Stop on withdrawal.
Keep holdout samples separate from training, development and tuning.
Synthetic samples demonstrate interchange only.

Verify manifest.json against the external SHA-256 and expected dataset ID and revision.
Check its SHA-256 checksums for this file and both UTF-8 tables. Read samples.jsonl
one line at a time. Resolve each image relative to this directory without following
links and verify its SHA-256 before decoding. Use only the requested split.
Preserve annotation.payload.text exactly. Read samples.csv as quoted text with
newline translation and formula evaluation disabled.
""".encode("utf-8")


def write_samples(package, images, project, frames, fingerprints, check):
    memberships = project["split_plan"]["memberships"]
    grouped = defaultdict(list)
    for item in project["snapshot"]["annotations"]:
        if item["sample_id"] in memberships:
            grouped[item["frame_id"]].append(item)
    rows = {}
    for frame in frames:
        check()
        key = frame["frame_id"]
        rgb = images.pixels(frame)
        require(sha256(rgb).hexdigest() == fingerprints[key], STALE)
        for item in grouped[key]:
            sample = item["sample_id"]
            path = f"images/crop-{sample}.png"
            digest = package.write(path, png(rgb, frame["width"] * 3, item["box"]))
            rows[sample] = dict(annotation=item, image=path, sha256=digest, split=memberships[sample])
        del rgb
    require(rows.keys() == memberships.keys(), STALE)
    return [rows[key] for key in sorted(rows)]


def export_dataset(workspace: Workspace, images: Images, destination: Destination, report,
                   *, dataset_id, revision, cancelled=lambda: False):
    """Return the immutable retrieval key only after publication."""
    identifier(dataset_id)
    integer(revision, 1)

    def check():
        require(not cancelled(), "Export cancelled.")

    check()
    project = workspace.open()
    fresh, fingerprints = revalidate(project, images, report, check)
    plan = project["split_plan"]
    keys = sorted(plan["memberships"])
    distribution = fresh["distribution"]
    lineage = snapshot_lineage(project, keys, distribution, fresh["checked_on"])
    check()
    with destination.stage(check) as package:
        rows = write_samples(package, images, project, lineage["frames"], fingerprints, check)
        checksums = {
            "samples.jsonl": package.write("samples.jsonl", map(json_line, rows)),
            "samples.csv": package.write("samples.csv", csv_table(rows)),
            "README.md": package.write("README.md", [usage(distribution)]),
        }
        manifest = dict(manifest_version=SCHEMA, sample_version=SCHEMA, dataset_id=dataset_id,
                        revision=revision, **lineage, splitting=plan["splitting"],
                        statistics=plan["statistics"], validation=fresh["validation"],
                        checksums=checksums)
        digest = package.write("manifest.json", [json_line(manifest)])
        package.verify()
        check()
        with workspace.locked_snapshot() as current:
            require(encode(current) == encode(project), STALE)
            day = utc_day()
            require(day == fresh["checked_on"] and
                    snapshot_lineage(current, keys, distribution, day) == lineage, STALE)
            package.publish()
    return dict(dataset_id=dataset_id, revision=revision, manifest_sha256=digest)
