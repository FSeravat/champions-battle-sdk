"""Serialize local work. Only the event loop consumes completed results."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import islice
from pathlib import Path

from dataset_studio.adapters.local import LocalStore
from dataset_studio.domain.project import WorkspaceError, require
from dataset_studio.services.workspace import Workspace


@dataclass
class Project:
    folder: Path
    data: dict

    @property
    def cursor(self):
        progress = self.data["progress"]
        return progress["frame_id"] or "", progress["sample_id"] or ""

    @property
    def summary(self):
        snapshot = self.data["snapshot"]
        return (f"Revision {snapshot['revision']}    |    "
                f"Sources  {len(snapshot['sources'])}    |    "
                f"Frames  {len(snapshot['frames'])}    |    "
                f"Annotations  {len(snapshot['annotations'])}")

    def job_page(self, start, count):
        jobs = self.data["jobs"]
        return [f"{key}    |    {job['status']}    |    {job['source_id']}"
                for key, job in islice(jobs.items(), start, start + count)]

    def save(self, frame, sample):
        progress = dict(frame_id=frame or None, sample_id=sample or None)
        snapshot = self.data["snapshot"]
        require(not frame or any(item["frame_id"] == frame for item in snapshot["frames"]),
                "Enter an existing frame ID or clear both progress fields.")
        require(not sample or any(item["sample_id"] == sample and item["frame_id"] == frame
                                  for item in snapshot["annotations"]),
                "Enter a sample ID on the selected frame or clear the sample field.")
        saved = Workspace(LocalStore(self.folder)).save(dict(self.data, progress=progress))
        return Project(self.folder, saved)


def select_project(folder, default, *, name=None, source=None):
    require(folder.strip(), "Enter a project folder.")
    path = Path(folder)
    if not path.anchor and default is not None:
        path = default / path
    store = LocalStore(path)
    if name is not None:
        require(name.strip(), "Enter a name for the new project.")
        data = Workspace(store).create(name)
    elif source is not None:
        data = Workspace(LocalStore(source.folder)).duplicate(store)
    else:
        data = Workspace(store).open()
    return Project(path, data)


class Session:
    def __init__(self):
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="studio")
        self.pending = None
        self.project = None
        self.default = None
        self.status = "Ready"
        self.failed = False

    def start(self, label, operation, *args, **kwargs):
        if self.pending is not None:
            return
        self.pending = self.worker.submit(operation, *args, **kwargs)
        self.failed = False
        self.status = label

    def poll(self):
        if self.pending is None or not self.pending.done():
            return False
        future, self.pending = self.pending, None
        self.failed = True
        try:
            result = future.result()
        except WorkspaceError as error:
            self.status = str(error)
        except OSError:
            self.status = "Storage unavailable. Check permissions and free space, then retry."
        except Exception:
            self.status = "Background task failed. Check local storage and retry."
        else:
            if isinstance(result, Project):
                self.project = result
            else:
                self.default = result
            self.status = f"{self.status} complete."
            self.failed = False
        return True

    def close(self):
        self.worker.shutdown()
