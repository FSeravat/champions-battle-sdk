"""One seekable, inherited MP4 handle in and one bounded RGB picture out."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

from dataset_studio.adapters.headers import check
from dataset_studio.adapters.local import directory, plain_file
from dataset_studio.adapters.mp4 import Mp4Timeline
from dataset_studio.domain.project import WorkspaceError, require

LOCK = Path(__file__).resolve().parents[2] / "dependencies.lock.json"
CONFIG_SHA256 = "df7f1233a38e9bb70a77ab7d4b38e27c4eaea073ac04147471810442a99ff44c"
SETUP = "Supply the verified external Windows x64 FFmpeg executable on a trusted local disk."
DECODE = "Could not decode the requested MP4 picture. Check timing, codec and file integrity."


def run(executable, options, check_cancel, stream=None, timeout=10):
    # No inherited FFREPORT, proxy configuration, shell, PATH lookup or media name.
    try:
        with subprocess.Popen(
            [str(executable), "-nostdin", *options], cwd=executable.parent,
            stdin=stream if stream is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP,
            env={"SystemRoot": os.environ["SystemRoot"]},
        ) as process:
            deadline = time.monotonic() + timeout
            try:
                while True:
                    check_cancel()
                    require(time.monotonic() < deadline, "Decoder timed out. Check the file and retry.")
                    try:
                        output, _ = process.communicate(timeout=0.1)
                        require(process.returncode == 0, SETUP if stream is None else DECODE)
                        return output
                    except subprocess.TimeoutExpired:
                        continue
            finally:
                if process.poll() is None:
                    process.kill()
                    process.communicate()
    except OSError:
        raise WorkspaceError(SETUP) from None


class FFmpeg:
    def __init__(self, executable):
        self.executable = Path(executable)
        self.digest = json.loads(LOCK.read_bytes())["external"]["ffmpeg-win-x86_64-v7.1.exe"]
        self.identity = "mp4-ffmpeg-v1-" + self.digest

    def _verify(self, check_cancel):
        try:
            directory(self.executable.parent)
            require(plain_file(self.executable), SETUP)
            with self.executable.open("rb") as binary:
                self.stamp = os.fstat(binary.fileno())
                require(hashlib.file_digest(binary, "sha256").hexdigest() == self.digest, SETUP)
        except OSError:
            raise WorkspaceError(SETUP) from None
        version = run(self.executable, ["-version"], check_cancel).splitlines()
        require(len(version) >= 3 and version[0].startswith(b"ffmpeg version 7.1-essentials_build")
                and hashlib.sha256(version[2]).hexdigest() == CONFIG_SHA256, SETUP)
        decoders = run(self.executable, ["-hide_banner", "-decoders"], check_cancel)
        codecs = {parts[1] for line in decoders.splitlines()
                  if len(parts := line.split()) > 1 and parts[0].startswith(b"V")}
        require({b"h264", b"hevc"} <= codecs, SETUP)

    def prepare(self, stream, video):
        self.timeline = Mp4Timeline(stream, video)
        self.scale = self.timeline.scale
        self.duration = self.timeline.duration
        self.stream = stream
        self.video = video
        check(video["width"] * video["height"] <= 4096 * 2160, "limit")

    def pictures(self, check_cancel):
        self._verify(check_cancel)
        self.check_cancel = check_cancel
        yield from self.timeline.pictures(check_cancel)

    def rgb(self, picture):
        current = self.executable.stat()
        require(os.path.samestat(current, self.stamp) and
                current.st_size == self.stamp.st_size and
                current.st_mtime_ns == self.stamp.st_mtime_ns, SETUP)
        pts = self.timeline.origin + picture.ticks
        # Seek early to allow for keyframe preroll. Match exact source ticks,
        # never the rounded seek time. Retain input PTS across the seek.
        start = max(0, pts // self.scale - 1)
        seek = ["-seek_timestamp", "1", "-ss", str(start), "-noaccurate_seek"] if start else []
        options = [
            "-v", "error", "-xerror", "-err_detect", "explode", "-copyts", "-noautorotate",
            "-filter_threads", "1",
            "-max_alloc", "134217728", "-max_pixels", "9437184", "-threads", "1",
            "-protocol_whitelist", "fd", "-enable_drefs", "0", "-use_absolute_path", "0",
            "-f", "mov", "-c:v", self.video["codec"], *seek, "-fd", "0", "-i", "fd:",
            "-map", f"0:{self.video['stream']}", "-an", "-sn", "-dn", "-map_metadata", "-1",
            "-vf", f"select=eq(pts\\,{pts})", "-fps_mode", "passthrough", "-frames:v", "1",
            "-threads", "1", "-c:v", "ppm", "-pix_fmt", "rgb24", "-f", "image2pipe", "pipe:1",
        ]
        self.stream.seek(0)
        image = run(self.executable, options, self.check_cancel, self.stream, timeout=60)
        width, height = self.video["width"], self.video["height"]
        header = f"P6\n{width} {height}\n255\n".encode("ascii")
        require(image.startswith(header) and len(image) == len(header) + width * height * 3, DECODE)
        for start in range(len(header), len(image), 1024 * 1024):
            yield image[start:start + 1024 * 1024]
