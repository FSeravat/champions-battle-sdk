"""Synthetic permissions only. Exercise the same on-disk workspace as the CLI."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from dataset_studio.adapters.local import LocalStore
from dataset_studio.domain.project import WorkspaceError
from dataset_studio.services.provenance import export_lineage, record, require_use
from dataset_studio.services.workspace import Workspace

LOCAL = ["capture", "retain", "annotate", "evaluate", "export"]
LABELS = ["evaluate", "export"]
EXAMPLE = Path(__file__).resolve().parents[1] / "examples/workspace.json"


class Permissions(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.workspace = Workspace(LocalStore(Path(directory.name)))
        self.clock = self.enterContext(patch("dataset_studio.services.provenance.utc_day",
                                             return_value="2026-12-30"))
        project = self.workspace.create("private-name")
        snapshot = project["snapshot"]
        example = json.loads(EXAMPLE.read_bytes())
        for key in ("sources", "frames", "annotations"):
            snapshot[key] = example[key]
        self.key = snapshot["project_id"]
        project["paths"] = {"source-a": "private-file.raw", "source-b": "second.raw"}
        snapshot["sources"].append(dict(snapshot["sources"][0], source_id="source-b",
                                        sha256="0" * 64))
        snapshot["frames"].append(dict(snapshot["frames"][0], source_id="source-b",
                                       frame_id="frame-b"))
        snapshot["annotations"].append(dict(snapshot["annotations"][0], sample_id="second",
                                            frame_id="frame-b"))
        self.project = self.workspace.save(project)

    def review(self, status="granted", **changes):
        options = dict(reviewer="private-reviewer", evidence="private-consent")
        if status == "granted":
            options.update(scope=LOCAL, labels=LABELS, expires="never")
        self.project = record(self.workspace, self.key, self.project["snapshot"]["revision"],
                              "source-a", status=status, **(options | changes))

    def check(self, distribution="local", samples=("label-a",)):
        return export_lineage(self.workspace, self.key, self.project["snapshot"]["revision"],
                              samples, distribution=distribution)

    def test_snapshot_grant_alone_and_missing_links_do_not_authorize(self):
        with self.assertRaisesRegex(WorkspaceError, "evidence"):
            self.check()
        self.review()
        for samples in ([], ["missing"], ["label-a", "second"]):
            with self.subTest(samples=samples), self.assertRaises(WorkspaceError):
                self.check(samples=samples)
        with self.assertRaises(WorkspaceError):
            self.check("public")

    def test_all_media_and_label_scopes_are_explicit(self):
        for field, codes in (("scope", LOCAL), ("labels", LABELS)):
            for code in codes:
                with self.subTest(code=code, field=field):
                    self.review(**{field: [item for item in codes if item != code]})
                    with self.assertRaisesRegex(WorkspaceError, "Insufficient"):
                        self.check()
        self.review(scope=LOCAL[:-1], labels=["evaluate"])
        require_use(self.project, "source-a", "evaluate")
        with self.assertRaises(WorkspaceError):
            self.check()

    def test_annotation_needs_capture_and_retention_but_no_export_grant(self):
        self.review(scope=["retain", "annotate"], labels=[])
        with self.assertRaises(WorkspaceError):
            require_use(self.project, "source-a", "annotate")
        self.review(scope=["capture", "retain", "annotate"], labels=[])
        require_use(self.project, "source-a", "annotate")
        for purpose in ("evaluate", "export", "redistribute", "unrecognized"):
            with self.assertRaises(WorkspaceError):
                require_use(self.project, "source-a", purpose)

    def test_separate_publication_grants_and_redacted_lineage(self):
        for media, labels in ((LOCAL, LABELS), (LOCAL + ["redistribute"], LABELS),
                              (LOCAL, LABELS + ["redistribute"])):
            self.review(scope=media, labels=labels)
            local = self.check()
            self.assertEqual(local["sources"][0]["authorization"]["scope"], LOCAL)
            with self.assertRaises(WorkspaceError):
                self.check("redistributable")
        self.review(scope=LOCAL + ["redistribute"], labels=LABELS + ["redistribute"],
                    transformations=["mask", "crop"])
        result = self.check("redistributable", ["label-b", "label-a"])
        current = self.workspace.open()["snapshot"]
        self.assertEqual(result, dict(snapshot_revision=current["revision"],
                                      distribution="redistributable", sources=current["sources"][:1],
                                      frames=current["frames"][:1]))
        self.assertEqual(result["frames"][0]["sequence_id"], "sequence-a")
        self.assertEqual(result["sources"][0]["transformations"], ["mask", "crop"])
        self.assertNotIn("private", json.dumps(result))
        self.assertNotIn("payload", json.dumps(result))

    def test_expiry_is_exclusive_and_rechecked_without_an_edit(self):
        self.review(expires="unknown")
        with self.assertRaises(WorkspaceError):
            self.check()
        self.review(expires="2026-12-31")
        self.check()
        for day in ("2026-12-31", "2027-01-01"):
            self.clock.return_value = day
            with self.assertRaisesRegex(WorkspaceError, "expiry"):
                self.check()

    def test_revocation_blocks_existing_derivatives_and_old_revision(self):
        self.review()
        old = self.check()
        for status in ("revoked", "disputed", "denied", "unknown"):
            self.review(status)
            with self.assertRaises(WorkspaceError):
                self.check()
        with self.assertRaisesRegex(WorkspaceError, "conflict"):
            export_lineage(self.workspace, self.key, old["snapshot_revision"], ["label-a"],
                           distribution="local")
        history = self.workspace.open()["permissions"]["source-a"]
        self.assertEqual([row["source"]["revision"] for row in history], list(range(1, 7)))
        self.assertEqual(history[1]["source"], old["sources"][0])
        self.assertEqual(history[2]["source"]["authorization"]["status"], "revoked")
        self.assertEqual(history[2]["review"]["decided"], "2026-12-30")

    def test_invalid_review_and_history_rewrite_are_atomic(self):
        for change in (dict(evidence=""), dict(reviewer="unknown"), dict(expires="bad"),
                       dict(sequence_id="other"), dict(labels=["retain"]), dict(scope=["public"])):
            with self.subTest(change=change), self.assertRaises(WorkspaceError):
                self.review(**change)
        self.review()
        self.review("disputed")
        for edit in ("history", "remove", "source"):
            project = self.workspace.open()
            if edit == "history":
                project["permissions"]["source-a"][1]["review"]["evidence"] = "replacement"
            elif edit == "remove":
                del project["permissions"]
            else:
                project["snapshot"]["sources"][0]["authorization"]["status"] = "granted"
            with self.assertRaises(WorkspaceError):
                self.workspace.save(project)
            self.assertEqual(self.workspace.open(), self.project)
