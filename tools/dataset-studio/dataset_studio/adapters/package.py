"""Local, same-volume staging for immutable dataset directories."""

from contextlib import contextmanager
from hashlib import sha256
import os
from pathlib import Path
import shutil
import tempfile

from dataset_studio.adapters.local import directory, plain_file
from dataset_studio.domain.project import WorkspaceError, integer, relative_path, require

UNSAFE = "Choose a new package in an existing local directory outside Git, without links."
DAMAGED = "Staged package failed verification. Check storage and retry."
IO_ERROR = "Cannot publish dataset. Check destination, free space and permissions."
DEFAULT_QUOTA = 8 * 1024**3


def check_destination(target):
    require(target.is_absolute() and target.name.lower() != ".git", UNSAFE)
    relative_path(target.name)
    parent = directory(target.parent)
    for path in [parent, *parent.parents]:
        require(path.name.lower() != ".git", UNSAFE)
        try:
            (path / ".git").lstat()
        except FileNotFoundError:
            require(not ((path / "HEAD").is_file() and (path / "objects").is_dir()
                         and (path / "refs").is_dir()), UNSAFE)
            continue
        raise WorkspaceError(UNSAFE)
    try:
        target.lstat()
    except FileNotFoundError:
        return
    raise WorkspaceError(UNSAFE)


class LocalPackage:
    def __init__(self, target, *, quota=DEFAULT_QUOTA):
        self.target = Path(target)
        integer(quota, 1)
        self.quota = quota

    @contextmanager
    def stage(self, check):
        try:
            check_destination(self.target)
            root = Path(tempfile.mkdtemp(dir=self.target.parent, prefix=".studio-pending-"))
            package = Staging(root, self.target, self.quota, check)
            try:
                (root / "images").mkdir()
                yield package
            finally:
                if not package.published:
                    shutil.rmtree(root)
        except OSError:
            raise WorkspaceError(IO_ERROR) from None


class Staging:
    def __init__(self, root, target, quota, check):
        self.root = root
        self.target = target
        self.remaining = quota
        self.check = check
        self.digests = {}
        self.published = False

    def write(self, name, blocks):
        relative_path(name)
        path = self.root / name
        directory(path.parent)
        digest = sha256()
        with path.open("xb") as stream:
            for block in blocks:
                self.check()
                self.remaining -= len(block)
                require(self.remaining >= 0, "Export quota exhausted. Increase the limit and retry.")
                stream.write(block)
                digest.update(block)
            stream.flush()
            os.fsync(stream.fileno())
        self.digests[name] = digest.hexdigest()
        return self.digests[name]

    def verify(self):
        directory(self.root)
        directory(self.root / "images")
        files = {p.name for p in self.root.iterdir() if p.name != "images"}
        files.update("images/" + p.name for p in (self.root / "images").iterdir())
        require(files == self.digests.keys(), DAMAGED)
        for name, expected in self.digests.items():
            self.check()
            path = self.root / name
            require(plain_file(path) and path.stat().st_nlink == 1, DAMAGED)
            digest = sha256()
            with path.open("rb") as stream:
                while block := stream.read(1024 * 1024):
                    self.check()
                    digest.update(block)
            require(digest.hexdigest() == expected, DAMAGED)

    def publish(self):
        check_destination(self.target)
        directory(self.root)
        self.root.rename(self.target)
        self.published = True
