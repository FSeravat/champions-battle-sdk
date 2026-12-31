"""Labeled synthetic RGB pairs, real cache files and durable reviewer choices."""

from unittest.mock import patch

from dataset_studio.adapters.frames import FrameCache
from dataset_studio.adapters.local import LocalStore
from dataset_studio.domain.project import WorkspaceError
from dataset_studio.services.catalog import FrameCatalog
from dataset_studio.services.provenance import record
from dataset_studio.services.selection import FrameSelection
from dataset_studio.services.workspace import Workspace
from test_extraction import ExtractionFixture


def digit(character):
    # A 3x5 zero and eight differ only at (10, 10), outside the 64x64 sample grid.
    rows = ["111", "101", {"0": "101", "8": "111"}[character], "101", "111"]
    image = bytearray(128 * 128 * 3)
    for y, line in enumerate(rows, 8):
        for x, value in enumerate(line, 9):
            if value == "1":
                i = 3 * (128 * y + x)
                image[i:i + 3] = b"\xff" * 3
    return bytes(image)


def stripes(blurred):
    row = [255 if (x // 4) % 2 else 0 for x in range(64)]
    if blurred:
        for _ in range(2):
            row = [sum(row[(x + i) % 64] for i in range(-3, 4)) // 7 for x in range(64)]
    return b"".join(bytes([value]) * 3 for value in row) * 64


class SelectionTests(ExtractionFixture):
    def populate(self, side, **images):
        project = self.workspace.open()
        frames = project["snapshot"]["frames"]
        with self.cache.session(10_000_000):
            for index, (key, pixels) in enumerate(images.items()):
                frame = dict(frame_id=key, sequence_id="sequence", stream=0, source_id=self.key,
                             width=side, height=side, time_ms=index * 40, index=index,
                             duplicate_group=None)
                with self.cache.publish(frame, [pixels], lambda: None):
                    frames.append(frame)
        self.workspace.save(project)

    def reopen(self):
        return FrameSelection(Workspace(LocalStore(self.root)), FrameCache(self.root))

    def test_one_character_change_at_zero_distance_and_nonadjacent_repeats(self):
        self.populate(128, zero=digit("0"), eight=digit("8"), again=digit("0"), last=digit("8"))
        before = self.workspace.open()
        report = self.reopen().review(self.key, max_distance=0)
        self.assertEqual(report["exact_groups"], [["zero", "again"], ["eight", "last"]])
        self.assertEqual(report["near_groups"], [
            dict(anchor="zero", matches=[dict(frame_id="eight", distance=0,
                                               changed_box=[8, 8, 16, 16])])])
        self.assertIn("review-pixel-change", report["frames"][1]["signals"])
        self.assertIn("exact-repeat", report["frames"][2]["signals"])
        self.assertTrue(all(f["included"] for f in report["frames"]))
        self.assertEqual([f["time_ms"] for f in report["frames"]], [0, 40, 80, 120])
        self.assertEqual(report, self.reopen().review(self.key, max_distance=0))
        self.assertEqual(self.workspace.open(), before)

    def test_blur_and_empty_signals_and_focus_boundary(self):
        self.populate(64, sharp=stripes(False), blurred=stripes(True), blank=bytes(64 * 64 * 3))
        sharp, blurred, blank = self.reopen().review(self.key)["frames"]
        self.assertNotIn("possible-blur", sharp["signals"])
        self.assertIn("possible-blur", blurred["signals"])
        self.assertGreater(sharp["sharpness"], blurred["sharpness"])
        self.assertEqual(blank["signals"], ["empty"])
        self.assertTrue(blank["included"])
        for delta, expected in [(0, False), (1, True)]:
            page = self.reopen().review(self.key, min_sharpness=sharp["sharpness"] + delta)
            self.assertEqual("possible-blur" in page["frames"][0]["signals"], expected)

    def test_inclusive_distance_no_chaining_and_page_bounds(self):
        self.populate(2, black=bytes(12), gray=bytes([4]) * 12, lighter=bytes([8]) * 12)
        selection = self.reopen()
        self.assertEqual(selection.review(self.key, max_distance=3)["near_groups"], [])
        report = selection.review(self.key, max_distance=4)
        self.assertEqual(report["settings"]["max_distance"], 4)
        self.assertEqual(report["near_groups"], [
            dict(anchor="black", matches=[dict(frame_id="gray", distance=4,
                                               changed_box=[0, 0, 2, 2])])])
        with patch.object(selection.images, "pixels", wraps=selection.images.pixels) as read:
            page = selection.review(self.key, offset=1, limit=1)
            self.assertEqual(page["next_offset"], 2)
            self.assertEqual(page["near_groups"], [])
            self.assertEqual(read.call_count, 1)
        self.assertEqual(selection.review(self.key, offset=3)["frames"], [])

    def test_decisions_survive_restart_reanalysis_and_undo(self):
        self.populate(128, zero=digit("0"), again=digit("0"))
        page = self.reopen().review(self.key)
        project_id, revision = page["project_id"], page["revision"]
        for choice, reason in [("exclude", "repeat"), ("include", "keep-context"), ("reset", "undo")]:
            result = self.reopen().decide(project_id, revision, "again", choice, reason)
            with self.assertRaisesRegex(WorkspaceError, "conflict"):
                self.reopen().decide(project_id, revision, "again", "include", "stale")
            revision = result["revision"]
            page = self.reopen().review(self.key, max_distance=12)
            self.assertEqual(page["exact_groups"], [["zero", "again"]])
            self.assertEqual(page["frames"][1]["included"], choice != "exclude")
            self.assertEqual(page["frames"][1]["override"], None if choice == "reset" else choice)
        catalog = FrameCatalog(self.workspace, self.cache)
        self.assertEqual([d["reason"] for d in catalog.inspect("again")["decisions"]],
                         ["repeat", "keep-context", "undo"])
        self.assertEqual(catalog.inspect("zero")["decisions"], [])
        for field, value in [("reason", "rewritten"), ("choice", "other"), ("frame_id", "missing")]:
            project = self.workspace.open()
            project["frame_decisions"][0][field] = value
            with self.assertRaises(WorkspaceError):
                self.workspace.save(project)
        project = self.workspace.open()
        del project["frame_decisions"]
        with self.assertRaises(WorkspaceError):
            self.workspace.save(project)

    def test_empty_invalid_and_revoked_access(self):
        selection = self.reopen()
        self.assertEqual(selection.review(self.key)["frames"], [])
        for args in (dict(max_distance=-1), dict(max_distance=256), dict(min_sharpness=True),
                     dict(min_sharpness=511), dict(limit=65), dict(limit=0), dict(offset=-1)):
            with self.subTest(args=args), self.assertRaises(WorkspaceError):
                selection.review(self.key, **args)
        frame, = self.extract(timestamps_ms=[0])
        project = self.workspace.open()
        snapshot = project["snapshot"]
        record(self.workspace, snapshot["project_id"], snapshot["revision"], self.key,
               status="revoked", reviewer="reviewer", evidence="evidence")
        with patch.object(selection.images, "pixels", side_effect=AssertionError("opened pixels")):
            with self.assertRaisesRegex(WorkspaceError, "permission"):
                selection.review(frame["source_id"])

    def test_review_uses_current_permission_and_exclusive_expiry(self):
        self.extract(timestamps_ms=[0])
        project = self.workspace.open()
        snapshot = project["snapshot"]
        with patch("dataset_studio.services.provenance.utc_day", return_value="2026-12-30") as day:
            record(self.workspace, snapshot["project_id"], snapshot["revision"], self.key,
                   status="granted", reviewer="reviewer", evidence="evidence",
                   scope=["retain"], expires="2026-12-31")
            selection = self.reopen()
            self.assertEqual(len(selection.review(self.key)["frames"]), 1)
            day.return_value = "2026-12-31"
            with patch.object(selection.images, "pixels", side_effect=AssertionError("opened pixels")):
                with self.assertRaisesRegex(WorkspaceError, "expiry"):
                    selection.review(self.key)

    def test_missing_and_corrupt_images(self):
        first, second = self.extract(timestamps_ms=[0, 40])
        self.image(first).unlink()
        self.image(second).write_bytes(b"truncated")
        report = self.reopen().review(self.key)
        self.assertEqual([f["signals"] for f in report["frames"]], [["missing"], ["unavailable"]])
        self.assertEqual(report["exact_groups"], [])
        self.extract(timestamps_ms=[0], job="restore")
        path = self.image(first)
        path.write_bytes(b"P3" + path.read_bytes()[2:])
        with self.assertRaisesRegex(WorkspaceError, "Invalid cached frame"):
            self.reopen().review(self.key)

    def test_size_limit_before_pixel_read(self):
        project = self.workspace.open()
        project["snapshot"]["frames"].append(
            dict(frame_id="oversize", sequence_id="sequence", source_id=self.key,
                 stream=0, index=0, time_ms=0, width=16385, height=1, duplicate_group=None))
        self.workspace.save(project)
        self.cache.root.mkdir()
        self.image(project["snapshot"]["frames"][0]).write_bytes(
            b"P6\n16385 1\n255\n" + bytes(16385 * 3))
        selection = self.reopen()
        with patch.object(selection.images, "pixels", side_effect=AssertionError("opened pixels")):
            with self.assertRaisesRegex(WorkspaceError, "dimensions"):
                selection.review(self.key)
