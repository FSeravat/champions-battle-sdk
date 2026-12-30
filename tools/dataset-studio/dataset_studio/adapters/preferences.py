"""Private, per-environment default project folder."""

import os
from tempfile import NamedTemporaryFile

from dataset_studio.adapters.local import directory, exists
from dataset_studio.domain.project import WorkspaceError, require


class Preferences:
    def __init__(self, environment):
        self.environment = environment

    def load(self):
        path = directory(self.environment) / "studio-folder.txt"
        if not exists(path):
            return None
        try:
            with path.open("rb") as stream:
                data = stream.read(65537)
            require(len(data) <= 65536, "Invalid default folder. Update Storage.")
            return directory(data.decode("utf-8"))
        except (OSError, ValueError, WorkspaceError):
            raise WorkspaceError("Default folder unavailable. Update Storage.") from None

    def save(self, folder):
        root = directory(self.environment)
        folder = directory(folder)
        path = root / "studio-folder.txt"
        exists(path)  # Reject a link or non-regular destination.
        data = str(folder).encode("utf-8")
        require(len(data) <= 65536, "Choose a shorter folder path.")
        with NamedTemporaryFile(dir=root, delete_on_close=False) as stream:
            stream.write(data)
            stream.close()
            os.replace(stream.name, path)
        return folder
