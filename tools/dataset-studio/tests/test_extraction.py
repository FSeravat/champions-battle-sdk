"""Synthetic QuickTime timing, streaming and durable checkpoint tests."""

from pathlib import Path
import shutil
import struct
import tempfile
import unittest
from unittest.mock import patch

from dataset_studio.adapters.frames import FrameCache
from dataset_studio.adapters.local import LocalMedia, LocalStore
from dataset_studio.adapters.raw_mov import RawMov
from dataset_studio.domain.project import WorkspaceError
from dataset_studio.domain.video import VideoError
from dataset_studio.services.extraction import Extraction
from dataset_studio.services.provenance import record
from dataset_studio.services.videos import Videos
from dataset_studio.services.workspace import Workspace
from test_videos import RIGHTS, box, movie


def words(*numbers):
    return struct.pack(f">{len(numbers)}I", *numbers)


PIXELS = [bytes(range(start, start + 24)) for start in (0, 24, 48, 72)]
HEADER = b"P6\n4 2\n255\n"


def recording(durations=(40, 80, 40, 40), scale=1000, offset=20):
    # 4 by 2, one contiguous chunk, independent times 0, 40, 120, 160 ms.
    entry = bytes(7) + b"\1" + bytes(16) + struct.pack(">HH", 4, 2) + bytes(12)
    entry += b"\0\1" + bytes(32) + b"\0\x18\xff\xff"
    table = box(b"stsd", words(0, 1) + box(b"raw ", entry))
    table += box(b"stts", words(0, 4) + b"".join(words(1, d) for d in durations))
    table += box(b"stsc", words(0, 1, 1, 4, 1))
    table += box(b"stsz", words(0, 24, 4))
    table += box(b"co64", words(0, 1, 0, offset))
    local = box(b"dinf", box(b"dref", words(0, 1) + box(b"url ", words(1))))
    timing = box(b"mdhd", words(0, 0, 0, scale, sum(durations)))
    media = timing + box(b"hdlr", bytes(8) + b"vide") + box(b"minf", local + box(b"stbl", table))
    return (box(b"ftyp", b"qt  ") + box(b"mdat", b"".join(PIXELS))
            + box(b"moov", box(b"trak", box(b"mdia", media))))


class ExtractionFixture(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.workspace = Workspace(LocalStore(self.root))
        self.workspace.create("review")
        self.clips = self.root / "media"
        self.clips.mkdir()
        self.media = LocalMedia(self.clips)
        self.cache = FrameCache(self.root)
        self.decoder = RawMov()
        self.worker = Extraction(self.workspace, self.media, self.decoder, self.cache)
        self.register(recording())

    def register(self, data):
        self.clip = self.clips / f"private{len(list(self.clips.iterdir()))}.mov"
        self.clip.write_bytes(data)
        _, results = Videos(self.workspace, self.media, self.decoder).register([self.clip.name], **RIGHTS)
        self.key = results[0]["source_id"]

    def extract(self, job="sample", quota=1000, expected="completed", **options):
        project, result = self.worker.run(self.key, job, quota=quota, **options)
        self.assertEqual(result["status"], expected, result)
        self.assertEqual(project, self.workspace.open())
        self.assertEqual(project["jobs"][job]["status"], expected)
        self.assertNotIn("private", str(result))
        self.assertFalse((self.cache.root / "frame.pending").exists())
        return project["snapshot"]["frames"]

    def image(self, frame):
        return self.cache.root / ("image-" + frame["frame_id"] + ".ppm")


class ExtractionTests(ExtractionFixture):
    def test_nearest_ties_vfr_pixels_and_overlapping_jobs(self):
        frames = self.extract(timestamps_ms=[199, 20, 80, 79, 80])
        self.assertEqual([(f["index"], f["time_ms"]) for f in frames], [(0, 0), (1, 40), (3, 160)])
        all_frames = self.extract("interval", interval_ms=40)
        self.assertEqual(all_frames[:3], frames)
        self.assertEqual(all_frames[-1]["time_ms"], 120)
        self.assertEqual(len({f["sequence_id"] for f in all_frames}), 1)
        for frame in all_frames:
            self.assertEqual((frame["width"], frame["height"]), (4, 2))
            self.assertEqual(self.image(frame).read_bytes(), HEADER + PIXELS[frame["index"]])
        self.assertEqual(self.extract("dense", interval_ms=1), all_frames)

    def test_compare_before_rounding_and_final_zero_duration(self):
        self.register(recording((3, 9, 8, 0), scale=2000))
        frames = self.extract(timestamps_ms=[1, 10])
        self.assertEqual([(f["index"], f["time_ms"]) for f in frames], [(1, 2), (3, 10)])
        self.assertEqual(self.extract("outside", expected="failed", timestamps_ms=[11]), frames)

    def test_bad_requests(self):
        for options in ({}, dict(interval_ms=0), dict(interval_ms=True), dict(timestamps_ms=[]),
                        dict(timestamps_ms=[-1]), dict(timestamps_ms=[0] * 4097),
                        dict(interval_ms=1, timestamps_ms=[1])):
            with self.assertRaises(WorkspaceError):
                self.worker.run(self.key, "test", quota=100, **options)
        self.assertFalse(self.workspace.open()["jobs"])

    def test_cancel_and_resume_in_new_session(self):
        events = []
        first = self.extract(interval_ms=40, progress=events.append, expected="cancelled",
                             cancelled=lambda: events and events[-1]["phase"] == "extract")
        self.assertEqual(len(first), 1)
        self.assertEqual(events[0]["phase"], "verify")
        self.assertEqual(events[-1]["next_index"], 1)
        self.worker = Extraction(Workspace(LocalStore(self.root)), self.media, RawMov(),
                                 FrameCache(self.root))
        with self.assertRaisesRegex(WorkspaceError, "settings"):
            self.extract(interval_ms=41)
        resumed = self.extract(interval_ms=40)
        self.assertEqual(len(resumed), 4)
        self.assertEqual(resumed[0], first[0])
        self.assertEqual(self.extract(interval_ms=40), resumed)
        self.assertEqual(len(list(self.cache.root.glob("*.ppm"))), 4)

    def test_quota_disk_and_restart(self):
        size = len(HEADER) + 24
        with patch.object(shutil, "disk_usage") as usage:
            usage.return_value.free = size
            self.assertEqual(self.extract(interval_ms=40, expected="failed"), [])
        frames = self.extract(interval_ms=40, quota=size, expected="failed")
        self.assertEqual(len(frames), 1)
        self.assertEqual(list(self.cache.root.glob("*.ppm")), [self.image(frames[0])])
        self.assertEqual(len(self.extract(interval_ms=40, quota=4 * size)), 4)

    def test_corrupt_tables_and_truncation(self):
        for i, data in enumerate([recording(offset=21), recording((40, 0, 80, 40)),
                                  recording().replace(b"stts", b"free")]):
            self.register(data)
            self.assertEqual(self.extract(f"bad{i}", interval_ms=30, expected="failed"), [])
        self.clip.write_bytes(self.clip.read_bytes()[:-2])
        self.assertEqual(self.extract("truncated", interval_ms=30, expected="failed"), [])

    def test_changed_during_read(self):
        def change(picture):
            self.clip.write_bytes(b"changed")
            yield PIXELS[picture.index]
        with patch.object(self.decoder, "rgb", change):
            self.assertEqual(self.extract(interval_ms=30, expected="failed"), [])
        self.assertFalse(list(self.cache.root.glob("*.ppm")))

    def test_partial_write_and_cache_repair(self):
        def broken(picture):
            yield PIXELS[picture.index][:10]
            raise VideoError("corrupt")
        with patch.object(self.decoder, "rgb", broken):
            self.assertEqual(self.extract(timestamps_ms=[120], expected="failed"), [])
        self.assertFalse(list(self.cache.root.glob("*.ppm")))
        (self.cache.root / "frame.pending").write_bytes(b"interrupted")
        frames = self.extract(timestamps_ms=[120])
        path = self.image(frames[0])
        path.write_bytes(b"damaged")
        self.extract(timestamps_ms=[120], expected="failed")
        path.unlink()
        self.assertEqual(self.extract(timestamps_ms=[120]), frames)
        self.assertEqual(path.read_bytes(), HEADER + PIXELS[2])

    def test_failed_commit_and_process_loss_after_rename(self):
        save = self.workspace.save

        def fail_on_frame(project):
            if project["snapshot"]["frames"]:
                raise WorkspaceError("Failed checkpoint")
            return save(project)

        def stop_on_frame(project):
            if project["snapshot"]["frames"]:
                raise SystemExit
            return save(project)

        with patch.object(self.workspace, "save", fail_on_frame):
            self.assertEqual(self.extract(interval_ms=100, expected="failed"), [])
        self.assertFalse(list(self.cache.root.glob("*.ppm")))
        with patch.object(self.workspace, "save", stop_on_frame):
            with self.assertRaises(SystemExit):
                self.extract(interval_ms=100)
        self.assertEqual(self.workspace.open()["jobs"]["sample"]["status"], "interrupted")
        self.assertEqual(len(list(self.cache.root.glob("*.ppm"))), 1)
        self.assertEqual(len(self.extract(interval_ms=100)), 2)
        self.assertEqual(len(list(self.cache.root.glob("*.ppm"))), 2)

    def test_cancel_during_write_and_resume(self):
        cancelled = False

        def partial(picture):
            nonlocal cancelled
            yield PIXELS[picture.index][:10]
            cancelled = True
            yield PIXELS[picture.index][10:]

        with patch.object(self.decoder, "rgb", partial):
            self.assertEqual(self.extract(interval_ms=100, expected="cancelled",
                                          cancelled=lambda: cancelled), [])
        self.assertFalse(list(self.cache.root.glob("*.ppm")))
        self.assertEqual(len(self.extract(interval_ms=100)), 2)

    def test_read_only_selected_pixels_and_no_payload_prefetch(self):
        with patch.object(self.decoder, "rgb", wraps=self.decoder.rgb) as read:
            self.extract(timestamps_ms=[159, 160, 161])
            self.assertEqual([call.args[0].index for call in read.call_args_list], [3])

    def test_decoder_change_blocks_replay(self):
        self.extract(interval_ms=40)
        with patch.object(self.decoder, "identity", "changed"):
            with self.assertRaisesRegex(WorkspaceError, "settings"):
                self.extract(interval_ms=40)

    def test_recheck_authorization_and_digest(self):
        self.extract(interval_ms=20, expected="cancelled", cancelled=lambda: True)
        self.clip.write_bytes(movie())
        self.assertEqual(self.extract(interval_ms=20, expected="failed"), [])
        snapshot = self.workspace.open()["snapshot"]
        record(self.workspace, snapshot["project_id"], snapshot["revision"], self.key,
               status="revoked", reviewer="test", evidence="withdrawal")
        with self.assertRaisesRegex(WorkspaceError, "permission"):
            self.extract(interval_ms=20)

    def test_reviewed_sequence_group_spans_sources(self):
        for offset in (0, 1):
            if offset:
                self.register(recording(durations=(40, 40, 80, 40)))
            snapshot = self.workspace.open()["snapshot"]
            record(self.workspace, snapshot["project_id"], snapshot["revision"], self.key,
                   status="granted", reviewer="test", evidence="test-record", scope=["retain"],
                   expires="never", sequence_id="same-session")
            frames = self.extract(job=f"job-{offset}", interval_ms=200)
        self.assertEqual(len({frame["source_id"] for frame in frames}), 2)
        self.assertEqual({frame["sequence_id"] for frame in frames}, {"same-session"})
