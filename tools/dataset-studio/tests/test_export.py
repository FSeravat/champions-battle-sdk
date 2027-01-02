"""Round-trip public files independently of the workspace and reject unsafe publication."""

import csv
from hashlib import sha256
import json
from pathlib import Path
import random
import struct
import tempfile
import unittest
from unittest.mock import patch
import zlib

from dataset_studio.adapters.package import LocalPackage, Staging
from dataset_studio.domain.project import WorkspaceError
from dataset_studio.services.export import export_dataset, png
from dataset_studio.services.provenance import record
from dataset_studio.services.validation import validate_dataset
from example_export import example


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def scanlines(data):
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    chunks = []
    pos = 8
    while pos < len(data):
        size, tag = struct.unpack_from(">I4s", data, pos)
        end = pos + 8 + size
        assert zlib.crc32(data[pos + 4:end]) == struct.unpack_from(">I", data, end)[0]
        chunks.append((tag, data[pos + 8:end]))
        pos = end + 4
    assert chunks[0][0] == b"IHDR" and chunks[-1] == (b"IEND", b"")
    assert all(tag == b"IDAT" for tag, _ in chunks[1:-1])
    width, height, *mode = struct.unpack(">IIBBBBB", chunks[0][1])
    assert mode == [8, 2, 0, 0, 0]
    return width, height, zlib.decompress(b"".join(block for _, block in chunks[1:-1]))


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.target = self.root / "package"
        self.private = self.root / "private"
        self.private.mkdir()
        self.workspace, self.cache, self.report = example(self.private)

    def export(self, target=None, *, report=None, quota=100000, **options):
        return export_dataset(self.workspace, self.cache, LocalPackage(target or self.target, quota=quota),
                              self.report if report is None else report,
                              dataset_id="synthetic-ocr", revision=17, **options)

    def clean(self):
        self.assertEqual(list(self.root.iterdir()), [self.private])

    def test_relocated_exact_tables_lineage_pixels_and_reproducibility(self):
        project = self.workspace.open()
        receipt = self.export()
        self.assertEqual(self.export(self.root / "copy"), receipt)
        with self.assertRaises(WorkspaceError):
            self.export()
        target = self.target.rename(self.root / "moved")
        self.private.rename(self.root / "offline")
        manifest = json.loads((target / "manifest.json").read_bytes())
        self.assertEqual(receipt, dict(dataset_id="synthetic-ocr", revision=17,
                                      manifest_sha256=digest(target / "manifest.json")))
        self.assertEqual(manifest["revision"], 17)
        self.assertEqual(manifest["validation"], self.report["validation"])
        self.assertIn("coverage-gap", manifest["validation"]["warnings"])
        self.assertEqual(manifest["statistics"], project["split_plan"]["statistics"])
        self.assertEqual(manifest["splitting"], project["split_plan"]["splitting"])
        for source in manifest["sources"]:
            self.assertNotIn("redistribute", source["authorization"]["scope"])
        self.assertEqual(set(manifest["checksums"]), {"samples.csv", "samples.jsonl", "README.md"})
        for name, expected in manifest["checksums"].items():
            self.assertEqual(digest(target / name), expected)
        self.assertIn("Do not redistribute", (target / "README.md").read_text(encoding="utf8"))
        for path in target.rglob("*"):
            if path.is_file():
                self.assertNotIn(b"private", path.read_bytes())
        data = (target / "samples.jsonl").read_bytes()
        self.assertTrue(data.endswith(b"\n"))
        rows = [json.loads(line) for line in data[:-1].split(b"\n")]
        expected = sorted((a for a in project["snapshot"]["annotations"] if a["review"] == "verified"),
                          key=lambda a: a["sample_id"])
        self.assertEqual([r["annotation"] for r in rows], expected)
        with (target / "samples.csv").open(encoding="utf-8", newline="") as stream:
            cells = list(csv.DictReader(stream, strict=True))
        self.assertEqual([c["text"] for c in cells], [a["payload"]["text"] for a in expected])
        self.assertIn(b'"=1,""two""\r\nthree\r"', (target / "samples.csv").read_bytes())
        self.assertEqual({r["split"] for r in rows}, {"development", "holdout"})
        for row, item in zip(rows, expected, strict=True):
            key = item["sample_id"]
            self.assertEqual(row["split"], project["split_plan"]["memberships"][key])
            self.assertEqual(row["image"], f"images/crop-{key}.png")
            self.assertEqual(digest(target / row["image"]), row["sha256"])
        self.assertEqual([scanlines((target / r["image"]).read_bytes()) for r in rows], [
            (4, 2, b"\0" + bytes(range(12)) + b"\0" + bytes(range(12, 24))),
            (1, 1, b"\0" + bytes(range(21, 24))),
            (2, 2, b"\0" + bytes(range(131, 137)) + b"\0" + bytes(range(143, 149))),
        ])

    def test_failed_stale_and_tampered_reports(self):
        for report in ({}, dict(self.report, approved=False), dict(self.report, input_sha256="a" * 64),
                       dict(self.report, distribution="redistributable"), dict(self.report, validation={})):
            with self.assertRaises(WorkspaceError):
                self.export(report=report)
        self.workspace.save(self.workspace.open())
        with self.assertRaises(WorkspaceError):
            self.export()
        self.clean()

    def test_unreviewed_even_with_previous_approval(self):
        project = self.workspace.open()
        del project["ocr_reviews"]
        self.workspace.store.path.write_text(json.dumps(project), encoding="utf8")
        blocked = validate_dataset(self.workspace, self.cache, self.report["project_id"],
                                   self.report["snapshot_revision"])
        self.assertIn("unreviewed", {e["code"] for e in blocked["errors"]})
        for report in (blocked, self.report):
            with self.assertRaises(WorkspaceError):
                self.export(report=report)
        self.clean()

    def test_pixels_changed_before_or_during_export(self):
        real = self.cache.pixels
        for after in (0, 2):
            calls = 0

            def changed(frame):
                nonlocal calls
                calls += 1
                data = real(frame)
                return data if calls <= after else b"\x10" + data[1:]

            with patch.object(self.cache, "pixels", side_effect=changed), self.assertRaises(WorkspaceError):
                self.export()
            self.clean()

    def test_revoke_or_cross_midnight_before_rename(self):
        with patch("dataset_studio.services.export.utc_day", return_value="2099-12-31"):
            with self.assertRaises(WorkspaceError):
                self.export()
        verify = Staging.verify

        def revoke(package):
            verify(package)
            record(self.workspace, self.report["project_id"], self.report["snapshot_revision"],
                   "source-a", status="revoked", reviewer="private", evidence="private")

        with patch.object(Staging, "verify", revoke), self.assertRaises(WorkspaceError):
            self.export()
        self.clean()

    def test_corrupt_staging_is_never_published(self):
        verify = Staging.verify

        def corrupt(package):
            (package.root / "images/crop-label-a.png").write_bytes(b"damaged")
            verify(package)

        with patch.object(Staging, "verify", corrupt), self.assertRaisesRegex(WorkspaceError, "verification"):
            self.export()
        self.clean()

    def test_reject_linked_file_even_when_digest_matches(self):
        verify = Staging.verify

        def link(package):
            (self.private / "alias").hardlink_to(package.root / "samples.csv")
            verify(package)

        with patch.object(Staging, "verify", link), self.assertRaisesRegex(WorkspaceError, "verification"):
            self.export()
        self.clean()

    def test_multiple_scanline_batches(self):
        rgb = random.Random(42).randbytes(300 * 67)
        data = b"".join(png(rgb, 300, [1, 1, 98, 66]))
        expected = b"".join(b"\0" + rgb[i + 3:i + 294] for i in range(300, 66 * 300, 300))
        self.assertEqual(scanlines(data), (97, 65, expected))

    def test_cancel_quota_and_io_failure(self):
        def cancelled():
            return any(self.root.glob(".studio-pending-*/images/*.png"))

        with self.assertRaisesRegex(WorkspaceError, "cancelled"):
            self.export(cancelled=cancelled)
        self.clean()
        with self.assertRaisesRegex(WorkspaceError, "quota"):
            self.export(quota=100)
        self.clean()
        with patch.object(Path, "rename", side_effect=PermissionError("private")):
            with self.assertRaisesRegex(WorkspaceError, "permissions"):
                self.export()
        self.clean()
        with patch.object(Staging, "verify", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.export()
        self.clean()

    def test_invalid_identity_or_revision(self):
        for key, revision in (("../unsafe", 1), ("valid", 0), ("valid", True)):
            with self.assertRaises(WorkspaceError):
                export_dataset(self.workspace, self.cache, LocalPackage(self.target), self.report,
                               dataset_id=key, revision=revision)
        self.clean()

    def test_unsafe_destinations_and_occupied_target(self):
        (self.private / ".git").write_bytes(b"gitdir: private")
        for target in (self.private / "new", Path("relative"), self.private / ".." / "new",
                       self.root / "missing" / "new", self.root / "aux", self.root / ".git",
                       Path(__file__).resolve().parent / "new"):
            with self.assertRaises(WorkspaceError):
                self.export(target)
        self.clean()
        self.target.mkdir()
        with self.assertRaises(WorkspaceError):
            self.export()
        self.assertEqual(list(self.target.iterdir()), [])
