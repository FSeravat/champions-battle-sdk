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
    pages = ("Projects", "Progress", "Jobs", "Storage")

    def __init__(self, preferences):
        self.preferences = preferences
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="studio")
        self.pending = None
        self.project = None
        self.default = None
        self.status = "Ready"
        self.failed = False
        self.page = "Projects"
        self.cursor = ("", "")

    @property
    def dirty(self):
        return self.project is not None and self.cursor != self.project.cursor

    def navigate(self, page):
        """Return the initial focus target, including when the page is read-only."""
        if page not in self.pages:
            raise ValueError(page)
        self.page = page
        if self.pending is None:
            if page == "Projects":
                return "folder"
            if page == "Progress" and self.project:
                return "frame"
            if page == "Storage":
                return "default"
        return page

    def can_leave_project(self):
        if self.pending is not None:
            return False
        if self.dirty:
            self.failed = True
            self.status = "Save or reset your changes in Progress first."
            return False
        return True

    def select(self, action, folder, name=""):
        if not self.can_leave_project():
            return
        options = {}
        if action == "Create":
            options["name"] = name
        elif action == "Duplicate":
            if self.project is None:
                return
            options["source"] = self.project
        elif action != "Open":
            raise ValueError(action)
        self.start(action, select_project, folder, self.default, **options)

    def save(self):
        if self.project is not None:
            self.start("Save", self.project.save, *self.cursor)

    def reset(self):
        if self.project is not None and self.pending is None:
            self.cursor = self.project.cursor
            self.failed = False
            self.status = "Restored the last saved progress."

    def load_storage(self):
        self.start("Load settings", self.preferences.load)

    def apply_storage(self, folder):
        self.start("Update settings", self.preferences.save, folder)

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
                self.cursor = result.cursor
            else:
                self.default = result
            self.status = {
                "Load settings": "Ready",
                "Update settings": "Default folder saved.",
                "Create": "Project created.",
                "Open": "Project opened.",
                "Duplicate": "Copy created and opened.",
                "Save": "Progress saved.",
            }.get(self.status, "Ready")
            self.failed = False
        return True

    def close(self):
        self.worker.shutdown()
