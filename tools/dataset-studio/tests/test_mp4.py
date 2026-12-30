"""Offline MP4 timing and subprocess boundary tests. No executable is required."""

import io
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from dataset_studio.adapters.ffmpeg import FFmpeg, run
from dataset_studio.adapters.headers import HeaderProbe
from dataset_studio.adapters.mp4 import Mp4Timeline
from dataset_studio.domain.project import WorkspaceError
from dataset_studio.domain.video import VideoError
from dataset_studio.services.extraction import Cancelled
from test_videos import box, movie


def timeline(offsets=None, delta=8000):
    tables = box(b"stsz", struct.pack(">III", 0, 1, 4))
    tables += box(b"stts", struct.pack(">IIII", 0, 1, 4, delta))
    if offsets is not None:
        entries = b"".join(struct.pack(">Ii", 1, offset) for offset in offsets)
        tables += box(b"ctts", struct.pack(">II", 1 << 24, len(offsets)) + entries)
    stream = io.BytesIO(movie(tables=tables))
    return Mp4Timeline(stream, HeaderProbe().probe(stream, "mp4"))


class TimingTests(unittest.TestCase):
    def test_normalize_composition_in_presentation_order(self):
        track = timeline([4000, 12000, -4000, 4000])
        frames = list(track.pictures(lambda: None))
        self.assertEqual(track.origin, 4000)
        self.assertEqual([(f.index, f.ticks) for f in frames],
                         [(0, 0), (1, 8000), (2, 16000), (3, 24000)])

    def test_without_composition_table(self):
        self.assertEqual([p.ticks for p in timeline().pictures(lambda: None)],
                         [0, 8000, 16000, 24000])

    def test_incomplete_ambiguous_and_inconsistent_timing(self):
        for track in (timeline([0]), timeline([0] * 5), timeline([0, 0, 0, -8000]),
                      timeline(delta=7999)):
            with self.assertRaises(VideoError):
                next(track.pictures(lambda: None))


class DecoderTests(unittest.TestCase):
    def test_missing_or_wrong_binary_never_runs(self):
        with tempfile.TemporaryDirectory() as tmp, patch("subprocess.Popen") as start:
            path = Path(tmp) / "private.exe"
            for content in [None, b"unapproved"]:
                if content:
                    path.write_bytes(content)
                with self.assertRaisesRegex(WorkspaceError, "verified external"):
                    FFmpeg(path)._verify(lambda: None)
            start.assert_not_called()

    def test_cancel_during_decode_kills_and_drains(self):
        with patch("subprocess.Popen") as start:
            process = start.return_value.__enter__.return_value
            process.communicate.side_effect = [subprocess.TimeoutExpired("decode", 0.1),
                                               (b"", None)]
            process.poll.return_value = None
            calls = iter([False, True])

            def cancel():
                if next(calls):
                    raise Cancelled

            with self.assertRaises(Cancelled):
                run(Path("test.exe"), [], cancel, io.BytesIO())
            process.kill.assert_called_once()
            self.assertEqual(process.communicate.call_count, 2)

    def test_restrict_input_and_reject_partial_or_resized_pixels(self):
        decoder = FFmpeg(Path(__file__).resolve())
        decoder.stamp = decoder.executable.stat()
        decoder.timeline = timeline()
        decoder.scale = decoder.timeline.scale
        decoder.stream = io.BytesIO()
        decoder.check_cancel = lambda: None
        decoder.video = dict(width=4, height=2, codec="hevc", stream=1)
        picture = next(decoder.timeline.pictures(lambda: None))
        for output in [b"", b"P6\n4 2\n255\nshort", b"P6\n2 4\n255\n" + bytes(24)]:
            with patch("dataset_studio.adapters.ffmpeg.run", return_value=output) as invoke:
                with self.assertRaisesRegex(WorkspaceError, "integrity"):
                    list(decoder.rgb(picture))
                args = invoke.call_args.args[1]
                self.assertIs(invoke.call_args.args[3], decoder.stream)
                for option, value in [("-protocol_whitelist", "fd"), ("-enable_drefs", "0"),
                                      ("-i", "fd:"), ("-map", "0:1"), ("-frames:v", "1")]:
                    self.assertEqual(args[args.index(option) + 1], value)
