"""Offline SDK benchmark inputs from a pinned, immutable OCR export."""

import argparse
from collections import Counter
import csv
from dataclasses import asdict, dataclass
from datetime import date, datetime, UTC
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import stat
import struct
import unicodedata
import zlib


VERSION = "0.1.0"
SPLITS = ("development", "validation", "holdout", "training")
TABLES = {"samples.jsonl", "samples.csv", "README.md"}
COLUMNS = ("schema_version sample_id revision frame_id left top right bottom category_id "
           "language layout_id review type type_version text image sha256 split").split()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fields(value, names, where):
    require(isinstance(value, dict) and value.keys() == set(names.split()),
            f"{where}: missing or unexpected fields")


def identifier(value):
    return isinstance(value, str) and re.fullmatch("[a-z][a-z0-9_-]{0,63}", value)


def digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)


def number(value, minimum=0):
    return type(value) is int and value >= minimum


def day(value):
    try:
        parsed = date.fromisoformat(value)
        require(parsed.isoformat() == value, "invalid date")
        return parsed
    except (TypeError, ValueError):
        raise ValueError("manifest: expected YYYY-MM-DD") from None


def parse(data, where):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), "duplicate key")
        return obj

    def invalid(_):
        raise ValueError("unexpected number")

    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=unique,
                          parse_float=invalid, parse_constant=invalid)
    except (ValueError, RecursionError):
        raise ValueError(f"{where}: invalid UTF-8 JSON or duplicate key") from None


def check_path(path, directory, where):
    info = path.lstat()
    regular = stat.S_ISDIR(info.st_mode) if directory else (
        stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    require(regular and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
            f"{where}: expected ordinary local path without links")
    return info.st_size


def read(path, where, expected=None, limit=64 << 20):
    try:
        require(check_path(path, False, where) <= limit, f"{where}: file too large")
        data = path.read_bytes()
    except OSError:
        raise ValueError(f"{where}: missing or unreadable file") from None
    if expected is not None:
        require(sha256(data).hexdigest() == expected, f"{where}: SHA-256 mismatch")
    return data


@dataclass(frozen=True)
class Config:
    benchmark_version: int
    dataset_id: str
    revision: int
    manifest_sha256: str
    split: str
    normalization: str
    unicode_version: str

    def scoring_text(self, text):
        """Apply to both the reference and observation. Keep originals separately."""
        return text if self.normalization == "none" else unicodedata.normalize("NFC", text)


def load_config(path, split):
    obj = parse(read(path, "config", limit=4096), "config")
    fields(obj, "benchmark_version dataset_id revision manifest_sha256 split normalization "
           "unicode_version", "config")
    config = Config(**obj)
    require(number(config.benchmark_version) and config.benchmark_version == 1,
            "config: unsupported benchmark version")
    require(identifier(config.dataset_id) and number(config.revision, 1)
            and digest(config.manifest_sha256), "config: invalid export receipt")
    require(config.split in SPLITS and config.split == split, "config: wrong split")
    require(config.normalization in ("none", "NFC")
            and config.unicode_version == unicodedata.unidata_version,
            "config: unsupported normalization or Unicode version")
    return config


@dataclass(frozen=True)
class Sample:
    sample_id: str
    expected: str
    category_id: str
    language: str
    layout_id: str
    image: str
    sha256: str
    width: int
    height: int
    mode: str


@dataclass(frozen=True)
class Inputs:
    root: Path
    config: Config
    samples: tuple[Sample, ...]

    def images(self):
        """Yield only selected samples, rechecking the bytes passed to the decoder."""
        for sample in self.samples:
            yield sample, image_bytes(self.root, sample.sample_id, sample.sha256)


def image_bytes(root, key, checksum):
    try:
        check_path(root, True, "package")
        check_path(root / "images", True, "images")
    except OSError:
        raise ValueError("missing package or images directory") from None
    return read(root / "images" / f"crop-{key}.png", key, checksum, limit=256 << 20)


def png_mode(data, width, height, key):
    """Validate a metadata-free PNG and its filtered scanlines without resampling."""
    error = f"{key}: corrupt or unsupported PNG (check format and box)"
    require(data.startswith(b"\x89PNG\r\n\x1a\n"), error)
    offset = 8
    stream = zlib.decompressobj()
    remaining = None
    try:
        while offset < len(data):
            size, tag = struct.unpack_from(">I4s", data, offset)
            end = offset + 8 + size
            crc, = struct.unpack_from(">I", data, end)
            require(zlib.crc32(data[offset + 4:end]) == crc, error)
            block = data[offset + 8:end]
            offset = end + 4
            if remaining is None:
                require(tag == b"IHDR" and size == 13, error)
                w, h, depth, color, compression, method, interlace = struct.unpack(">IIBBBBB", block)
                require((w, h) == (width, height) and depth == 8 and color in (0, 2)
                        and compression == method == interlace == 0, error)
                stride = 1 + width * (3 if color else 1)
                remaining = stride * height
            elif tag == b"IDAT":
                lines = stream.decompress(block, remaining + 1)
                # IDAT boundaries can fall partway through a scanline.
                next_filter = remaining % stride
                require(len(lines) <= remaining and not stream.unused_data
                        and all(f <= 4 for f in lines[next_filter::stride]), error)
                remaining -= len(lines)
            else:
                require(tag == b"IEND" and size == 0 and offset == len(data)
                        and stream.eof and remaining == 0, error)
                return "RGB" if color else "L"
    except (zlib.error, struct.error, OverflowError):
        pass
    raise ValueError(error)


def lineage(manifest, checked, today):
    required = {"capture", "retain", "annotate", "export", "evaluate"}
    if manifest["distribution"] == "redistributable":
        required.add("redistribute")
    sources = {}
    require(isinstance(manifest["sources"], list) and manifest["sources"], "missing sources")
    for source in manifest["sources"]:
        fields(source, "source_id sha256 origin created revision transformations authorization",
               "source")
        key = source["source_id"]
        require(identifier(key) and key not in sources and digest(source["sha256"])
                and number(source["revision"], 1) and day(source["created"]) <= checked
                and source["origin"] in ("synthetic", "recording")
                and isinstance(source["transformations"], list)
                and all(map(identifier, source["transformations"])), "invalid or duplicate source")
        if manifest["validation"]["policy"] == "contract":
            require(source["origin"] == "synthetic", "contract fixtures must be synthetic")
        grant = source["authorization"]
        fields(grant, "decision_id status scope expires", "authorization")
        scope = grant["scope"]
        require(identifier(grant["decision_id"]) and grant["status"] == "granted"
                and isinstance(scope, list) and all(map(identifier, scope))
                and len(scope) == len(set(scope))
                and required <= set(scope) <= required | {"redistribute"}
                and (grant["expires"] == "never" or day(grant["expires"]) > today),
                "authorization: missing or expired grant")
        sources[key] = source["sha256"]

    frames = {}
    positions = set()
    require(isinstance(manifest["frames"], list) and manifest["frames"], "missing frames")
    for frame in manifest["frames"]:
        fields(frame, "frame_id source_id sequence_id stream index time_ms width height "
               "duplicate_group", "frame")
        key = frame["frame_id"]
        group = frame["duplicate_group"]
        require(identifier(key) and key not in frames and identifier(frame["source_id"])
                and frame["source_id"] in sources and identifier(frame["sequence_id"])
                and (group is None or identifier(group))
                and all(number(frame[k]) for k in ("stream", "index", "time_ms"))
                and all(number(frame[k], 1) and frame[k] <= 16384 for k in ("width", "height"))
                and frame["width"] * frame["height"] <= 67108864, "invalid or duplicate frame")
        position = (frame["source_id"], frame["stream"], frame["index"])
        require(position not in positions, "duplicate frame position")
        positions.add(position)
        frames[key] = frame
    require({f["source_id"] for f in frames.values()} == sources.keys(), "unreferenced source")
    return sources, frames


def check_manifest(manifest, config):
    fields(manifest, "manifest_version sample_version dataset_id revision snapshot_revision "
           "distribution sources frames splitting checksums validation statistics", "manifest")
    require(manifest["manifest_version"] == manifest["sample_version"] == VERSION,
            "unsupported manifest or sample version")
    require(manifest["dataset_id"] == config.dataset_id and number(manifest["revision"], 1)
            and manifest["revision"] == config.revision, "wrong dataset ID or revision")
    require(manifest["distribution"] in ("local", "redistributable"), "unknown distribution")
    hashes = manifest["checksums"]
    require(isinstance(hashes, dict) and hashes.keys() == TABLES and all(map(digest, hashes.values())),
            "invalid manifest checksums")
    report = manifest["validation"]
    fields(report, "snapshot_revision policy version checked_on errors warnings", "validation")
    today = datetime.now(UTC).date()
    checked = day(report["checked_on"])
    require(number(manifest["snapshot_revision"], 1) and number(report["snapshot_revision"], 1)
            and report["snapshot_revision"] == manifest["snapshot_revision"]
            and report["policy"] in ("reviewed-ocr", "contract") and report["version"] == VERSION
            and checked <= today and number(report["errors"]) and report["errors"] == 0
            and isinstance(report["warnings"], list) and all(map(identifier, report["warnings"])),
            "stale or unsupported validation report")
    plan = manifest["splitting"]
    fields(plan, "rule version seed splits", "splitting")
    names = plan["splits"]
    require(plan["rule"] == "grouped" and plan["version"] == VERSION and number(plan["seed"])
            and isinstance(names, list) and all(s in SPLITS for s in names)
            and len(names) == len(set(names)), "unsupported split policy")
    require(config.split in names, "requested split absent from manifest")
    stats = manifest["statistics"]
    fields(stats, "samples by_split", "statistics")
    counts = stats["by_split"]
    require(number(stats["samples"], 1) and isinstance(counts, dict) and counts.keys() == set(names)
            and all(number(n, 1) for n in counts.values()), "invalid split statistics")
    return lineage(manifest, checked, today)


def check_row(row, where, frames):
    fields(row, "annotation image sha256 split", where)
    a = row["annotation"]
    fields(a, "schema_version sample_id revision frame_id box category_id language layout_id "
           "review reason type type_version payload", where)
    require(a["schema_version"] == a["type_version"] == VERSION and a["type"] == "ocr",
            f"{where}: unsupported annotation version or type")
    fields(a["payload"], "text", where)
    text = a["payload"]["text"]
    require(a["review"] == "verified" and a["reason"] is None and isinstance(text, str)
            and not re.search(r"[\ud800-\udfff]", text), f"{where}: expected verified Unicode text")
    key = a["sample_id"]
    require(all(identifier(a[k]) for k in ("sample_id", "frame_id", "category_id", "layout_id"))
            and number(a["revision"], 1) and isinstance(a["language"], str)
            and re.fullmatch("unknown|[a-z]{2,3}(-[A-Z][a-z]{3})?(-[A-Z]{2}|-[0-9]{3})?",
                             a["language"]), f"{where}: invalid annotation metadata")
    require(row["image"] == f"images/crop-{key}.png" and digest(row["sha256"]),
            f"{where}: unsafe crop path or invalid digest")
    frame = frames.get(a["frame_id"])
    box = a["box"]
    require(frame and isinstance(box, list) and len(box) == 4 and all(map(number, box))
            and box[0] < box[2] <= frame["width"] and box[1] < box[3] <= frame["height"],
            f"{where}: check frame and crop box")
    return a, frame


def samples(root, manifest, config, sources, frames):
    hashes = manifest["checksums"]
    read(root / "README.md", "README", hashes["README.md"]).decode("utf-8")
    data = read(root / "samples.jsonl", "JSONL", hashes["samples.jsonl"])
    require(data.endswith(b"\n") and b"\r" not in data, "JSONL: expected LF-terminated rows")
    table = io.StringIO(newline="")
    writer = csv.writer(table, quoting=csv.QUOTE_ALL, lineterminator="\n")
    writer.writerow(COLUMNS)
    counts = Counter()
    groups = {}
    used = set()
    images = set()
    selected = []
    previous = ""
    for index, line in enumerate(io.BytesIO(data), 1):
        where = f"JSONL row {index}"
        row = parse(line, where)
        a, frame = check_row(row, where, frames)
        key, split = a["sample_id"], row["split"]
        require(previous < key, f"{where}: duplicate or unordered sample ID")
        previous = key
        require(split in manifest["splitting"]["splits"], f"{where}: undeclared split")
        counts[split] += 1
        used.add(a["frame_id"])
        for kind, group in (("source", sources[frame["source_id"]]),
                            ("sequence", frame["sequence_id"]), ("duplicate", frame["duplicate_group"])):
            if group is not None:
                require(groups.setdefault((kind, group), split) == split,
                        f"{where}: {kind} crosses splits")
        text = a["payload"]["text"]
        writer.writerow([VERSION, key, a["revision"], a["frame_id"], *a["box"], a["category_id"],
                         a["language"], a["layout_id"], "verified", "ocr", VERSION, text,
                         row["image"], row["sha256"], split])
        images.add(f"crop-{key}.png")
        left, top, right, bottom = a["box"]
        width, height = right - left, bottom - top
        mode = png_mode(image_bytes(root, key, row["sha256"]), width, height, key)
        if split == config.split:
            selected.append(Sample(key, text, a["category_id"], a["language"], a["layout_id"],
                                   row["image"], row["sha256"], width, height, mode))

    stats = manifest["statistics"]
    require(selected and counts.total() == stats["samples"] and counts == stats["by_split"],
            "missing samples or wrong split counts")
    require(used == frames.keys(), "unreferenced frame")
    require(read(root / "samples.csv", "CSV", hashes["samples.csv"]) == table.getvalue().encode(),
            "CSV: rows differ from JSONL")
    require({p.name for p in (root / "images").iterdir()} == images, "unexpected images")
    return tuple(selected)


def load_inputs(package, config_path, *, split):
    """Validate the entire package before exposing any benchmark inputs."""
    config = load_config(Path(config_path), split)
    root = Path(package).absolute()
    require(".." not in root.parts and not root.name.startswith(".studio-pending-")
            and not root.anchor.startswith(("//", "\\\\")), "unsafe package path")
    try:
        for path in (*reversed(root.parents), root):
            check_path(path, True, "package")
        require({p.name for p in root.iterdir()} == TABLES | {"images", "manifest.json"},
                "package: missing or unexpected files")
        raw = read(root / "manifest.json", "manifest", config.manifest_sha256)
        manifest = parse(raw, "manifest")
        sources, frames = check_manifest(manifest, config)
        return Inputs(root, config, samples(root, manifest, config, sources, frames))
    except OSError:
        raise ValueError("cannot read package directory") from None
    except UnicodeError:
        raise ValueError("invalid UTF-8 package text") from None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package")
    parser.add_argument("config")
    parser.add_argument("--split", choices=SPLITS, required=True)
    args = parser.parse_args()
    try:
        inputs = load_inputs(args.package, args.config, split=args.split)
    except ValueError as error:
        raise SystemExit(f"OCR dataset: {error}") from None
    print(json.dumps({"config": asdict(inputs.config),
                      "sample_ids": [s.sample_id for s in inputs.samples]}, sort_keys=True))
