"""Read a real project on restart, including partially populated caches."""

import json
from pathlib import Path
from unittest.mock import patch

from dataset_studio.adapters.frames import FrameCache
from dataset_studio.adapters.local import LocalStore
from dataset_studio.domain.project import WorkspaceError
from dataset_studio.services.catalog import FrameCatalog
from dataset_studio.services.videos import Videos
from dataset_studio.services.workspace import Workspace
from test_extraction import ExtractionFixture, recording


class CatalogTests(ExtractionFixture):
    def reopen(self):
        return FrameCatalog(Workspace(LocalStore(self.root)), FrameCache(self.root))

    def test_large_catalog_with_ties_and_combined_filters(self):
        self.register(recording(scale=2000))
        project = self.workspace.open()
        snapshot = project["snapshot"]
        sources = sorted(s["source_id"] for s in snapshot["sources"])
        snapshot["frames"] = [
            dict(frame_id=f"f-{source}-{i}", source_id=source, sequence_id=f"seq-{source}",
                 stream=0, index=i, time_ms=i // 2, width=4, height=2, duplicate_group=None)
            for i in reversed(range(5000)) for source in reversed(sources)]
        self.workspace.save(project)
        catalog = self.reopen()
        self.assertFalse(self.cache.root.exists())
        seen = []
        offset = 0
        while offset is not None:
            page = catalog.page(limit=137, offset=offset)
            self.assertEqual(page["total"], 10000)
            self.assertLessEqual(len(page["frames"]), 137)
            seen.extend((f["source_id"], f["index"]) for f in page["frames"])
            offset = page["next_offset"]
        self.assertEqual(seen, [(s, t * 2 + i) for t in range(2500) for s in sources for i in (0, 1)])
        query = dict(source_id=self.key, start_ms=8, end_ms=9, state="missing", offset=1)
        matches = catalog.page(**query)
        self.assertEqual(matches["total"], 4)
        self.assertEqual([f["index"] for f in matches["frames"]], [17, 18, 19])
        self.assertEqual(matches, self.reopen().page(**query))
        self.assertEqual(catalog.page(offset=10000)["frames"], [])
        self.assertEqual(catalog.page(state="ready")["total"], 0)

    def test_empty_and_invalid_queries(self):
        catalog = self.reopen()
        self.assertEqual(catalog.page(limit=256)["frames"], [])
        with self.assertRaises(WorkspaceError):
            catalog.inspect("unknown")
        for args in (dict(limit=0), dict(limit=257), dict(limit=True), dict(offset=-1),
                     dict(start_ms=4, end_ms=3), dict(end_ms=False), dict(start_ms=-1),
                     dict(state="unknown"), dict(source_id="../private")):
            with self.subTest(args=args), self.assertRaises(WorkspaceError):
                catalog.page(**args)

    def test_relink_and_overlapping_plans(self):
        first, second = self.extract(timestamps_ms=[0, 40])
        original = self.reopen().inspect(first["frame_id"])
        moved = self.clip.rename(self.clips / "moved.mov")
        Videos(self.workspace, self.media, self.decoder).relocate(self.key, moved.name)
        self.extract("periodic", interval_ms=120)
        catalog = self.reopen()
        detail = catalog.inspect(first["frame_id"])
        self.assertEqual(original["frame"], detail["frame"])
        self.assertEqual(original["source_sha256"], detail["source_sha256"])
        self.assertNotIn(moved.name, str(detail))
        jobs = detail["extractions"]
        self.assertEqual([j["job_id"] for j in jobs], ["periodic", "sample"])
        self.assertEqual([j["config"]["plan"] for j in jobs],
                         [{"interval_ms": 120}, {"timestamps_ms": [0, 40]}])
        self.assertEqual(jobs[0]["config"]["decoder"], self.decoder.identity)
        jobs[1]["config"].clear()
        self.assertEqual(catalog.inspect(second["frame_id"])["extractions"], original["extractions"])
        self.assertEqual(catalog.page()["total"], 3)

    def test_missing_and_damaged_assets_reconcile_without_opening_pixels(self):
        first, second = self.extract(timestamps_ms=[0, 40])
        ready = self.reopen().page()["frames"]
        self.assertEqual(self.root / ready[0]["image_path"], self.image(first))
        self.image(first).unlink()
        self.image(second).write_bytes(b"truncated")
        before = self.workspace.open()
        with patch.object(self.workspace, "open", return_value=before), \
                patch.object(Path, "open", side_effect=AssertionError("opened pixels")):
            catalog = FrameCatalog(self.workspace, self.cache)
            self.assertEqual(catalog.page(state="missing")["frames"], [dict(ready[0], state="missing")])
            self.assertEqual(catalog.inspect(second["frame_id"])["frame"]["state"], "unavailable")
        self.assertEqual(self.reopen().page(), catalog.page())
        self.assertEqual(self.workspace.open(), before)
        self.image(second).unlink()
        self.extract(timestamps_ms=[0, 40], quota=0, expected="failed")
        failed = self.reopen().inspect(first["frame_id"])
        self.assertEqual(failed["extractions"][0]["status"], "failed")
        self.assertEqual(failed["frame"]["state"], "missing")
        for _ in range(2):
            self.extract(timestamps_ms=[0, 40])
            restored = self.reopen()
            self.assertEqual(restored.page(state="ready")["frames"], ready)
            self.assertEqual(len(restored.inspect(first["frame_id"])["extractions"]), 1)

    def test_legacy_links_require_verified_replay(self):
        frames = self.extract(interval_ms=40)
        project = self.workspace.open()
        del project["jobs"]["sample"]["checkpoint"]["frame_indices"]
        self.workspace.store.path.write_text(json.dumps(project), encoding="utf-8")
        self.assertEqual(self.reopen().inspect(frames[0]["frame_id"])["extractions"], [])
        self.image(frames[1]).unlink()
        self.extract(interval_ms=40, quota=0, expected="failed")
        partial = self.reopen()
        self.assertEqual(len(partial.inspect(frames[0]["frame_id"])["extractions"]), 1)
        self.assertEqual(partial.inspect(frames[1]["frame_id"])["extractions"], [])
        self.assertEqual(self.workspace.open()["jobs"]["sample"]["checkpoint"]["next_index"], 4)
        self.assertEqual(self.extract(interval_ms=40), frames)
        self.assertEqual(self.workspace.open()["jobs"]["sample"]["checkpoint"]["frame_indices"],
                         [0, 1, 2, 3])

    def test_cache_directory_replaced_by_file(self):
        frame, = self.extract(timestamps_ms=[0])
        self.cache.root.rename(self.root / "preserved")
        self.cache.root.write_bytes(b"unexpected")
        catalog = self.reopen()
        self.assertEqual(catalog.inspect(frame["frame_id"])["frame"]["state"], "unavailable")
        self.assertEqual(self.cache.root.read_bytes(), b"unexpected")

    def test_reject_broken_or_rewritten_links(self):
        self.extract(interval_ms=40)
        for indices in ([0, 0], [0, 4], [0, 1], [False], []):
            project = self.workspace.open()
            project["jobs"]["sample"]["checkpoint"]["frame_indices"] = indices
            with self.assertRaises(WorkspaceError):
                self.workspace.save(project)
        project = self.workspace.open()
        project["jobs"]["sample"]["checkpoint"]["config"]["plan"] = {"interval_ms": 41}
        with self.assertRaises(WorkspaceError):
            self.workspace.save(project)
        project = self.workspace.open()
        project["snapshot"]["frames"][0]["sequence_id"] = "different"
        with self.assertRaises(WorkspaceError):
            self.workspace.save(project)
