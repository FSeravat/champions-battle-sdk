"""Optional FCT-277 Windows experiment. Only generated inputs, no SDK imports."""

import re
import sqlite3
import subprocess
import tempfile
from contextlib import closing
from pathlib import Path

import cv2
import imageio_ffmpeg
import pytest
from jsonschema import Draft202012Validator, ValidationError
from PySide6.QtCore import Qt, QTimer, qVersion
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QApplication, QLabel
from referencing import Registry, Resource
from referencing.exceptions import Unresolvable


FFMPEG = Path(imageio_ffmpeg.__file__).parent / "binaries/ffmpeg-win-x86_64-v7.1.exe"


@pytest.fixture
def scratch():
    # pytest retains tmp_path across runs. Remove even synthetic media on teardown.
    with tempfile.TemporaryDirectory() as directory:
        yield Path(directory)


def test_windows_widget():
    app = QApplication(["probe", "-platform", "windows"])
    assert app.platformName() == "windows"
    image = QImage(64, 64, QImage.Format_RGB32)
    image.fill(Qt.red)
    label = QLabel()
    label.setAttribute(Qt.WA_DontShowOnScreen)
    label.setPixmap(QPixmap.fromImage(image))
    label.show()
    QTimer.singleShot(10, app.quit)
    assert app.exec() == 0
    assert label.grab().toImage().pixelColor(32, 32) == Qt.red
    print("Qt", qVersion(), app.platformName())
    label.close()


def test_reopen(scratch):
    db = scratch / "probe.sqlite"
    with closing(sqlite3.connect(db)) as con:
        con.execute("CREATE TABLE samples (id INTEGER PRIMARY KEY, label TEXT)")
        with con:
            con.execute("INSERT INTO samples VALUES (1, ' A ')")
        with pytest.raises(sqlite3.IntegrityError), con:
            con.execute("INSERT INTO samples VALUES (2, 'discard')")
            con.execute("INSERT INTO samples VALUES (1, 'duplicate')")
    with closing(sqlite3.connect(db)) as con:
        assert con.execute("SELECT * FROM samples").fetchall() == [(1, " A ")]
        assert con.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        print("SQLite", sqlite3.sqlite_version)


def test_local_schema():
    key = "urn:probe:time"
    resource = Resource.from_contents({
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "integer", "minimum": 0,
    })
    schema = {"type": "object", "required": ["ms"], "properties": {"ms": {"$ref": key}}}
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, registry=Registry().with_resource(key, resource))
    validator.validate({"ms": 0})
    for invalid in ({}, {"ms": -1}, {"ms": "0"}):
        with pytest.raises(ValidationError):
            validator.validate(invalid)
    with pytest.raises(Unresolvable):
        Draft202012Validator(schema, registry=Registry()).validate({"ms": 0})


@pytest.mark.parametrize("extension,encoder,disable_edits", [
    ("mp4", "libx264", True), ("mp4", "libx265", True), ("mov", "libx264", True),
    ("mp4", "libx264", False), ("mov", "libx264", False),
    ("mkv", "libx264", False), ("mkv", "libx265", False), ("mkv", "libvpx-vp9", False),
    ("avi", "mjpeg", False), ("webm", "libvpx", False),
])
def test_stream(scratch, extension, encoder, disable_edits):
    clip = scratch / f"sample.{extension}"
    subprocess.run([
        FFMPEG, "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
        "testsrc2=size=64x64:rate=25", "-vf", "setpts=N*(N+1)/2",
        "-frames:v", "3", "-fps_mode", "passthrough", "-c:v", encoder, "-threads", "1",
        *(["-use_editlist", "0"] if disable_edits else []), clip,
    ], check=True, timeout=30, capture_output=True)

    # Keep stderr separate so diagnostics cannot fill a second pipe.
    with (scratch / "log").open("w+b") as log:
        with subprocess.Popen([
            FFMPEG, "-nostdin", "-xerror", "-protocol_whitelist", "file", "-threads", "1",
            "-i", clip, "-map", "0:v:0", "-vf", "showinfo", "-fps_mode", "passthrough",
            "-pix_fmt", "bgr24", "-f", "rawvideo", "pipe:1",
        ], stdout=subprocess.PIPE, stderr=log) as process:
            size = 64 * 64 * 3
            count = 0
            while pixels := process.stdout.read(size):
                assert len(pixels) == size
                count += 1
            assert process.wait(timeout=30) == 0
        log.seek(0)
        times = [float(t) * 1000 for t in re.findall(rb"pts_time:\s*(\S+)", log.read())]
    assert len(times) == count > 0
    elapsed = [t - times[0] for t in times]

    capture = cv2.VideoCapture(str(clip), cv2.CAP_FFMPEG)
    try:
        assert capture.getBackendName() == "FFMPEG"
        positions = []
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            assert frame.shape == (64, 64, 3)
            assert cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).shape == (64, 64)
            positions.append(capture.get(cv2.CAP_PROP_POS_MSEC))
    finally:
        capture.release()
    print(clip.name, encoder, "no edits" if disable_edits else "default",
          "FFmpeg elapsed ms", elapsed, "OpenCV ms", positions)
    if extension in ("mov", "mp4") and not disable_edits and elapsed == positions == [0, 40]:
        pytest.xfail("Default muxing: both paths returned only two frames")
    assert elapsed == pytest.approx([0, 40, 120])
    if (extension, encoder) == ("mkv", "libx264") and positions == [0, -(2**63), -(2**63)]:
        pytest.xfail("OpenCV returned missing timestamps for frames 2 and 3")
    assert positions == pytest.approx(elapsed)


def test_invalid(scratch):
    clip = scratch / "invalid.mp4"
    clip.write_bytes(b"invalid")
    result = subprocess.run([
        FFMPEG, "-nostdin", "-protocol_whitelist", "file", "-i", clip,
        "-f", "rawvideo", "pipe:1",
    ], capture_output=True, timeout=30)
    assert result.returncode != 0 and not result.stdout
    capture = cv2.VideoCapture(str(clip), cv2.CAP_FFMPEG)
    try:
        assert not capture.isOpened()
    finally:
        capture.release()
