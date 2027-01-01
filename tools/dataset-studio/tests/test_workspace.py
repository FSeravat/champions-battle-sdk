"""Real filesystem tests, using only synthetic records and disposable directories."""

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from dataset_studio.adapters.local import LocalMedia, LocalStore
from dataset_studio.domain.project import WorkspaceError
from dataset_studio.services import workspace
from dataset_studio.services.annotations import regions, save_region, save_transcription
from dataset_studio.services.provenance import record
from dataset_studio.services.workspace import Workspace

HERE = Path(__file__).resolve().parent
EXAMPLE = HERE.parent / "examples/workspace.json"
LEGACY = (HERE / "storage-v1.json").read_bytes()


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = LocalStore(self.root)
        self.projects = Workspace(self.store)
        self.file = self.store.path

    def populate(self):
        project = self.projects.create("Private title")
        snapshot = project["snapshot"]
        example = json.loads(EXAMPLE.read_bytes())
        for key in ("sources", "frames", "annotations"):
            snapshot[key] = example[key]
        snapshot["sources"].append(dict(snapshot["sources"][0], source_id="source-b",
                                        sha256=hashlib.sha256(b"second").hexdigest()))
        project["paths"] = {"source-a": "a.raw", "source-b": "clips/b.raw"}
        project["progress"] = {"frame_id": "frame-a", "sample_id": "label-b"}
        project["jobs"]["extract"] = dict(source_id="source-b", status="running",
                                          checkpoint={"next_index": 12, "stream": 0})
        return self.projects.save(project)

    def test_reopen_and_resume(self):
        saved = self.populate()
        self.assertEqual(saved["snapshot"]["revision"], 2)
        reopened = Workspace(LocalStore(self.root)).open()
        self.assertEqual(saved["jobs"]["extract"]["status"], "running")
        saved["jobs"]["extract"]["status"] = "interrupted"
        self.assertEqual(reopened, saved)
        reopened["jobs"]["extract"]["status"] = "paused"
        reopened["progress"]["sample_id"] = "label-c"
        updated = self.projects.save(reopened)
        self.assertEqual(updated["snapshot"]["revision"], 3)
        self.assertEqual(self.projects.open(), updated)

    def test_duplicate_is_independent(self):
        self.populate()
        before = self.file.read_bytes()
        directory = self.root / "other"
        directory.mkdir()
        other = LocalStore(directory)
        copy = self.projects.duplicate(other)
        original = self.projects.open()
        self.assertNotEqual(copy["snapshot"]["project_id"], original["snapshot"]["project_id"])
        self.assertEqual(copy["snapshot"]["revision"], 1)
        self.assertEqual(copy["paths"], original["paths"])
        self.assertEqual(copy["snapshot"]["sources"], original["snapshot"]["sources"])
        self.assertEqual(copy["jobs"], original["jobs"])
        self.assertEqual({p.name for p in directory.iterdir()},
                         {"project.studio.json", "project.studio.lock"})
        copy["paths"]["source-a"] = "new/a.raw"
        copy["snapshot"]["annotations"][0].update(
            revision=4, review="pending", payload={"text": "edited"})
        updated = Workspace(other).save(copy)
        self.assertEqual(Workspace(other).open(), updated)
        self.assertEqual(self.file.read_bytes(), before)
        with self.assertRaisesRegex(WorkspaceError, "conflict"):
            self.projects.save(updated)
        with self.assertRaisesRegex(WorkspaceError, "exists"):
            self.projects.duplicate(other)

    def test_move_and_missing_media(self):
        self.populate()
        media = self.root / "media"
        media.mkdir()
        (media / "a.raw").write_bytes(bytes(range(8)))
        moved = self.root / "moved"
        media.rename(moved)
        project = self.projects.open()
        with patch("pathlib.Path.open", side_effect=AssertionError("media opened")):
            self.assertEqual(self.projects.missing_sources(project, LocalMedia(moved)),
                             ["source-b"])

    def test_invalid_locations(self):
        project = self.populate()
        for path in ("../escape", "/absolute", "a//b", "C:/x", "https://host/a",
                     "\\\\host\\share", "file:stream", "aux.raw", "x/.. /a", "a\\b"):
            with self.subTest(path=path), self.assertRaisesRegex(WorkspaceError, "Unsafe"):
                project["paths"]["source-a"] = path
                self.projects.save(project)
        for root in (HERE, Path("relative"), Path("//host/share/media")):
            with self.subTest(root=root), self.assertRaises(WorkspaceError):
                LocalStore(root)

    def test_link_escape(self):
        media = self.root / "media"
        media.mkdir()
        link = media / "link"
        outside = self.root / "outside"
        outside.mkdir()
        try:
            link.symlink_to(outside, target_is_directory=True)
        except OSError:
            # Windows development hosts can lack symlink creation privileges.
            if os.name != "nt":
                raise
            import subprocess
            subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", link, outside],
                           check=True, capture_output=True)
        with self.assertRaises(WorkspaceError):
            LocalMedia(media).available("link/private")
        with self.assertRaises(WorkspaceError):
            LocalStore(link)

    def test_lock_and_stale_save(self):
        original = self.projects.create("One")
        with self.store.locked(), self.assertRaisesRegex(WorkspaceError, "busy"):
            Workspace(LocalStore(self.root)).save(original)
        latest = self.projects.save(dict(original, name="Two"))
        with self.assertRaisesRegex(WorkspaceError, "conflict"):
            self.projects.save(original)
        with self.assertRaisesRegex(WorkspaceError, "exists"):
            self.projects.create("Three")
        self.assertEqual(self.projects.open(), latest)

    def test_preserve_identity_and_review(self):
        project = self.populate()
        before = self.file.read_bytes()
        for collection, i, edits in (
                ("sources", 0, dict(revision=2, sha256="0" * 64)),
                ("frames", 0, dict(index=1)),
                ("annotations", 0, dict(payload={"text": "edited"}, revision=4)),
                ("annotations", 0, dict(review="pending")),
                ("annotations", 3, dict(revision=2, payload={"values": []}))):
            edited = deepcopy(project)
            edited["snapshot"][collection][i].update(edits)
            with self.subTest(edits=edits), self.assertRaises(WorkspaceError):
                self.projects.save(edited)
        self.assertEqual(self.file.read_bytes(), before)

    def test_invalid_snapshots(self):
        project = self.populate()
        for kind, pointer, value, _ in json.loads((HERE / "invalid.json").read_bytes()):
            if kind != "workspace":
                continue
            edited = deepcopy(project)
            target = edited["snapshot"]
            *parents, key = pointer[1:].split("/")
            for part in parents:
                target = target[int(part) if isinstance(target, list) else part]
            target[key] = value
            with self.subTest(pointer=pointer), self.assertRaises(WorkspaceError):
                self.projects.save(edited)

    def test_legacy_ocr_edits_preserve_opaque_neighbors(self):
        self.file.write_bytes(LEGACY)
        project = self.projects.migrate()
        snapshot = project["snapshot"]
        legacy = json.loads(LEGACY)["snapshot"]["annotations"][0]
        detection = json.loads((HERE / "object-detection-0.1.0.schema.json").read_bytes())["examples"][0]
        future = dict(legacy, sample_id="future-ocr", type_version="0.2.0",
                      payload={"text": "opaque", "tokens": [1, None, "例"]})
        snapshot["annotations"].extend([detection, future])
        saved = self.projects.save(project)["snapshot"]
        record(self.projects, saved["project_id"], saved["revision"], "source-a",
               status="granted", reviewer="test", evidence="synthetic", expires="never",
               scope=["capture", "retain", "annotate"])
        mixed = self.projects.open()
        self.assertEqual(mixed["snapshot"]["annotations"], [legacy, detection, future])
        self.assertEqual(regions(mixed, "frame-a"), {"label-a": tuple(legacy["box"])})

        before = self.file.read_bytes()
        for item in (detection, future):
            key = item["sample_id"]
            with self.subTest(sample=key):
                with self.assertRaisesRegex(WorkspaceError, "active OCR"):
                    save_region(self.projects, mixed, "frame-a", key, None)
                with self.assertRaisesRegex(WorkspaceError, "active OCR"):
                    save_transcription(self.projects, mixed, "frame-a", key, text="overwrite",
                                       notes="", category_id="message", language="mul", layout_id="wide")
        edited = deepcopy(mixed)
        edited["snapshot"]["annotations"][-1]["payload"]["tokens"][0] = True
        with self.assertRaisesRegex(WorkspaceError, "read-only"):
            self.projects.save(edited)
        self.assertEqual(self.file.read_bytes(), before)

        save_region(self.projects, mixed, "frame-a", "label-a", (0, 0, 2, 2))
        moved = dict(legacy, revision=legacy["revision"] + 1, box=[0, 0, 2, 2])
        self.assertEqual(self.projects.open()["snapshot"]["annotations"], [moved, detection, future])

    def test_migration_backup_retry(self):
        self.file.write_bytes(LEGACY)
        with self.assertRaisesRegex(WorkspaceError, "migrate"):
            self.projects.open()
        with patch.object(self.store, "write", side_effect=OSError("private location")):
            with self.assertRaisesRegex(WorkspaceError, "I/O"):
                self.projects.migrate()
        self.assertEqual(self.file.read_bytes(), LEGACY)
        backup = self.root / "project.studio.v1.bak"
        self.assertEqual(backup.read_bytes(), LEGACY)
        result = self.projects.migrate()
        self.assertEqual(result, self.projects.open())
        self.assertEqual(result["snapshot"], json.loads(LEGACY)["snapshot"])
        self.assertEqual(result["paths"], json.loads(LEGACY)["paths"])
        self.assertEqual(backup.read_bytes(), LEGACY)

    def test_invalid_migration_and_corruption(self):
        for data in (b'{"format":', b'{"format":1,"format":2}', b'{"format":42}',
                     LEGACY.replace(b'"revision": 7', b'"revision": 0')):
            self.file.write_bytes(data)
            with self.assertRaises(WorkspaceError):
                self.projects.migrate()
            self.assertEqual(self.file.read_bytes(), data)
            self.assertFalse((self.root / "project.studio.v1.bak").exists())

    def test_interrupted_and_failed_writes(self):
        original = self.projects.create("One")
        for method, error in (("os.replace", KeyboardInterrupt),
                              ("os.fsync", OSError("disk full at private location"))):
            with patch(method, side_effect=error), self.assertRaises(
                    (KeyboardInterrupt, WorkspaceError)) as failure:
                self.projects.save(dict(original, name="Two"))
            self.assertNotIn("private", str(failure.exception))
            self.assertEqual(Workspace(LocalStore(self.root)).open(), original)
        # A process killed before replace leaves the last commit readable.
        (self.root / "project.studio.pending").write_bytes(b'{"broken":')
        self.assertEqual(self.projects.open(), original)
        with self.assertRaisesRegex(WorkspaceError, "Interrupted"):
            self.projects.save(original)

    def test_bounded_metadata(self):
        project = self.projects.create("One")
        size = self.file.stat().st_size
        with patch.object(workspace, "MAX_BYTES", size):
            with self.assertRaisesRegex(WorkspaceError, "exceeds"):
                self.projects.save(dict(project, name="Longer title"))
            self.assertEqual(self.projects.open(), project)
        with patch.object(workspace, "MAX_BYTES", size - 1):
            with self.assertRaisesRegex(WorkspaceError, "exceeds"):
                self.projects.open()
