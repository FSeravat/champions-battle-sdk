"""Decoded boundaries, non-destructive crops and real annotation transactions."""

from pathlib import Path
import subprocess
import sys
from unittest import TestCase
from unittest.mock import patch

from dataset_studio.desktop.canvas import Canvas, corners
from dataset_studio.desktop.preview import Bitmap, Viewport
from dataset_studio.domain.project import OCR_HISTORY_LIMIT, WorkspaceError
from dataset_studio.services.annotations import regions, replay, save_region, save_transcription, verify
from dataset_studio.services.browser import Browser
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

    def transcribe(self, data, **changes):
        fields = dict(text=None, notes="", category_id="message", language="mul", layout_id="wide")
        return save_transcription(self.workspace, data, self.frame, data["progress"]["sample_id"],
                                  **dict(fields, **changes))

    def replay(self, data, action="undo"):
        return replay(self.workspace, data, self.frame, action=action)

    def test_review_filters_and_multiple_regions_never_replay_verification(self):
        data = save_region(self.workspace, self.data, self.frame, None, (0, 0, 2, 2))
        first = data["progress"]["sample_id"]
        with self.assertRaises(WorkspaceError):
            verify(self.workspace, data, self.frame, first)
        data = self.transcribe(data, text="", notes="empty")
        data = verify(self.workspace, data, self.frame, first)
        data = save_region(self.workspace, data, self.frame, None, (2, 0, 4, 2))
        second = data["progress"]["sample_id"]
        self.assertEqual(Browser(data, self.cache).page(0, "Pending").total, 2)
        data = self.transcribe(data, exclusion="uncertain")
        with self.assertRaises(WorkspaceError):
            verify(self.workspace, data, self.frame, second)
        self.assertEqual(Browser(data, self.cache).page(0, "Completed").total, 1)
        data = save_region(self.workspace, data, self.frame, first, (0, 1, 2, 2))
        self.assertEqual(Browser(data, self.cache).page(0, "Completed").total, 0)
        data = self.replay(self.workspace.open())
        a, b = data["snapshot"]["annotations"]
        self.assertEqual((a["review"], a["revision"], a["box"]), ("pending", 5, [0, 0, 2, 2]))
        self.assertEqual(b["reason"], "uncertain")
        data = self.replay(data)
        self.assertEqual(data["progress"]["sample_id"], second)
        self.assertEqual(data["snapshot"]["annotations"][1]["reason"], "untranscribed")
        data = self.replay(data, "redo")
        self.assertEqual(data["snapshot"]["annotations"][1]["reason"], "uncertain")
        data = self.replay(data, "redo")
        self.assertEqual(data["snapshot"]["annotations"][0]["review"], "pending")
        self.assertEqual([e["review"] for e in data["ocr_reviews"] if e["sample_id"] == first],
                         ["pending", "pending", "verified", "pending"])
        with self.assertRaisesRegex(WorkspaceError, "history"):
            self.workspace.save(dict(data, ocr_reviews=[]))

    def test_text_notes_failure_redo_invalidation_and_stable_deletion(self):
        data = save_region(self.workspace, self.data, self.frame, None, (0, 0, 2, 2))
        key = data["progress"]["sample_id"]
        data = self.replay(data)
        self.assertFalse(regions(data, self.frame))
        data = self.replay(data, "redo")
        self.assertEqual(data["progress"]["sample_id"], key)
        data = self.transcribe(data, text=" old ", notes="note")
        data = verify(self.workspace, data, self.frame, key)
        data = self.transcribe(data, text=" old ", notes="private")
        self.assertEqual(data["snapshot"]["annotations"][0]["review"], "verified")
        data = self.replay(data)
        self.assertEqual(data["snapshot"]["annotations"][0]["review"], "verified")
        self.assertEqual(data["ocr_notes"][key], "note")
        data = self.replay(data, "redo")
        data = self.transcribe(data, text=" new ")
        self.assertEqual(data["snapshot"]["annotations"][0]["review"], "pending")
        data = self.replay(data)
        row = data["snapshot"]["annotations"][0]
        self.assertEqual((row["payload"]["text"], row["review"]), (" old ", "pending"))
        self.assertEqual(data["ocr_notes"][key], "private")
        with patch("os.replace", side_effect=OSError), self.assertRaises(WorkspaceError):
            self.replay(data, "redo")
        self.assertEqual(data, self.workspace.open())
        data = self.replay(data, "redo")
        self.assertEqual(data["snapshot"]["annotations"][0]["payload"]["text"], " new ")
        data = self.replay(data)
        data = save_region(self.workspace, data, self.frame, key, None)
        with self.assertRaisesRegex(WorkspaceError, "No edits"):
            self.replay(data, "redo")
        data = self.replay(data)
        self.assertEqual(data["progress"]["sample_id"], key)
        self.assertEqual(data["snapshot"]["annotations"][0]["review"], "pending")

    def test_bounded_edits_survive_restart_and_are_scoped_to_frame(self):
        data = save_region(self.workspace, self.data, self.frame, None, (0, 0, 2, 2))
        for i in range(OCR_HISTORY_LIMIT + 1):
            data = self.transcribe(data, text=str(i))
        data = save_region(self.workspace, data, self.second["frame_id"], None, (2, 0, 4, 2))
        self.assertEqual(len(data["ocr_history"]["undo"]), OCR_HISTORY_LIMIT)
        data = self.replay(self.workspace.open())
        self.assertEqual(data["snapshot"]["annotations"][0]["payload"]["text"], str(OCR_HISTORY_LIMIT - 1))
        self.assertEqual(len(regions(data, self.second["frame_id"])), 1)

    def test_process_exit_before_replace_keeps_last_review_cursor_and_history(self):
        data = save_region(self.workspace, self.data, self.frame, None, (0, 0, 2, 2))
        data = self.transcribe(data, text="committed")
        saved = verify(self.workspace, data, self.frame, data["progress"]["sample_id"])
        script = """
import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from dataset_studio.adapters.local import LocalStore
from dataset_studio.services.workspace import Workspace
from dataset_studio.services.annotations import save_region
workspace = Workspace(LocalStore(Path(sys.argv[2])))
data = workspace.open()
os.replace = lambda *args: os._exit(42)
save_region(workspace, data, **data["progress"], box=None)
"""
        result = subprocess.run([sys.executable, "-I", "-B", "-c", script,
                                 Path(__file__).resolve().parents[1], self.root], timeout=15)
        self.assertEqual(result.returncode, 42)
        self.assertTrue((self.root / "project.studio.pending").exists())
        self.assertEqual(self.workspace.open(), saved)
        with self.assertRaisesRegex(WorkspaceError, "Interrupted"):
            self.replay(saved)

    def test_exact_drafts_and_private_notes_round_trip(self):
        data = save_region(self.workspace, self.data, self.frame, None, (0, 0, 2, 2))
        sample = data["progress"]["sample_id"]
        notes = "  確認\t\nملاحظة  "
        for revision, text in enumerate(("  e\u0301 é\t例 🦊\r\nمرحبا\nשָׁלוֹם  ", " \t ", "", None), 2):
            old = data["snapshot"]["annotations"][0]
            saved = self.transcribe(data, text=text, notes=notes)
            data = self.workspace.open()
            self.assertEqual(data, saved)
            self.assertEqual(data["ocr_notes"], {sample: notes})
            self.assertEqual(data["snapshot"]["annotations"], [
                dict(old, revision=revision, payload=dict(text=text), review="pending",
                     reason="untranscribed" if text is None else None, category_id="message",
                     language="mul", layout_id="wide")])
        self.assertNotIn(sample, self.transcribe(data)["ocr_notes"])

    def test_explicit_exclusions_stay_visible_until_resolved_or_deleted(self):
        data = save_region(self.workspace, self.data, self.frame, None, (0, 0, 2, 2))
        sample = data["progress"]["sample_id"]
        for reason, text in (("ambiguous", "e\u0301"), ("uncertain", "?? "), ("unreadable", None)):
            data = self.transcribe(data, text=text, notes="blur", exclusion=reason)
            row = self.workspace.open()["snapshot"]["annotations"][0]
            self.assertEqual((row["review"], row["reason"], row["payload"]["text"]),
                             ("excluded", reason, text))
            self.assertIn(sample, regions(data, self.frame))
        data = save_region(self.workspace, data, self.frame, sample, (0, 0, 3, 2))
        self.assertEqual(data["snapshot"]["annotations"][0]["review"], "excluded")
        data = self.transcribe(data, text="resolved")
        row = data["snapshot"]["annotations"][0]
        self.assertEqual((row["review"], row["reason"]), ("pending", None))
        deleted = save_region(self.workspace, data, self.frame, sample, None)
        with self.assertRaises(WorkspaceError):
            self.transcribe(dict(deleted, progress=data["progress"]), text="revive")

    def test_invalid_transcriptions_are_atomic(self):
        saved = save_region(self.workspace, self.data, self.frame, None, (0, 0, 2, 2))
        for changes in (dict(exclusion="deleted"), dict(exclusion=""), dict(text=42),
                        dict(notes=42), dict(language="ja"), dict(text="\ud800")):
            with self.subTest(changes=changes), self.assertRaises(WorkspaceError):
                self.transcribe(saved, **changes)
        self.assertEqual(self.workspace.open(), saved)
        self.transcribe(saved, text="current")
        with self.assertRaisesRegex(WorkspaceError, "conflict"):
            self.transcribe(saved, text="stale")
        self.assertEqual(self.workspace.open()["snapshot"]["annotations"][0]["payload"]["text"], "current")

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
