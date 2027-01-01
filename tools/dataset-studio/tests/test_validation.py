"""Synthetic pre-export snapshots, cache damage and cross-source leakage."""

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from dataset_studio.adapters.frames import FrameCache
from dataset_studio.adapters.local import LocalStore
from dataset_studio.domain.project import WorkspaceError
from dataset_studio.services.annotations import save_transcription, verify
from dataset_studio.services.provenance import record
from dataset_studio.services.splitting import split
from dataset_studio.services.validation import human_report, validate_dataset
from dataset_studio.services.workspace import Workspace

DAY = "2026-12-30"


class Validation(unittest.TestCase):
    def setUp(self):
        for service in ("provenance", "splitting", "validation"):
            self.clock = self.enterContext(patch(f"dataset_studio.services.{service}.utc_day",
                                                 return_value=DAY))
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store = LocalStore(root)
        self.workspace = Workspace(self.store)
        self.cache = FrameCache(root)
        self.cache.root.mkdir()
        project = self.workspace.create("private-name")
        snapshot = project["snapshot"]
        self.key = snapshot["project_id"]
        example = json.loads((Path(__file__).parents[1] / "examples/workspace.json").read_bytes())
        for key, value in (("a", 10), ("b", 200)):
            source, frame = "source-" + key, "frame-" + key
            project["paths"][source] = f"private-{key}.mov"
            snapshot["sources"].append(dict(example["sources"][0], source_id=source, sha256=key * 64))
            snapshot["frames"].append(dict(example["frames"][0], frame_id=frame, source_id=source,
                                           sequence_id="seq-" + key))
            snapshot["annotations"].append(dict(example["annotations"][0], sample_id=key,
                                                frame_id=frame, review="pending", box=[0, 0, 2, 1],
                                                payload=dict(text="private-text" if key == "a" else "")))
            self.image(key, value, value)
        project["ocr_notes"] = {"a": "private-note"}
        project = self.workspace.save(project)
        for key in "ab":
            project = record(self.workspace, self.key, project["snapshot"]["revision"], "source-" + key,
                             status="granted", reviewer="private-reviewer", evidence="private-evidence",
                             expires="2027-01-01", scope=["capture", "retain", "annotate", "export",
                                                          "evaluate"], labels=["export", "evaluate"])
            project = verify(self.workspace, project, "frame-" + key, key)
        self.revision = split(self.workspace, self.key, project["snapshot"]["revision"],
                              dict(development=1, holdout=1), seed=42)["snapshot_revision"]
        self.project = self.workspace.open()

    def image(self, key, crop, rest):
        path = self.cache.root / f"image-frame-{key}.ppm"
        path.write_bytes(b"P6\n4 2\n255\n" + bytes([crop]) * 6 + bytes([rest]) * 18)
        return path

    def report(self, **options):
        report = validate_dataset(self.workspace, self.cache, self.key, self.revision, **options)
        self.assertNotIn("private", json.dumps(report) + human_report(report))
        self.assertEqual(report["approved"], not report["errors"])
        self.assertEqual("validation" in report, report["approved"])
        for item in report["errors"] + report["warnings"]:
            self.assertTrue(item["fix"])
        return report

    def blocked(self, code, **options):
        report = self.report(**options)
        self.assertFalse(report["approved"])
        self.assertIn(code, [item["code"] for item in report["errors"]])
        return next(item for item in report["errors"] if item["code"] == code)

    def write(self, project):
        # Deliberate on-disk corruption, including records rejected by normal saves.
        self.store.path.write_text(json.dumps(project), encoding="utf-8")

    def test_clean_empty_string_one_read_and_snapshot_binding(self):
        with patch.object(self.workspace, "open", wraps=self.workspace.open) as opened:
            clean = self.report(min_category=0)
            opened.assert_called_once()
        self.assertTrue(clean["approved"])
        self.assertEqual(clean["validation"], dict(policy="reviewed-ocr", version="0.1.0",
                         snapshot_revision=self.revision, checked_on=DAY, errors=0, warnings=[]))
        self.assertEqual(clean["warnings"], [])
        self.assertEqual(self.workspace.open(), self.project)
        self.assertEqual(clean, self.report(min_category=0))
        self.image("a", 11, 10)
        self.assertNotEqual(self.report(min_category=0)["input_sha256"], clean["input_sha256"])
        updated = save_transcription(self.workspace, self.project, "frame-a", "a", text="private-text",
                                     category_id="message", language="mul", layout_id="wide", notes="new")
        with self.assertRaisesRegex(WorkspaceError, "conflict"):
            self.report()
        self.revision = updated["snapshot"]["revision"]
        self.assertTrue(self.report()["approved"])

    def test_advisory_thresholds_and_grouped_proportions(self):
        report = self.report(min_split=2)
        self.assertTrue(report["approved"])
        self.assertEqual(report["validation"]["warnings"], ["coverage-gap"])
        self.assertIn("holdout (1/2)", human_report(report))
        self.assertEqual(report["minimums"]["splits"], 2)
        with self.assertRaises(WorkspaceError):
            self.report(min_category=-1)
        self.revision = split(self.workspace, self.key, self.revision,
                              dict(development=3, holdout=1), seed=42)["snapshot_revision"]
        self.assertIn("grouped-proportions", self.report()["validation"]["warnings"])

    def test_authorization_missing_expired_stale_or_insufficient_never_reads_denied_pixels(self):
        with patch.object(self.cache, "pixels", side_effect=AssertionError):
            self.blocked("invalid-authorization", distribution="redistributable")
            self.clock.return_value = "2027-01-01"
            self.blocked("invalid-authorization")
            self.clock.return_value = DAY
            project = deepcopy(self.project)
            del project["permissions"]
            self.write(project)
            self.blocked("invalid-authorization")
        self.project["permissions"]["source-a"][-1]["review"]["evidence"] = "unknown"
        self.write(self.project)
        self.blocked("invalid-authorization")

    def test_schema_failures_have_safe_findings(self):
        for field, value, code in [
            ("box", [0, 0, 5, 1], "invalid-box"),
            ("payload", {}, "missing-label"),
            ("payload", {"text": None}, "missing-label"),
            ("category_id", "unconfigured", "invalid-metadata"),
            ("frame_id", "missing", "invalid-metadata"),
            ("sample_id", "../private-path", "invalid-metadata"),
            ("sample_id", "b", "duplicate-id"),
        ]:
            with self.subTest(field=field, value=value):
                project = deepcopy(self.project)
                project["snapshot"]["annotations"][0][field] = value
                self.write(project)
                self.blocked(code)
        project = deepcopy(self.project)
        frames = project["snapshot"]["frames"]
        frames.append(dict(frames[0], frame_id="repeat"))
        self.write(project)
        self.blocked("duplicate-position")
        del self.project["snapshot"]["sources"][0]["sha256"]
        self.write(self.project)
        self.assertEqual(self.blocked("invalid-provenance")["ids"], ["source-a"])

    def test_missing_grant_and_invalid_cache_listing(self):
        with patch.object(self.cache, "assets", return_value=[]):
            self.blocked("missing-image")
        del self.project["snapshot"]["sources"][0]["authorization"]
        self.write(self.project)
        self.assertEqual(self.blocked("invalid-authorization")["ids"], ["source-a"])

    def test_image_missing_corrupt_or_wrong_size(self):
        path = self.image("b", 200, 200)
        path.unlink()
        self.assertEqual(self.blocked("missing-image")["ids"], ["frame-b"])
        for data in (b"private", b"P3\n4 2\n255\n" + bytes(24)):
            path.write_bytes(data)
            self.blocked("invalid-image")

    def test_missing_labels_unsupported_and_exclusions(self):
        snapshot = self.project["snapshot"]
        snapshot["frames"].append(dict(snapshot["frames"][0], frame_id="extra", index=1))
        self.write(self.project)
        self.assertEqual(self.blocked("missing-label")["ids"], ["extra"])
        self.project["frame_decisions"] = [dict(frame_id="extra", choice="exclude", reason="blur")]
        self.write(self.project)
        self.assertTrue(self.report()["approved"])
        row = dict(snapshot["annotations"][0], sample_id="future", type_version="1.0.0")
        snapshot["annotations"].append(row)
        self.write(self.project)
        self.blocked("unsupported-annotation")
        row.update(type_version="0.1.0", review="pending", payload=dict(text=None), reason="untranscribed")
        self.write(self.project)
        self.blocked("missing-label")
        self.blocked("unreviewed")
        row.update(review="excluded", reason="unreadable")
        self.write(self.project)
        self.assertTrue(self.report()["approved"])

    def test_current_human_event_required_even_with_verified_flag(self):
        for change in (dict(revision=1), dict(review="pending")):
            project = deepcopy(self.project)
            project["ocr_reviews"][0].update(change)
            self.write(project)
            self.assertEqual(self.blocked("unreviewed")["ids"], ["a"])
        del self.project["ocr_reviews"]
        self.write(self.project)
        self.blocked("unreviewed")
        project = self.project
        for key in "ab":
            project = verify(self.workspace, project, "frame-" + key, key)
        self.revision = project["snapshot"]["revision"]
        self.assertTrue(self.report()["approved"])
        with self.assertRaises(WorkspaceError):
            verify(self.workspace, project, "frame-a", "a")

    def test_split_required_current_and_nonempty(self):
        plan = self.project.pop("split_plan")
        self.write(self.project)
        self.blocked("missing-split")
        self.project["split_plan"] = plan
        plan["statistics"]["samples"] += 1
        self.write(self.project)
        self.blocked("stale-split")
        plan["memberships"]["a"] = "unknown"
        self.write(self.project)
        self.blocked("invalid-split")
        self.project.pop("split_plan")
        self.project["frame_decisions"] = [dict(frame_id="frame-" + k, choice="exclude", reason="blur")
                                           for k in "ab"]
        self.write(self.project)
        self.blocked("empty-dataset")

    def test_transitive_leakage_through_unassigned_frame_and_reviewed_links(self):
        frames = self.project["snapshot"]["frames"]
        frames.append(dict(frames[0], index=1, frame_id="bridge", sequence_id="seq-b"))
        self.write(self.project)
        self.assertEqual(self.blocked("split-leakage")["ids"], ["source-a", "source-b"])
        frames.pop()
        for kind in ("near", "exact"):
            self.project["split_plan"]["links"] = [[kind, "frame-a", "frame-b"]]
            self.write(self.project)
            self.blocked("split-leakage")

    def test_source_leakage_outside_holdout_and_duplicate_groups(self):
        frames = self.project["snapshot"]["frames"]
        for frame in frames:
            frame["duplicate_group"] = "repeat"
        self.write(self.project)
        self.blocked("split-leakage")
        for frame in frames:
            frame["duplicate_group"] = None
        plan = self.project["split_plan"]
        plan["splitting"]["splits"] = ["development", "validation"]
        plan["weights"] = plan["statistics"]["by_split"] = plan["group_counts"] = dict(
            development=1, validation=1)
        plan["boundaries"] = {"source-a": False, "source-b": False}
        plan["memberships"] = {"a": "development", "b": "validation"}
        self.project["snapshot"]["annotations"][1]["frame_id"] = "frame-a"
        self.project["progress"]["frame_id"] = "frame-a"
        self.write(self.project)
        self.assertEqual(self.blocked("split-leakage")["ids"], ["source-a"])

    def test_cross_split_pixels_in_full_frames_and_independent_crops(self):
        for value, code in ((10, "exact-leakage"), (14, "visual-leakage")):
            self.image("b", value, value)
            self.assertEqual(self.blocked(code)["kind"], "frame")
            self.image("b", value, 200)
            self.assertEqual(self.blocked(code)["ids"], ["a", "b"])
        self.image("b", 15, 200)
        self.assertTrue(self.report()["approved"])

    def test_same_split_duplicates_warn(self):
        snapshot = self.project["snapshot"]
        for i, value in enumerate((10, 14), 1):
            key = f"extra-{i}"
            frame = "frame-" + key
            snapshot["frames"].append(dict(snapshot["frames"][0], index=i, frame_id=frame))
            snapshot["annotations"].append(dict(snapshot["annotations"][0], sample_id=key, frame_id=frame))
            self.project["ocr_reviews"].append(dict(self.project["ocr_reviews"][0], sample_id=key))
            self.image(key, value, value)
        self.write(self.project)
        self.revision = split(self.workspace, self.key, self.revision,
                              dict(development=1, holdout=1), seed=42)["snapshot_revision"]
        report = self.report()
        self.assertTrue(report["approved"])
        for code in ("exact-duplicate", "visual-duplicate"):
            self.assertIn(code, report["validation"]["warnings"])
