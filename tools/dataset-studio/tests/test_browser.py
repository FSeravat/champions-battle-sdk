"""Exercise page boundaries, review signals and decoded-pixel transforms."""

from unittest import TestCase
from unittest.mock import patch

from dataset_studio.desktop.preview import Bitmap, Viewport
from dataset_studio.desktop.session import browse, select_project
from dataset_studio.domain.project import WorkspaceError
from dataset_studio.services.browser import Browser, HISTORY, PAGE, history
from test_extraction import ExtractionFixture, recording


class BrowserTests(ExtractionFixture):
    def test_large_unsorted_snapshot_visits_only_one_page_of_assets(self):
        data = self.workspace.open()
        data["snapshot"]["frames"] = [
            dict(source_id=self.key, frame_id=f"frame-{i}", time_ms=i // 2, index=i, stream=0,
                 width=4, height=2, sequence_id="sequence", duplicate_group=None)
            for i in reversed(range(10003))]
        data["progress"]["frame_id"] = "frame-9999"
        browser = Browser(data, self.cache)
        with patch.object(self.cache, "assets", wraps=self.cache.assets) as assets:
            page = browser.resume()
            self.assertEqual((page.total, page.offset, page.index), (10003, 9992, 7))
            self.assertEqual(page.current["index"], 9999)
            last = browser.neighbor(page, True)
            self.assertEqual([f["index"] for f in last.rows], [10000, 10001, 10002])
            self.assertEqual(browser.neighbor(last, False).rows, page.rows)
            self.assertEqual([len(c.args[0]) for c in assets.call_args_list], [PAGE, 3, PAGE])

    def test_filters_history_and_conflict(self):
        a, b, c = self.extract(timestamps_ms=[0, 40, 120])
        data = self.workspace.open()
        data["snapshot"]["annotations"] = [
            dict(frame_id=f["frame_id"], review=state)
            for f, state in [(a, "verified"), (b, "excluded"), (b, "pending")]]
        browser = Browser(data, self.cache)
        self.assertEqual([f["index"] for f in browser.page(0, "Pending").rows], [1, 2])
        self.assertEqual([f["index"] for f in browser.page(0, "Completed").rows], [0])
        key = c["frame_id"]
        project = select_project(str(self.root), None)
        saved = project.save(key, "", choice="exclude", reason="repeat")
        with self.assertRaisesRegex(WorkspaceError, "Reopen"):
            browse(project)
        with self.assertRaisesRegex(WorkspaceError, "conflict"):
            project.save(key, "", choice="include", reason="retry")
        self.assertNotIn("frame_decisions", project.data)
        browser = Browser(self.workspace.open(), self.cache)
        self.assertEqual(browser.page(0, "Excluded").current["frame_id"], key)
        self.assertEqual(browser.page(0, "Included").total, 2)
        saved = saved.save(key, "", choice="reset", reason="context")
        self.assertFalse(Browser(saved.data, self.cache).page(0, "Excluded").rows)
        self.assertEqual([d["choice"] for d in history(saved.data, key)[0]], ["reset", "exclude"])
        saved.data["frame_decisions"] *= HISTORY
        entries, more = history(saved.data, key)
        self.assertTrue(more)
        self.assertEqual(len(entries), HISTORY)
        self.assertFalse(history(saved.data, key, HISTORY)[1])

    def test_page_matches_missing_corrupt_and_permission(self):
        first, second, third, fourth = self.extract(timestamps_ms=[0, 40, 120, 160])
        self.image(second).write_bytes(self.image(first).read_bytes())
        self.image(third).unlink()
        path = self.image(fourth)
        path.write_bytes(b"P3" + path.read_bytes()[2:])
        project = select_project(str(self.root), None)
        view = browse(project)
        self.assertEqual(view.page.current["groups"], {"Exact": [0, 1]})
        self.assertIn("exact-repeat", view.page.rows[1]["signals"])
        self.assertIsNotNone(view.bitmap)
        for index, problem in [(2, "missing"), (3, "unavailable")]:
            selected = browse(project, view.page, index=index)
            self.assertIsNone(selected.bitmap)
            self.assertIn(problem, selected.notice)
        project.data["snapshot"]["sources"][0]["authorization"]["status"] = "revoked"
        with patch.object(self.cache, "pixels", side_effect=AssertionError):
            denied = Browser(project.data, self.cache).resume()
            self.assertIn("permission", denied.notice)

    def test_video_without_frames(self):
        self.assertIn("extract", Browser(self.workspace.open(), self.cache).resume().notice)
        self.register(recording(durations=(80, 40, 40, 40)))
        frame, = self.extract(timestamps_ms=[0])
        project = select_project(str(self.root), None)
        self.assertEqual(browse(project, source=1).page.current["source_id"], self.key)
        saved = project.save(frame["frame_id"], "")
        self.assertEqual(browse(saved).page.source, 1)


class PreviewTests(TestCase):
    def test_rgb_is_top_down_bgr_with_padding(self):
        bitmap = Bitmap.from_rgb(1, 2, bytes(range(6)))
        self.assertEqual(bitmap.pixels, bytes([2, 1, 0, 0, 5, 4, 3, 0]))

    def test_fit_zoom_around_center_and_pan_clamps(self):
        view = Viewport(1920, 1080, 480, 320)
        self.assertEqual(view.original(0, 25), (0, 0))
        self.assertEqual(view.original(480, 295), (1920, 1080))
        view.zoom(2)
        self.assertEqual(view.original(240, 160), (960, 540))
        view.pan(10000, 10000)
        self.assertEqual(view.original(480, 320), (1920, 1080))
        view.pan(-10000, -10000)
        self.assertEqual(view.original(0, 0), (0, 0))
        view.zoom(view.fit)
        self.assertEqual(view.original(0, 25), (0, 0))
