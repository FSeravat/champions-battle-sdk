"""Offline contract checks for synthetic fixtures, independent of the SDK."""
import csv
import hashlib
from importlib.util import find_spec
import io
import json
import struct
import sys
import tempfile
import unittest
from collections import Counter
from copy import deepcopy
from pathlib import Path

if sys.flags.isolated and find_spec("jsonschema") is None:
    raise unittest.SkipTest("Contract probes require the separate jsonschema environment")

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

from example_packages import EXAMPLES, PIXELS, materialize

HERE = Path(__file__).resolve().parent
VERSION = "0.1.0"
COLUMNS = ("schema_version sample_id revision frame_id left top right bottom "
           "category_id language layout_id review type type_version text image sha256 split").split()


def validators():
    schemas = {}
    registry = Registry()  # No network retrieval.
    contracts = sorted((HERE.parent / "schemas").glob("*.schema.json"))
    for path in [*contracts, HERE / "object-detection-0.1.0.schema.json"]:
        schema = json.loads(path.read_bytes())
        Draft202012Validator.check_schema(schema)
        registry = registry.with_resource(schema["$id"], Resource.from_contents(schema))
        schemas[path.name.removesuffix(f"-{VERSION}.schema.json")] = schema
    return {key: Draft202012Validator(schema, registry=registry, format_checker=FormatChecker())
            for key, schema in schemas.items()}


SCHEMAS = validators()


def validate(name, value):
    error = next(SCHEMAS[name].iter_errors(value), None)
    if error:
        # Never include a failing value, which could contain private text or paths.
        raise ValueError(f"{name}{error.json_path[1:]}: check {error.validator}")


def index_by(records, key):
    result = {}
    for i, record in enumerate(records):
        if record[key] in result:
            raise ValueError(f"row {i}: duplicate {key}")
        result[record[key]] = record
    return result


def check_regions(snapshot, annotations):
    sources = index_by(snapshot["sources"], "source_id")
    frames = index_by(snapshot["frames"], "frame_id")
    index_by(annotations, "sample_id")
    positions = set()
    for frame in frames.values():
        if frame["source_id"] not in sources:
            raise ValueError(f"{frame['frame_id']}: unresolved source_id")
        position = (frame["source_id"], frame["stream"], frame["index"])
        if position in positions:
            raise ValueError(f"{frame['frame_id']}: duplicate presentation index in stream")
        positions.add(position)
    for item in annotations:
        frame = frames.get(item["frame_id"])
        if frame is None:
            raise ValueError(f"{item['sample_id']}: unresolved frame_id")
        left, top, right, bottom = item["box"]
        if not (0 <= left < right <= frame["width"] and 0 <= top < bottom <= frame["height"]):
            raise ValueError(f"{item['sample_id']}: check box against original dimensions")
    return frames


def check_workspace(workspace):
    validate("workspace", workspace)
    check_regions(workspace, workspace["annotations"])


def check_export(manifest, rows):
    validate("manifest", manifest)
    for row in rows:
        validate("sample", row)
    frames = check_regions(manifest, [row["annotation"] for row in rows])
    report = manifest["validation"]
    if report["snapshot_revision"] != manifest["snapshot_revision"]:
        raise ValueError("snapshot_revision: repeat validation")
    for source in manifest["sources"]:
        expiry = source["authorization"]["expires"]
        if expiry != "never" and expiry <= report["checked_on"]:
            raise ValueError(f"{source['source_id']}: expires before or on validation date")

    groups = {}
    for row in rows:
        annotation = row["annotation"]
        sample = annotation["sample_id"]
        if row["image"] != f"images/crop-{sample}.png":
            raise ValueError(f"{sample}: image must match sample_id")
        frame = frames[annotation["frame_id"]]
        for key in ("source_id", "sequence_id", "duplicate_group"):
            group = frame[key]
            if group is not None and groups.setdefault((key, group), row["split"]) != row["split"]:
                raise ValueError(f"{sample}: split leakage via {key}")
    counts = Counter(row["split"] for row in rows)
    if set(counts) != set(manifest["splitting"]["splits"]):
        raise ValueError("splitting: check declared splits")
    if set(frames) != {row["annotation"]["frame_id"] for row in rows}:
        raise ValueError("frames: remove unused frames")
    if {frame["source_id"] for frame in frames.values()} != {s["source_id"] for s in manifest["sources"]}:
        raise ValueError("sources: remove unused sources")
    if manifest["statistics"] != {"samples": len(rows), "by_split": counts}:
        raise ValueError("statistics: recount samples")


def csv_fields(row):
    a = row["annotation"]
    return [a["schema_version"], a["sample_id"], str(a["revision"]), a["frame_id"],
            *map(str, a["box"]), a["category_id"], a["language"], a["layout_id"],
            a["review"], a["type"], a["type_version"], a["payload"]["text"],
            row["image"], row["sha256"], row["split"]]


def check_digest(file, expected):
    if hashlib.sha256(file.read_bytes()).hexdigest() != expected:
        raise ValueError(f"{file.name}: SHA-256 mismatch")


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.workspace = json.loads((EXAMPLES / "workspace.json").read_bytes())
        self.manifest = json.loads((EXAMPLES / "local.manifest.json").read_bytes())
        with (EXAMPLES / "samples.jsonl").open(encoding="utf8", newline="") as lines:
            self.rows = [json.loads(line) for line in lines]

    def test_editing_and_empty_workspace(self):
        check_workspace(self.workspace)
        check_workspace(dict(self.workspace, sources=[], frames=[], annotations=[]))
        self.assertEqual(self.workspace["sources"][0]["sha256"], hashlib.sha256(PIXELS).hexdigest())
        self.assertEqual(self.workspace["annotations"][:2], [row["annotation"] for row in self.rows])
        self.assertEqual(self.workspace, json.loads(json.dumps(self.workspace)))

    def test_reviewed_lineage_matches_manifest_contract(self):
        from dataset_studio.adapters.frames import FrameCache
        from dataset_studio.adapters.local import LocalStore
        from dataset_studio.adapters.package import LocalPackage
        from dataset_studio.services.export import export_dataset
        from dataset_studio.services.provenance import record
        from dataset_studio.services.splitting import split
        from dataset_studio.services.validation import validate_dataset
        from dataset_studio.services.workspace import Workspace

        with tempfile.TemporaryDirectory() as folder:
            workspace = Workspace(LocalStore(Path(folder)))
            project = workspace.create("Private")
            snapshot = project["snapshot"]
            for key in ("sources", "frames", "annotations"):
                snapshot[key] = self.workspace[key]
            snapshot["annotations"] = snapshot["annotations"][:2]
            project["ocr_reviews"] = [
                {k: row[k] for k in ("sample_id", "revision", "review", "reason")}
                for row in snapshot["annotations"]]
            cache = FrameCache(Path(folder))
            cache.root.mkdir()
            rgb = bytes(channel for pixel in PIXELS for channel in (pixel,) * 3)
            (cache.root / "image-frame-a.ppm").write_bytes(b"P6\n4 2\n255\n" + rgb)
            project["paths"]["source-a"] = "private.raw"
            project = workspace.save(project)
            key = snapshot["project_id"]
            for distribution in ("local", "redistributable"):
                labels = ["export", "evaluate"]
                if distribution == "redistributable":
                    labels.append("redistribute")
                project = record(workspace, key, project["snapshot"]["revision"], "source-a",
                                 status="granted", reviewer="test", evidence="proof", expires="never",
                                 scope=["capture", "retain", "annotate", *labels], labels=labels)
                plan = split(workspace, key, project["snapshot"]["revision"], {"development": 1},
                             seed=42, distribution=distribution)
                revision = plan["snapshot_revision"]
                report = validate_dataset(workspace, cache, key, revision, distribution=distribution)
                self.assertTrue(report["approved"])
                target = Path(folder) / distribution
                receipt = export_dataset(workspace, cache, LocalPackage(target), report,
                                         dataset_id="synthetic-ocr", revision=revision)
                check_digest(target / "manifest.json", receipt["manifest_sha256"])
                manifest = json.loads((target / "manifest.json").read_bytes())
                rows = [json.loads(line) for line in (target / "samples.jsonl").read_bytes().splitlines()]
                check_export(manifest, rows)
                self.assertEqual(manifest["distribution"], distribution)
                with (target / "samples.csv").open(encoding="utf-8", newline="") as stream:
                    self.assertEqual(list(csv.reader(stream)), [COLUMNS, *map(csv_fields, rows)])
                project = workspace.open()

    def test_synthetic_packages(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            materialize(root)
            for name in ("local", "redistributable"):
                package = root / name
                manifest = json.loads((package / "manifest.json").read_bytes())
                self.assertEqual(manifest["distribution"], name)
                check_export(manifest, self.rows)
                for file, digest in manifest["checksums"].items():
                    check_digest(package / file, digest)
                for row in self.rows:
                    image = package / row["image"]
                    check_digest(image, row["sha256"])
                    left, top, right, bottom = row["annotation"]["box"]
                    self.assertEqual(struct.unpack_from(">II", image.read_bytes(), 16),
                                     (right - left, bottom - top))
                    image.write_bytes(b"corrupt")
                    with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                        check_digest(image, row["sha256"])

    def test_lossless_tables(self):
        texts = [row["annotation"]["payload"]["text"] for row in self.rows]
        self.assertEqual(texts, ['  "はい", e\u0301 ≠ é\n次 🎲 ', ""])
        lines = "".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n"
                        for row in self.rows)
        self.assertEqual(lines.encode(), (EXAMPLES / "samples.jsonl").read_bytes())
        data = (EXAMPLES / "samples.csv").read_bytes()
        table = list(csv.reader(io.StringIO(data.decode(), newline=""), strict=True))
        self.assertEqual(table, [COLUMNS, *map(csv_fields, self.rows)])
        output = io.StringIO(newline="")
        csv.writer(output, quoting=csv.QUOTE_ALL, lineterminator="\n").writerows(table)
        self.assertEqual(output.getvalue().encode(), data)

    def test_object_detection_extends_only_the_region_contract(self):
        item = SCHEMAS["object-detection"].schema["examples"][0]
        validate("object-detection", item)
        self.workspace["annotations"].append(item)
        check_workspace(self.workspace)
        with self.assertRaisesRegex(ValueError, "type"):
            validate("sample", dict(self.rows[0], annotation=item))

        # The OCR reader can preserve these records but cannot validate their meaning.
        for change in (dict(type="other"), dict(type_version="0.2.0"), dict(payload={}),
                       dict(payload={"class_id": ""}), dict(payload={"class_id": "marker", "text": ""})):
            candidate = dict(item, **change)
            with self.subTest(change=change):
                validate("annotation", candidate)
                with self.assertRaises(ValueError):
                    validate("object-detection", candidate)
        with self.assertRaisesRegex(ValueError, "schema_version"):
            validate("object-detection", dict(item, schema_version="0.2.0"))
        self.workspace["annotations"][-1] = dict(item, box=[2, 0, 5, 2])
        with self.assertRaisesRegex(ValueError, "box"):
            check_workspace(self.workspace)

    def test_opaque_types_and_exclusions_stay_local(self):
        pending = self.workspace["annotations"][-1]
        for kind in ("future", "ocr"):
            pending["type"] = kind  # 1.0.0 is unknown for both types.
            check_workspace(self.workspace)
            self.assertEqual(pending, json.loads(json.dumps(pending)))
            with self.assertRaisesRegex(ValueError, "type"):
                validate("sample", dict(self.rows[0], annotation=dict(pending, review="verified", reason=None)))
        with self.assertRaisesRegex(ValueError, "review"):
            validate("sample", dict(self.rows[0], annotation=self.workspace["annotations"][2]))

    def test_negative_fixtures(self):
        cases = json.loads((HERE / "invalid.json").read_bytes())
        for kind, pointer, value, expected in cases:
            with self.subTest(kind=kind, pointer=pointer):
                workspace, manifest, rows = deepcopy((self.workspace, self.manifest, self.rows))
                target = {"workspace": workspace, "manifest": manifest, "sample": rows[0]}[kind]
                *parents, key = pointer[1:].split("/")
                for part in parents:
                    target = target[int(part) if isinstance(target, list) else part]
                target[key] = value
                with self.assertRaisesRegex(ValueError, expected):
                    if kind == "workspace":
                        check_workspace(workspace)
                    else:
                        check_export(manifest, rows)

    def test_groups_across_sources(self):
        manifest = self.manifest
        source = deepcopy(manifest["sources"][0])
        source.update(source_id="source-b", sha256=hashlib.sha256(b"second").hexdigest())
        manifest["sources"].append(source)
        first = manifest["frames"][0]
        second = dict(first, frame_id="frame-b", source_id="source-b", sequence_id="sequence-b")
        manifest["frames"].append(second)
        manifest["splitting"]["splits"].append("holdout")
        manifest["statistics"]["by_split"] = {"development": 1, "holdout": 1}
        self.rows[1]["annotation"]["frame_id"] = "frame-b"
        self.rows[1]["split"] = "holdout"
        check_export(manifest, self.rows)
        for key in ("sequence_id", "duplicate_group"):
            with self.subTest(group=key):
                original = second[key]
                first[key] = second[key] = "shared"
                with self.assertRaisesRegex(ValueError, f"leakage via {key}"):
                    check_export(manifest, self.rows)
                second[key] = original

    def test_migration_on_copy(self):
        # Hypothetical pre-draft fixture only. No earlier release is supported.
        def migrate(original):
            copy = json.loads(original)
            if copy["schema_version"] == "0.0.1":
                if "project_id" in copy or "project_key" not in copy:
                    raise ValueError("project_key: ambiguous legacy identity")
                copy["project_id"] = copy.pop("project_key")
                copy["schema_version"] = VERSION
            check_workspace(copy)
            return copy

        before = deepcopy(self.workspace)
        before["schema_version"] = "0.0.1"
        before["project_key"] = before.pop("project_id")
        backup = json.dumps(before).encode()
        result = migrate(backup)
        self.assertEqual(result, self.workspace)
        self.assertEqual(migrate(json.dumps(result)), result)
        for invalid in (dict(self.workspace, schema_version="2.0.0"),
                        dict(before, project_id="conflict"), dict(before, revision=0)):
            original = json.dumps(invalid).encode()
            with self.assertRaises(ValueError):
                migrate(original)
            self.assertEqual(json.loads(original), invalid)
        self.assertEqual(json.loads(backup), before)
