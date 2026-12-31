"""Decoded boundaries, non-destructive crops and real annotation transactions."""

from unittest import TestCase

from dataset_studio.desktop.canvas import Canvas, corners
from dataset_studio.desktop.preview import Bitmap, Viewport
from dataset_studio.domain.project import WorkspaceError
from dataset_studio.services.annotations import regions, save_region
from dataset_studio.services.provenance import record
from test_extraction import ExtractionFixture


class GeometryTests(TestCase):
    def test_same_original_crop_at_fit_actual_zoom_and_pan(self):
        rgb = bytes(range(135))
        bitmap = Bitmap.from_rgb(9, 5, rgb)
        view = Viewport(9, 5, 6, 6)
        canvas = Canvas(view, {})
        self.assertFalse(canvas.begin(0, 0))  # letterbox
        for scale in (view.fit, 1, 2):
            view.zoom(scale)
            view.pan(100, 100)
            self.assertTrue(canvas.begin(*view.display(9, 5)))
            key, box = canvas.finish(*view.display(6, 2))
            self.assertIsNone(key)
            self.assertEqual(box, (6, 2, 9, 5))
            crop = bitmap.crop(box)
            expected = Bitmap.from_rgb(3, 3, rgb[72:81] + rgb[99:108] + rgb[126:135])
            self.assertEqual(crop.pixels, expected.pixels)
        self.assertEqual(bitmap.pixels, Bitmap.from_rgb(9, 5, rgb).pixels)
        self.assertEqual(bitmap.crop((8, 4, 9, 5)).pixels, bytes([134, 133, 132, 0]))

    def test_translation_and_resize_clamp_without_moving_other_boxes(self):
        view = Viewport(100, 80, 100, 80)
        boxes = {"a": (10, 10, 60, 40), "b": (20, 20, 40, 35)}
        canvas = Canvas(view, boxes)
        canvas.begin(30, 25)
        self.assertEqual(canvas.finish(-100, 200), ("b", (0, 65, 20, 80)))
        canvas.cycle()
        self.assertEqual(canvas.selected, "a")
        for i, point in enumerate(corners(boxes["a"])):
            canvas.begin(*point)
            key, box = canvas.finish(200 if i % 2 == 0 else -1, 200 if i < 2 else -1)
            self.assertEqual(key, "a")
            self.assertEqual((box[2] - box[0], box[3] - box[1]), (1, 1))
        self.assertEqual(boxes["b"], (20, 20, 40, 35))
        self.assertEqual(boxes["a"], (10, 10, 60, 40))
        canvas.drawing = True
        canvas.begin(30, 25)
        self.assertEqual(canvas.finish(500, 500), (None, (30, 25, 100, 80)))
        canvas.begin(0, 0)
        self.assertIsNone(canvas.finish(0, 40))

    def test_invalid_crops(self):
        image = Bitmap.empty(4, 2)
        for box in ([], None, [0, 1, 2], [0, 0, 1, 1, 1], [False, 0, 1, 1],
                    [0, 0, 1.0, 1], [-1, 0, 1, 1], [0, 0, 5, 1], [0, 1, 1, 3],
                    [2, 0, 1, 2], [0, 1, 1, 1], [0, 0, 0, 1]):
            with self.subTest(box=box), self.assertRaises(WorkspaceError):
                image.crop(box)


class RegionTests(ExtractionFixture):
    def setUp(self):
        super().setUp()
        self.first, self.second = self.extract(timestamps_ms=[0, 40])
        self.frame = self.first["frame_id"]
        data = self.workspace.open()
        snapshot = data["snapshot"]
        with self.assertRaisesRegex(WorkspaceError, "permission"):
            save_region(self.workspace, data, self.frame, None, (0, 0, 4, 2))
        self.data = record(self.workspace, snapshot["project_id"], snapshot["revision"], self.key,
                           status="granted", reviewer="test", evidence="synthetic", expires="never",
                           scope=["capture", "retain", "annotate"])

    def test_create_move_delete_and_reopen(self):
        before = self.image(self.first).read_bytes()
        a = save_region(self.workspace, self.data, self.frame, None, (0, 0, 2, 2))
        first = a["progress"]["sample_id"]
        self.assertEqual(self.data["snapshot"]["annotations"], [])
        row = a["snapshot"]["annotations"][0]
        row.update(payload=dict(text=" exact "), reason=None, revision=2)
        pending = self.workspace.save(a)
        row = pending["snapshot"]["annotations"][0]
        row.update(review="verified", revision=3)
        verified = self.workspace.save(pending)
        b = save_region(self.workspace, verified, self.frame, None, (1, 0, 4, 1))
        second = b["progress"]["sample_id"]
        self.assertNotEqual(first, second)
        moved = save_region(self.workspace, b, self.frame, first, (1, 0, 3, 2))
        changed, untouched = moved["snapshot"]["annotations"]
        self.assertEqual(changed, dict(row, box=[1, 0, 3, 2], revision=4, review="pending"))
        self.assertEqual(untouched, b["snapshot"]["annotations"][1])
        saved = save_region(self.workspace, moved, self.frame, second, None)
        self.assertEqual(saved, self.workspace.open())
        self.assertIsNone(saved["progress"]["sample_id"])
        self.assertEqual(regions(saved, self.frame), {first: (1, 0, 3, 2)})
        self.assertEqual(saved["snapshot"]["annotations"][1],
                         dict(untouched, revision=2, review="excluded", reason="deleted"))
        self.assertEqual(before, self.image(self.first).read_bytes())
        with self.assertRaises(WorkspaceError):
            save_region(self.workspace, saved, self.frame, second, (0, 0, 4, 2))

    def test_reject_wrong_frame_conflict_and_invalid_box_without_writes(self):
        saved = save_region(self.workspace, self.data, self.frame, None, (0, 0, 4, 2))
        key = saved["progress"]["sample_id"]
        with self.assertRaises(WorkspaceError):
            save_region(self.workspace, saved, self.second["frame_id"], key, None)
        with self.assertRaisesRegex(WorkspaceError, "conflict"):
            save_region(self.workspace, self.data, self.frame, None, (0, 0, 1, 1))
        for box in ([0, 1, 1, 1], [0, 0, 5, 2], [-1, 0, 2, 1], [0, 0, True, 2]):
            with self.assertRaises(WorkspaceError):
                save_region(self.workspace, saved, self.frame, key, box)
        self.assertEqual(self.workspace.open(), saved)
