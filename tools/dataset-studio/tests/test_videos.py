"""Synthetic container headers and real local workspace transactions."""

import hashlib
import io
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from dataset_studio.adapters.headers import HeaderProbe
from dataset_studio.adapters.local import LocalMedia, LocalStore
from dataset_studio.domain.project import WorkspaceError
from dataset_studio.domain.video import VideoError
from dataset_studio.services.videos import Videos
from dataset_studio.services.workspace import Workspace

RIGHTS = dict(origin="synthetic", created="2026-01-01", retain_decision="test-retain",
              expires="never")


def box(name, payload):
    return struct.pack(">I4s", 8 + len(payload), name) + payload


def movie(codec=b"avc1", brand=b"isom", edits=b"", tables=b""):
    handler = box(b"hdlr", bytes(8) + b"vide")
    timing = box(b"mdhd", bytes(12) + struct.pack(">II", 12800, 32000))
    entry = box(codec, bytes(7) + b"\1" + bytes(16) + struct.pack(">HH", 128, 64))
    single = struct.pack(">II", 0, 1)
    desc = box(b"stbl", box(b"stsd", single + entry) + tables)
    local = box(b"dinf", box(b"dref", single + box(b"url ", bytes(3) + b"\1")))
    track = box(b"trak", edits + box(b"mdia", handler + timing + box(b"minf", local + desc)))
    audio = box(b"trak", box(b"mdia", box(b"hdlr", bytes(8) + b"soun")))
    return box(b"ftyp", brand) + box(b"mdat", b"data") + box(b"moov", audio + track)


def element(key, payload):
    return bytes.fromhex(key) + bytes([128 + len(payload)]) + payload


def mkv(codec=b"V_VP9"):
    header = element("1a45dfa3", element("4282", b"matroska"))
    info = element("1549a966", element("4489", struct.pack(">d", 2500)))
    dimensions = element("e0", element("b0", b"\x80") + element("ba", b"\x40"))
    track = element("ae", element("83", b"\1") + element("86", codec) + dimensions)
    segment = info + element("1654ae6b", track) + element("1f43b675", b"data")
    return header + element("18538067", segment)


def chunk(name, payload):
    return struct.pack("<4sI", name, len(payload)) + payload + bytes(len(payload) % 2)


def avi():
    header = chunk(b"strh", b"vidsMJPG" + bytes(12) + struct.pack("<IIII", 1, 30, 0, 75))
    fmt = chunk(b"strf", struct.pack("<IIII4s", 40, 128, 64, 1, b"MJPG"))
    tracks = chunk(b"LIST", b"hdrl" + chunk(b"LIST", b"strl" + header + fmt))
    return chunk(b"RIFF", b"AVI " + tracks + chunk(b"LIST", b"movidata"))


class HeaderTests(unittest.TestCase):
    def test_matrix(self):
        for container, codec, data, scale in (
            ("mp4", "h264", movie(), 12800),
            ("mp4", "hevc", movie(b"hev1"), 12800),
            ("mov", "h264", movie(brand=b"qt  "), 12800),
            ("mkv", "h264", mkv(b"V_MPEG4/ISO/AVC"), 1000),
            ("mkv", "hevc", mkv(b"V_MPEGH/ISO/HEVC"), 1000),
            ("mkv", "vp9", mkv(), 1000),
            ("avi", "mjpeg", avi(), 30),
        ):
            with self.subTest(container=container, codec=codec):
                result = HeaderProbe().probe(io.BytesIO(data), container)
                self.assertEqual(result, dict(container=container, codec=codec, duration_ms=2500,
                                              width=128, height=64, time_base=[1, scale],
                                              stream=int(container in ("mp4", "mov")),
                                              decoder="metadata_only"))
                for end in range(len(data)):
                    with self.assertRaises(VideoError):
                        HeaderProbe().probe(io.BytesIO(data[:end]), container)

    def test_unsupported_and_limits(self):
        for container, data, code in (
            ("mp4", movie(edits=box(b"edts", b"")), "unsupported"),
            ("mov", movie(b"hev1", b"qt  "), "unsupported"),
            ("mp4", movie().replace(b"url \0\0\0\1", b"url \0\0\0\0"), "unsupported"),
            ("mkv", mkv(b"V_VP8"), "unsupported"),
            ("mp4", box(b"free", b"") * 17000, "limit"),
            ("mp4", movie().replace(b"mdhd" + bytes(12) + b"\0\0\x32\0",
                                    b"mdhd" + bytes(16)), "corrupt"),
        ):
            with self.subTest(code=code), self.assertRaisesRegex(VideoError, code):
                HeaderProbe().probe(io.BytesIO(data), container)

    def test_seek_past_large_payload(self):
        # Virtual extended-size mdat. Any payload read or unbounded request fails.
        size = 5 * 1024**3
        prefix = movie()[:12] + struct.pack(">I4sQ", 1, b"mdat", size + 16)
        tail = movie()[24:]

        class Recording(io.BytesIO):
            count = 0

            def seek(self, pos, whence=0):
                if whence == 2:
                    return len(prefix) + size + len(tail)
                if pos >= len(prefix):
                    self_test.assertGreaterEqual(pos, len(prefix) + size)
                    pos -= size
                return super().seek(pos)

            def read(self, n=-1):
                self_test.assertGreater(n, 0)
                self.count += n
                return super().read(n)

        self_test = self
        stream = Recording(prefix + tail)
        self.assertEqual(HeaderProbe().probe(stream, "mp4")["duration_ms"], 2500)
        self.assertLess(stream.count, 1024)


class ImportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.media = self.root / "clips"
        self.media.mkdir()
        self.workspace = Workspace(LocalStore(self.root))
        self.empty = self.workspace.create("Test")
        self.videos = Videos(self.workspace, LocalMedia(self.media), HeaderProbe())
        (self.media / "a.mp4").write_bytes(movie())
        (self.media / "b.mkv").write_bytes(mkv())

    def test_expiry_day_blocks_registration_and_relocation(self):
        with patch("dataset_studio.services.videos.utc_day", return_value="2026-12-31"):
            with self.assertRaisesRegex(WorkspaceError, "expiry"):
                self.videos.register(["a.mp4"], **dict(RIGHTS, expires="2026-12-31"))
            project, results = self.videos.register(["a.mp4"], **dict(RIGHTS, expires="2027-01-01"))
        with patch("dataset_studio.services.provenance.utc_day", return_value="2027-01-01"):
            with self.assertRaisesRegex(WorkspaceError, "expiry"):
                self.videos.relocate(results[0]["source_id"], "a.mp4")
        self.assertEqual(project, self.workspace.open())

    def test_mixed_batch_and_reopen(self):
        (self.media / "copy.mp4").write_bytes(movie())
        (self.media / "other.mp4").write_bytes(movie(b"mp4v"))
        (self.media / "broken.avi").write_bytes(b"broken")
        paths = ["missing.mp4", "a.mp4", "other.mp4", "../a.mp4", "broken.avi",
                 "copy.mp4", "https://example.org", "b.mkv"]
        project, results = self.videos.register(paths, **RIGHTS)
        self.assertEqual([item["status"] for item in results],
                         ["missing", "imported", "unsupported", "unsafe", "corrupt",
                          "duplicate", "unsafe", "imported"])
        self.assertNotIn("a.mp4", str(results))
        key = results[1]["source_id"]
        self.assertEqual(results[5]["source_id"], key)
        self.assertEqual(project, self.workspace.open())
        self.assertEqual(project["paths"], {key: "a.mp4", results[-1]["source_id"]: "b.mkv"})
        self.assertEqual(set(project["paths"]), set(project["videos"]))
        self.assertEqual(project["videos"][key], results[1]["video"])
        self.assertEqual(project["snapshot"]["revision"], 2)
        self.assertEqual(project["snapshot"]["sources"][0]["sha256"],
                         hashlib.sha256(movie()).hexdigest())
        self.assertEqual(self.videos.register(paths[:2], **RIGHTS)[0], project)
        project["videos"][key]["time_base"][1] = 0
        with self.assertRaises(WorkspaceError):
            self.workspace.save(project)

    def test_probe_only_and_failure(self):
        with patch("hashlib.file_digest", side_effect=AssertionError):
            project, results = self.videos.inspect(["a.mp4"])
            self.assertEqual(results[0]["status"], "probed")
            self.assertEqual(project, self.empty)
            with self.assertRaises(WorkspaceError):
                self.videos.register(["a.mp4"], **dict(RIGHTS, expires="2000-01-01"))
        with patch.object(self.workspace.store, "write", side_effect=OSError):
            with self.assertRaises(WorkspaceError):
                self.videos.register(["a.mp4", "b.mkv"], **RIGHTS)
        self.assertEqual(self.workspace.open(), self.empty)

    def test_relocation_and_replacement(self):
        saved, results = self.videos.register(["a.mp4"], **RIGHTS)
        key = results[0]["source_id"]
        (self.media / "a.mp4").rename(self.media / "new.mp4")
        (self.media / "a.mp4").write_bytes(movie(b"hev1"))
        with self.assertRaisesRegex(WorkspaceError, "changed"):
            self.videos.relocate(key, "a.mp4")
        project, results = self.videos.register(["a.mp4"], **RIGHTS)
        self.assertEqual(results[0]["status"], "changed")
        self.assertEqual(project, saved)
        moved = self.videos.relocate(key, "new.mp4")
        self.assertEqual(moved["paths"], {key: "new.mp4"})
        self.assertEqual(self.workspace.open()["snapshot"]["sources"], saved["snapshot"]["sources"])
