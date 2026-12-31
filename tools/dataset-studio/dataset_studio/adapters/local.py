"""Local directories selected by the user. Only metadata crosses the store boundary."""

from contextlib import contextmanager
import os
from pathlib import Path
import stat

from dataset_studio.domain.project import WorkspaceError, relative_path, require
from dataset_studio.domain.video import VideoError

CHECKOUT = Path(__file__).resolve().parents[4]
UNSAFE = "Select an existing local directory outside the checkout without links."
IO_ERROR = "Workspace I/O failed. Check space and permissions, then reopen before retrying."


def plain_file(path, *, size=None):
    """Never follow a link, junction or other reparse point in a selected tree."""
    info = path.lstat()
    require(not stat.S_ISLNK(info.st_mode) and
            not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
            UNSAFE)
    return stat.S_ISREG(info.st_mode) and (size is None or info.st_size == size)


def directory(root):
    path = Path(root)
    require(path.is_absolute() and ".." not in path.parts and path.anchor != "//", UNSAFE)
    if os.name == "nt":
        from ctypes import windll
        require(len(path.drive) == 2 and windll.kernel32.GetDriveTypeW(path.anchor) in (2, 3),
                UNSAFE)
        require(not any(os.path.isreserved(part) for part in path.parts[1:]), UNSAFE)
    try:
        for parent in reversed(path.parents):
            plain_file(parent)
        plain_file(path)
        require(path.is_dir() and not path.resolve(strict=True).is_relative_to(CHECKOUT), UNSAFE)
    except (OSError, ValueError):
        raise WorkspaceError(UNSAFE) from None
    return path


class LocalMedia:
    def __init__(self, root):
        self.root = directory(root)

    def _file(self, relative):
        relative_path(relative)
        path = directory(self.root)
        for part in relative.split("/"):
            path = path / part
            regular = plain_file(path)
        if not regular:
            raise FileNotFoundError
        return path

    def available(self, relative):
        try:
            self._file(relative)
            return True
        except OSError:
            return False

    @contextmanager
    def open_video(self, relative):
        with self.open_checked(relative) as (stream, _):
            yield stream

    @contextmanager
    def open_checked(self, relative):
        path = self._file(relative)
        with path.open("rb", buffering=0) as stream:
            before = os.fstat(stream.fileno())

            def unchanged():
                after = self._file(relative).stat()
                if (not os.path.samestat(before, after) or before.st_size != after.st_size
                        or before.st_mtime_ns != after.st_mtime_ns):
                    raise VideoError("changed")

            yield stream, unchanged
            unchanged()


def exists(path):
    try:
        require(plain_file(path), UNSAFE)
        return True
    except FileNotFoundError:
        return False


def lock(stream):
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise WorkspaceError("Workspace busy. Close the other writer and retry.") from None


class LocalStore:
    def __init__(self, root):
        self.root = directory(root)
        self.path = self.root / "project.studio.json"
        self.version = None

    def version_on_disk(self):
        """Identify a local snapshot replaced by another Studio writer."""
        info = self.path.stat(follow_symlinks=False)
        return info.st_ino, info.st_mtime_ns, info.st_size

    @contextmanager
    def locked(self):
        try:
            directory(self.root)
            marker = self.root / "project.studio.lock"
            exists(marker)
            with marker.open("a+b") as stream:
                stream.seek(0)
                lock(stream)  # The OS releases the lock on close, including process exit.
                yield
        except OSError:
            raise WorkspaceError(IO_ERROR) from None

    def read(self, limit):
        require(exists(self.path), "Project missing. Check the directory or restore a backup.")
        self.version = self.version_on_disk()
        with self.path.open("rb") as stream:
            return stream.read(limit + 1)

    def _publish(self, destination, data):
        pending = self.root / "project.studio.pending"
        require(not exists(pending),
                "Interrupted write. Preserve the pending file elsewhere before retrying.")
        temporary = pending.open("xb")
        try:
            with temporary as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(pending, destination)
        finally:
            pending.unlink(missing_ok=True)

    def write(self, data, *, create=False):
        if create:
            require(not exists(self.path), "Project already exists. Choose another directory.")
        self._publish(self.path, data)
        self.version = self.version_on_disk()

    def backup(self, data):
        target = self.root / "project.studio.v1.bak"
        if exists(target):
            with target.open("rb") as stream:
                require(stream.read(len(data) + 1) == data,
                        "Different migration backup exists. Preserve it elsewhere first.")
        else:
            self._publish(target, data)
