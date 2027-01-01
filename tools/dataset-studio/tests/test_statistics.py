"""Coverage reports on synthetic workspace records, without media."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from dataset_studio.adapters.local import LocalStore
from dataset_studio.domain.project import WorkspaceError
from dataset_studio.services.provenance import record
from dataset_studio.services.splitting import split
from dataset_studio.services.statistics import statistics
from dataset_studio.services.workspace import Workspace

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/workspace.json"


class Statistics(unittest.TestCase):
    def setUp(self):
        day = "2026-12-30"
        for service in ("provenance", "splitting", "statistics"):
            clock = self.enterContext(patch(f"dataset_studio.services.{service}.utc_day",
                                            return_value=day))
            if service == "statistics":
                self.clock = clock
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.workspace = Workspace(LocalStore(Path(directory)))
        self.project = self.workspace.create("private-name")
        self.key = self.project["snapshot"]["project_id"]

    def report(self, **options):
        return statistics(self.workspace, self.key, self.project["snapshot"]["revision"], **options)

    def fixture(self, mixed=False):
        snapshot = self.project["snapshot"]
        example = json.loads(EXAMPLE.read_bytes())
        for name in ("sources", "frames", "annotations"):
            snapshot[name] = example[name]
        self.project["paths"]["source-a"] = "private-media.mov"
        self.project["ocr_notes"] = {"label-a": "private-notes"}
        rows = snapshot["annotations"]
        rows[0]["payload"]["text"] = "private-transcript"
        if mixed:
            self.project["paths"]["source-b"] = "private-other.mov"
            snapshot["sources"].append(dict(snapshot["sources"][0], source_id="source-b",
                                            sha256="b" * 64))
            frame = snapshot["frames"][0]
            snapshot["frames"].extend([dict(frame, frame_id="frame-b", source_id="source-b"),
                                       dict(frame, frame_id="frame-c", index=1)])
            rows.extend([dict(rows[0], sample_id="denied", frame_id="frame-b"),
                         dict(rows[0], sample_id="skipped", frame_id="frame-c"),
                         dict(rows[0], sample_id="draft", review="pending"),
                         dict(rows[0], sample_id="another", review="pending", frame_id="frame-b")])
            self.project["frame_decisions"] = [
                dict(frame_id="frame-a", choice="exclude", reason="repeat"),
                dict(frame_id="frame-a", choice="reset", reason="restore"),
                dict(frame_id="frame-c", choice="exclude", reason="blur")]
            self.project["ocr_reviews"] = [
                dict(sample_id="label-a", revision=1, review="pending", reason=None),
                dict(sample_id="label-a", revision=3, review="verified", reason=None)]
        revision = self.workspace.save(self.project)["snapshot"]["revision"]
        self.project = record(self.workspace, self.key, revision, "source-a", status="granted",
                              reviewer="private-reviewer", evidence="private-proof",
                              scope=["capture", "retain", "annotate", "export", "evaluate"],
                              labels=["export", "evaluate"], expires="2027-01-01")

    def test_empty_and_invalid_requests(self):
        report = self.report()
        self.assertEqual(report["totals"], dict(sources=0, frames=0, crops=0))
        self.assertEqual(sum(report["readiness"].values()), 0)
        self.assertEqual(report["coverage"]["splits"], {})
        self.assertEqual(report["blocked"], {})
        self.assertIn(dict(dimension="categories", value="message", count=0, minimum=1),
                      report["gaps"])
        for value in (-1, True, 0.5):
            with self.assertRaises(WorkspaceError):
                self.report(min_language=value)
        with self.assertRaises(WorkspaceError):
            self.report(distribution="other")
        with self.assertRaisesRegex(WorkspaceError, "conflict"):
            statistics(self.workspace, self.key, 2)
        self.assertEqual(self.workspace.open(), self.project)

    def test_sparse_taxonomy_unknown_and_retired(self):
        self.fixture()
        taxonomy = self.project["taxonomy"]
        taxonomy["categories"]["rare"] = dict(label="private-label", retired=False)
        taxonomy["layouts"]["wide"]["retired"] = True
        self.project = self.workspace.save(self.project)
        report = self.report(min_category=3, min_language=1, min_layout=4)
        self.assertEqual(report["coverage"]["categories"]["rare"], 0)
        self.assertEqual(report["coverage"]["languages"], {"mul": 1, "unknown": 1})
        self.assertEqual(report["coverage"]["layouts"], {"wide": 2})
        self.assertEqual(report["coverage"]["splits"], {"unassigned": 2})
        self.assertEqual(report["gaps"], [
            dict(dimension="categories", value=key, count=2 if key == "message" else 0, minimum=3)
            for key in sorted(taxonomy["categories"]) if key != "unknown"])
        self.assertEqual(self.report(min_category=0)["gaps"], [])
        self.assertNotIn("private", json.dumps(report))

    def test_mixed_rows_reconcile_and_match_splitting(self):
        self.fixture(mixed=True)
        report = self.report()
        self.assertEqual(report["totals"], dict(sources=2, frames=3, crops=8))
        self.assertEqual(report["sources"], dict(authorized=1, unauthorized=1))
        self.assertEqual(report["frames"], dict(included=2, excluded=1))
        self.assertEqual(report["decisions"], dict(frames=dict(exclude=2, reset=1),
                                                  ocr=dict(pending=1, verified=1),
                                                  sources=dict(granted=1)))
        self.assertEqual(report["exclusion_reasons"], dict(frames={"blur": 1}, crops={"unreadable": 1}))
        self.assertEqual(report["blocked"], dict(pending=["another", "draft"], unsupported=["label-d"],
                                                excluded=["label-c"], permission=["denied"],
                                                excluded_frame=["skipped"]))
        self.assertEqual(sum(report["readiness"].values()), report["totals"]["crops"])
        for counts in report["coverage"].values():
            self.assertEqual(sum(counts.values()), 2)
        self.assertEqual(self.workspace.open(), self.project)
        plan = split(self.workspace, self.key, report["snapshot_revision"], {"development": 1}, seed=42)
        self.project = self.workspace.open()
        result = self.report(min_category=0, min_split=3)
        self.assertEqual(result["readiness"], dict(plan["skipped"], ready=2))
        self.assertEqual(result["coverage"]["splits"], plan["statistics"]["by_split"])
        self.assertEqual(result["gaps"], [
            dict(dimension="splits", value="development", count=2, minimum=3)])
        self.assertEqual(self.report(distribution="redistributable")["readiness"]["ready"], 0)
        self.clock.return_value = "2027-01-01"
        expired = self.report()
        self.assertEqual(expired["readiness"]["permission"], 3)
        self.assertEqual(expired["coverage"]["splits"], {"development": 0})

    def test_deterministic_without_private_fields(self):
        self.fixture(mixed=True)
        first = self.report()
        self.assertEqual(first, self.report())
        self.assertNotIn("private", json.dumps(first))
        for name in ("sources", "frames", "annotations"):
            self.project["snapshot"][name].reverse()
        self.project = self.workspace.save(self.project)
        self.assertEqual(self.report(), dict(first, snapshot_revision=first["snapshot_revision"] + 1))
