"""Project taxonomy and compatibility with existing OCR records."""

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from dataset_studio.adapters.local import LocalStore
from dataset_studio.domain.project import WorkspaceError
from dataset_studio.services.taxonomy import configure
from dataset_studio.services.workspace import Workspace

HERE = Path(__file__).resolve().parent
EXAMPLES = HERE.parent / "examples"


class TaxonomyTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = LocalStore(Path(folder.name))
        self.workspace = Workspace(self.store)
        self.project = self.workspace.create("Synthetic")

    def edit(self, operation, group, key, label=None):
        snapshot = self.project["snapshot"]
        self.project = configure(self.workspace, snapshot["project_id"], snapshot["revision"],
                                 operation, group, key, label)

    def populate(self):
        example = json.loads((EXAMPLES / "workspace.json").read_bytes())
        for field in ("sources", "frames", "annotations"):
            self.project["snapshot"][field] = example[field]
        self.project["paths"]["source-a"] = "clip.raw"
        self.project = self.workspace.save(self.project)

    def test_defaults_and_project_local_changes(self):
        defaults = self.project["taxonomy"]
        self.assertEqual(set(defaults["categories"]),
                         {"name", "action", "message", "number", "status", "interface",
                          "other", "unknown"})
        self.assertEqual(set(defaults["languages"]), {"unknown", "mul"})
        self.assertEqual(set(defaults["layouts"]), {"unknown", "wide"})
        self.edit("add", "categories", "turn", "Turn")
        self.edit("rename", "categories", "turn", "Rodada")
        for tag in ("pt-BR", "ja", "zh-Hant", "es-419", "abc-Latn-US"):
            self.edit("add", "languages", tag, tag)
        self.edit("add", "layouts", "a" * 64, "Portrait")
        self.assertEqual(self.workspace.open(), self.project)
        self.assertEqual(self.project["taxonomy"]["categories"]["turn"]["label"], "Rodada")
        other = self.store.path.parent / "copy"
        other.mkdir()
        copy = self.workspace.duplicate(LocalStore(other))
        self.assertEqual(copy["taxonomy"], self.project["taxonomy"])
        self.edit("retire", "categories", "turn")
        self.assertFalse(Workspace(LocalStore(other)).open()["taxonomy"]["categories"]["turn"]["retired"])
        with self.assertRaisesRegex(WorkspaceError, "conflict"):
            configure(self.workspace, self.project["snapshot"]["project_id"], 1,
                      "add", "categories", "stale", "Stale")

    def test_invalid_edits_leave_project_unchanged(self):
        for group, invalid in (
                ("languages", ("", "Pt", "en_us", "en-us", "en-LATN", "ja\n", "abcd", "es-４１９")),
                ("layouts", ("Wide", "a" * 65, "1", "a/b", " ")),
                ("categories", ("a.b", "a b", "1", ""))):
            for key in invalid:
                with self.subTest(key=key), self.assertRaises(WorkspaceError):
                    self.edit("add", group, key, "Invalid")
            for operation in ("add", "rename", "retire"):
                with self.assertRaises(WorkspaceError):
                    self.edit(operation, group, "unknown", None if operation == "retire" else "Other")
        for group, key in (("languages", "mul"), ("layouts", "wide"), ("categories", "message")):
            with self.assertRaisesRegex(WorkspaceError, "Duplicate"):
                self.edit("add", group, key, "Duplicate")
            with self.assertRaises(WorkspaceError):
                self.edit("rename", group, key, "  ")
        self.assertEqual(self.workspace.open()["snapshot"]["revision"], 1)

    def test_retirement_preserves_versioned_labels_and_blocks_new_assignments(self):
        self.populate()
        snapshot = self.project["snapshot"]
        self.edit("rename", "categories", "message", "Dialogue")
        for group, key in (("categories", "message"), ("languages", "mul"), ("layouts", "wide")):
            self.edit("retire", group, key)
            with self.assertRaises(WorkspaceError):
                self.edit("add", group, key, "Reused")
        saved = self.workspace.open()
        self.assertEqual(saved["snapshot"], dict(snapshot, revision=snapshot["revision"] + 4))
        rows = [json.loads(line) for line in (EXAMPLES / "samples.jsonl").read_bytes().splitlines()]
        self.assertEqual(saved["snapshot"]["annotations"][:2], [row["annotation"] for row in rows])
        additions = saved["snapshot"]["annotations"]
        new = dict(additions[0], sample_id="new", category_id="unknown", layout_id="unknown",
                   language="unknown", review="pending", revision=1)
        additions.append(new)
        for field, retired in (("category_id", "message"), ("language", "mul"), ("layout_id", "wide")):
            for key in (retired, "xyz"):
                new[field] = key
                with self.subTest(field=field, key=key), self.assertRaises(WorkspaceError):
                    self.workspace.save(saved)
            new[field] = "unknown"
        updated = self.workspace.save(saved)
        self.assertEqual(updated["snapshot"]["annotations"][-1], new)

    def test_direct_saves_cannot_drop_ids_reactivate_or_bypass_review(self):
        self.populate()
        self.edit("retire", "categories", "action")
        for mutate in (lambda p: p.pop("taxonomy"),
                       lambda p: p["taxonomy"]["categories"].pop("action"),
                       lambda p: p["taxonomy"]["categories"]["action"].update(retired=False),
                       lambda p: p["taxonomy"]["layouts"]["unknown"].update(retired=True),
                       lambda p: p["snapshot"]["annotations"][0].update(revision=4, category_id="name")):
            project = deepcopy(self.project)
            mutate(project)
            with self.assertRaises(WorkspaceError):
                self.workspace.save(project)
        self.assertEqual(self.workspace.open(), self.project)

    def test_custom_assignments_and_edits_after_retirement(self):
        self.populate()
        self.edit("add", "categories", "turn", "Turn")
        self.edit("add", "languages", "pt-BR", "Portuguese")
        self.edit("add", "layouts", "tall", "Portrait")
        self.project["snapshot"]["annotations"][0].update(
            category_id="turn", language="pt-BR", layout_id="tall", revision=4, review="pending")
        self.project = self.workspace.save(self.project)
        self.edit("retire", "languages", "pt-BR")
        item = self.project["snapshot"]["annotations"][0]
        item.update(revision=5, review="verified")
        self.project = self.workspace.save(self.project)
        self.assertEqual(self.workspace.open()["snapshot"]["annotations"][0], item)
        self.project["snapshot"]["annotations"][1].update(
            revision=2, review="pending", language="pt-BR")
        with self.assertRaisesRegex(WorkspaceError, "active"):
            self.workspace.save(self.project)

    def test_legacy_values_survive_migration_and_open_without_writes(self):
        old = json.loads((HERE / "storage-v1.json").read_bytes())
        old["snapshot"]["annotations"][0].update(category_id="custom", language="pt-BR",
                                                layout_id="tall")
        self.store.path.write_text(json.dumps(old), encoding="utf-8")
        migrated = self.workspace.migrate()
        self.assertEqual(migrated["snapshot"], old["snapshot"])
        expected = migrated.pop("taxonomy")
        for group, key in (("categories", "custom"), ("languages", "pt-BR"), ("layouts", "tall")):
            self.assertEqual(expected[group][key], {"label": key, "retired": False})
        data = json.dumps(migrated).encode()
        self.store.path.write_bytes(data)
        opened = self.workspace.open()
        self.assertEqual(self.store.path.read_bytes(), data)
        self.assertEqual(opened, dict(migrated, taxonomy=expected))
        self.workspace.save(opened)
        self.assertEqual(json.loads(self.store.path.read_bytes())["taxonomy"], expected)
