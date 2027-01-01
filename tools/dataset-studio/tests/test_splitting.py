"""Synthetic reviewed snapshots and durable holdout boundaries."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from dataset_studio.adapters.local import LocalStore
from dataset_studio.domain.project import WorkspaceError
from dataset_studio.services.annotations import replay, save_region, verify
from dataset_studio.services.provenance import record
from dataset_studio.services.splitting import check_split, split
from dataset_studio.services.workspace import Workspace

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/workspace.json"
WEIGHTS = dict(development=6, validation=1, holdout=2, training=1)
PAIR = dict(development=3, holdout=1)


class Splitting(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("dataset_studio.services.provenance.utc_day", return_value="2026-12-30"))
        self.clock = self.enterContext(patch("dataset_studio.services.splitting.utc_day",
                                             return_value="2026-12-30"))

    def fixture(self, keys="abcdefghij", *, shared=False):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = LocalStore(Path(directory.name))
        self.workspace = Workspace(self.store)
        project = self.workspace.create("private-title")
        snapshot = project["snapshot"]
        self.key = snapshot["project_id"]
        example = json.loads(EXAMPLE.read_bytes())
        for key in keys:
            source, frame = "source-" + key, "frame-" + key
            project["paths"][source] = "private-" + key
            digest = ord("a" if shared and key == "b" else key)
            snapshot["sources"].append(dict(example["sources"][0], source_id=source,
                                            sha256=f"{digest:064x}"))
            sequence = "b" if shared and key == "c" else key
            duplicate = "repeat" if shared and key in "cd" else None
            snapshot["frames"].append(dict(example["frames"][0], frame_id=frame, source_id=source,
                                           sequence_id="seq-" + sequence, duplicate_group=duplicate))
            snapshot["annotations"].append(dict(example["annotations"][0], sample_id=key,
                                                frame_id=frame))
        self.workspace.save(project)
        for key in keys:
            record(self.workspace, self.key, self.revision(), "source-" + key, status="granted",
                   reviewer="private-reviewer", evidence="private-proof", expires="2027-01-01",
                   scope=["capture", "retain", "annotate", "export", "evaluate"],
                   labels=["export", "evaluate"])

    def revision(self):
        return self.workspace.open()["snapshot"]["revision"]

    def generate(self, weights=PAIR, seed=42, **options):
        return split(self.workspace, self.key, self.revision(), weights, seed=seed, **options)

    def check(self):
        return check_split(Workspace(self.store), self.key, self.revision())

    def test_verified_unknown_types_and_versions_stay_out_of_ocr_splits(self):
        self.fixture("a")
        project = self.workspace.open()
        rows = project["snapshot"]["annotations"]
        schema = Path(__file__).with_name("object-detection-0.1.0.schema.json")
        rows.append(json.loads(schema.read_bytes())["examples"][0])
        rows.append(dict(rows[0], sample_id="future-ocr", type_version="0.2.0"))
        self.workspace.save(project)
        report = self.generate(dict(development=1))
        self.assertEqual(report["memberships"], {"a": "development"})
        self.assertEqual(report["skipped"], {"unsupported": 2})
        self.assertEqual(self.check(), report)

    def test_order_and_seed_golden_membership(self):
        self.fixture()
        first = self.generate(WEIGHTS)
        self.assertEqual(first["statistics"], dict(samples=10, by_split=WEIGHTS))
        self.assertEqual(first["group_counts"], WEIGHTS)
        self.assertEqual(first["warnings"], [])
        self.assertEqual(first["splitting"], dict(rule="grouped", version="0.1.0", seed=42,
                                                  splits=list(WEIGHTS)))
        expected = dict.fromkeys("abcdefghij", "development")
        expected.update(a="holdout", c="holdout", j="validation", f="training")
        self.assertEqual(first["memberships"], expected)
        self.assertEqual(first, self.check())
        self.assertEqual(first, self.generate(WEIGHTS))
        self.assertNotIn("private", str(first))
        self.fixture("jihgfedcba")
        self.assertEqual(self.generate(dict(reversed(WEIGHTS.items())))["memberships"], expected)
        self.fixture()
        self.assertNotEqual(self.generate(WEIGHTS, 43)["memberships"], expected)

    def test_transitive_links_include_excluded_bridge_and_all_crops(self):
        self.fixture("abcdefg", shared=True)
        project = self.workspace.open()
        rows = project["snapshot"]["annotations"]
        rows.append(dict(rows[0], sample_id="empty", payload=dict(text="")))
        project["frame_decisions"] = [dict(frame_id="frame-c", choice="exclude", reason="repeat")]
        self.workspace.save(project)
        report = self.generate(exact=[("frame-e", "frame-d")], near=[("frame-e", "frame-f")])
        members = report["memberships"]
        self.assertEqual(set(members), set("abdefg") | {"empty"})
        self.assertEqual(len({members[k] for k in ["a", "b", "d", "e", "f", "empty"]}), 1)
        self.assertNotEqual(members["a"], members["g"])
        self.assertEqual(report["group_counts"], dict(development=1, holdout=1))
        self.assertEqual(report["skipped"], dict(excluded_frame=1))
        self.assertEqual(report["warnings"], ["grouped-proportions"])
        self.assertEqual(self.generate(), report)
        self.assertEqual(self.check(), report)

    def test_small_holdout_uses_the_matching_group_despite_seed_order(self):
        self.fixture("ab")
        project = self.workspace.open()
        rows = project["snapshot"]["annotations"]
        rows.extend(dict(rows[0], sample_id=f"crop-{i}") for i in range(8))
        self.workspace.save(project)
        result = self.generate(dict(development=9, holdout=1))
        self.assertEqual(result["memberships"]["b"], "holdout")
        self.assertEqual(result["statistics"]["by_split"], dict(development=9, holdout=1))
        self.assertEqual(result["warnings"], [])

    def test_protected_sources_cannot_switch_sides_or_merge(self):
        self.fixture("abcd")
        original = self.generate()
        held = next(k for k, name in original["memberships"].items() if name == "holdout")
        exposed = next(k for k in "abcd" if k != held)
        later = self.generate(dict(training=1, holdout=3), seed=123)
        self.assertEqual(later["memberships"][held], "holdout")
        self.assertEqual(later["group_counts"], dict(training=3, holdout=1))
        with self.assertRaisesRegex(WorkspaceError, "protected holdout"):
            self.generate(near=[("frame-" + held, "frame-" + exposed)])
        for name in ("development", "holdout"):
            with self.assertRaises(WorkspaceError):
                self.generate({name: 1})
        project = self.workspace.open()
        del project["split_plan"]
        with self.assertRaises(WorkspaceError):
            self.workspace.save(project)
        self.assertEqual(self.check(), later)

    def test_restored_text_and_predictions_do_not_qualify_as_verified(self):
        self.fixture("abc")
        data = self.workspace.open()
        data["snapshot"]["annotations"][1].update(review="pending", revision=4, reason="predicted")
        data = self.workspace.save(data)
        with self.assertRaises(WorkspaceError):
            verify(self.workspace, data, "frame-b", "b")
        data = save_region(self.workspace, data, "frame-a", "a", (1, 0, 4, 2))
        replay(self.workspace, data, "frame-a", action="undo")
        self.assertEqual(self.generate(dict(development=1))["memberships"], {"c": "development"})
        verify(self.workspace, self.workspace.open(), "frame-a", "a")
        self.assertEqual(set(self.generate(dict(development=1))["memberships"]), {"a", "c"})

    def test_permission_and_review_gaps_and_stale_plan(self):
        self.fixture("abc")
        project = self.workspace.open()
        rows = project["snapshot"]["annotations"]
        rows[0].update(review="pending", revision=4)
        self.workspace.save(project)
        record(self.workspace, self.key, self.revision(), "source-b", status="revoked",
               reviewer="private-reviewer", evidence="private-proof")
        with self.assertRaisesRegex(WorkspaceError, "1 independent eligible groups for 2"):
            self.generate()
        with self.assertRaisesRegex(WorkspaceError, "permission"):
            self.generate(dict(development=1), distribution="redistributable")
        report = self.generate(dict(development=1))
        self.assertEqual(report["memberships"], {"c": "development"})
        self.assertEqual(report["skipped"], dict(pending=1, permission=1))
        self.clock.return_value = "2027-01-01"
        with self.assertRaisesRegex(WorkspaceError, "permission"):
            self.check()

    def test_protected_groups_cannot_fill_new_sets(self):
        self.fixture("abcd")
        original = self.generate(dict(development=1, holdout=3))
        with self.assertRaisesRegex(WorkspaceError, "Protected boundaries"):
            self.generate(WEIGHTS)
        self.assertEqual(self.check(), original)

    def test_invalid_settings_empty_data_and_conflict_do_not_save(self):
        self.fixture("")
        with self.assertRaisesRegex(WorkspaceError, "0 independent"):
            self.generate()
        self.fixture("abc")
        before = self.revision()
        for weights in ({}, {"bad": 1}, {"validation": True}, {"holdout": 0}, {"training": -1}):
            with self.assertRaises(WorkspaceError):
                self.generate(weights)
        for seed in (-1, True, 0.5):
            with self.assertRaises(WorkspaceError):
                self.generate(seed=seed)
        with self.assertRaises(WorkspaceError):
            self.generate(exact=[("frame-a", "unknown")])
        with self.assertRaisesRegex(WorkspaceError, "conflict"):
            split(self.workspace, self.key, before - 1, PAIR, seed=0)
        self.assertEqual(self.revision(), before)

    def test_recheck_detects_inconsistent_counts_and_new_links(self):
        self.fixture("abcd")
        self.generate()
        project = self.workspace.open()
        project["split_plan"]["group_counts"]["development"] += 1
        self.workspace.save(project)
        with self.assertRaisesRegex(WorkspaceError, "inconsistent"):
            self.check()
        self.generate()
        project = self.workspace.open()
        for frame in project["snapshot"]["frames"]:
            frame["duplicate_group"] = "linked"
        self.workspace.save(project)
        with self.assertRaises(WorkspaceError):
            self.check()
