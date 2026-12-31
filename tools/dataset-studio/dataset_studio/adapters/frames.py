"""A project-local, disposable cache of binary PPM files."""

from contextlib import contextmanager
import os
import shutil

from dataset_studio.adapters.local import directory, exists, lock, plain_file
from dataset_studio.domain.project import WorkspaceError, identifier, require
from dataset_studio.domain.video import supported_size
from dataset_studio.services.workspace import MAX_BYTES


def layout(frame):
    key = frame["frame_id"]
    identifier(key)
    width, height = frame["width"], frame["height"]
    header = f"P6\n{width} {height}\n255\n".encode("ascii")
    return "image-" + key + ".ppm", header, len(header) + width * height * 3


class FrameCache:
    def __init__(self, project_root):
        self.root = directory(project_root) / "studio-frames"

    def pixels(self, frame):
        """Read one bounded, canonical RGB24 image from the selected cache."""
        name, header, size = layout(frame)
        invalid = "Invalid cached frame. Replay extraction before reviewing."
        require(supported_size(frame["width"], frame["height"]), invalid)
        try:
            path = directory(self.root) / name
            require(plain_file(path, size=size), invalid)
            with path.open("rb") as stream:
                require(stream.read(len(header)) == header, invalid)
                pixels = stream.read(size - len(header))
                require(len(pixels) == size - len(header) and not stream.read(1), invalid)
                return pixels
        except OSError:
            raise WorkspaceError(invalid) from None

    def assets(self, frames):
        """Reconcile expected paths without creating a cache or opening pixels."""
        try:
            directory(self.root.parent)
            plain_file(self.root)
            directory(self.root)
            problem = None
        except FileNotFoundError:
            problem = "missing"
        except (OSError, WorkspaceError):
            problem = "unavailable"
        for frame in frames:
            name, _, size = layout(frame)
            path = self.root / name
            state = problem
            if state is None:
                try:
                    state = "ready" if plain_file(path, size=size) else "unavailable"
                except FileNotFoundError:
                    state = "missing"
                except (OSError, WorkspaceError):
                    state = "unavailable"
            yield frame, f"{self.root.name}/{name}", state

    @contextmanager
    def session(self, quota):
        try:
            directory(self.root.parent)
            self.root.mkdir(exist_ok=True)
            directory(self.root)
            marker = self.root / "worker.lock"
            exists(marker)
            with marker.open("a+b") as stream:
                stream.seek(0)
                lock(stream)
                self.pending = self.root / "frame.pending"
                if exists(self.pending):
                    self.pending.unlink()
                self.remaining = quota
                for path in self.root.iterdir():
                    if path.suffix.lower() == ".ppm" and exists(path):
                        self.remaining -= path.stat().st_size
                yield
        except OSError:
            raise WorkspaceError("Check local storage, permissions and free space. Retry the job.") from None

    @contextmanager
    def publish(self, frame, blocks, check):
        """Only expose a complete frame. Roll back new files on a failed checkpoint."""
        name, header, size = layout(frame)
        path = self.root / name
        invalid = "Invalid cached frame. Preserve it elsewhere and retry."
        if exists(path):
            # Also handles a complete file left by a crash before workspace commit.
            with path.open("rb") as stream:
                require(path.stat().st_size == size and stream.read(len(header)) == header, invalid)
                for data in blocks:
                    check()
                    require(stream.read(len(data)) == data, invalid)
                require(not stream.read(1), invalid)
            yield
            return

        require(size <= self.remaining, "Frame quota exhausted. Raise the byte limit and retry.")
        require(shutil.disk_usage(self.root).free >= size + MAX_BYTES,
                "Free disk space for the frame and workspace snapshot, then retry.")
        temporary = self.pending.open("xb")
        try:
            with temporary as stream:
                stream.write(header)
                for data in blocks:
                    check()
                    stream.write(data)
                require(stream.tell() == size, "Incomplete pixels. Check the decoder and retry.")
                stream.flush()
                os.fsync(stream.fileno())
            check()
            os.replace(self.pending, path)
        finally:
            self.pending.unlink(missing_ok=True)
        try:
            yield
        except Exception:
            path.unlink()
            raise
        self.remaining -= size
