"""Serialize local work. Only the event loop consumes completed results."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from itertools import islice
from pathlib import Path

from dataset_studio.adapters.frames import FrameCache
from dataset_studio.adapters.local import LocalStore
from dataset_studio.desktop.preview import Bitmap
from dataset_studio.domain.project import WorkspaceError, require
from dataset_studio.services.annotations import replay, save_region, save_transcription, verify
from dataset_studio.services.browser import Browser, Page, completed
from dataset_studio.services.provenance import require_use
from dataset_studio.services.selection import FrameSelection
from dataset_studio.services.workspace import Workspace


@dataclass
class Project:
    folder: Path
    data: dict
    version: tuple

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

    def save(self, frame, sample, *, choice=None, reason=None):
        progress = dict(frame_id=frame or None, sample_id=sample or None)
        snapshot = self.data["snapshot"]
        require(not frame or any(item["frame_id"] == frame for item in snapshot["frames"]),
                "Enter an existing frame ID or clear both progress fields.")
        require(not sample or any(item["sample_id"] == sample and item["frame_id"] == frame
                                  for item in snapshot["annotations"]),
                "Enter a sample ID on the selected frame or clear the sample field.")
        store = LocalStore(self.folder)
        workspace = Workspace(store)
        updated = dict(self.data, progress=progress)
        if choice:
            saved = FrameSelection.save_choice(workspace, updated, frame, choice, reason)
        else:
            saved = workspace.save(updated)
        return Project(self.folder, saved, store.version)

    def edit_region(self, operation, frame_id, **fields):
        store = LocalStore(self.folder)
        saved = operation(Workspace(store), self.data, frame_id, **fields)
        return Project(self.folder, saved, store.version)


@dataclass
class View:
    page: Page
    bitmap: Bitmap | None = None
    notice: str = ""

    def refresh_regions(self, project):
        """Reuse decoded pixels and page comparisons unless filter membership changes."""
        frame = self.page.current
        key = frame["frame_id"]
        done = key in completed(project.data["snapshot"]["annotations"], {key})
        if done != frame["completed"] and self.page.mode in ("Pending", "Completed"):
            return None
        rows = self.page.rows.copy()
        rows[self.page.index] = dict(frame, completed=done)
        return replace(self, page=replace(self.page, rows=rows))


def browse(project, previous=None, *, source=None, mode="All", index=None, forward=None):
    require(LocalStore(project.folder).version_on_disk() == project.version,
            "Project changed. Reopen before browsing.")
    cache = FrameCache(project.folder)
    browser = Browser(project.data, cache)
    if source is not None:
        page = browser.page(source, mode)
    elif forward is not None:
        page = browser.neighbor(previous, forward)
        if not forward:
            page = replace(page, index=len(page.rows) - 1)
    elif index is not None:
        page = replace(previous, index=index)
    else:
        page = browser.resume()
    frame = page.current
    if page.notice or not frame:
        return View(page, notice=page.notice)
    if frame["state"] != "ready":
        return View(page, notice=f"Preview {frame['state']}. Replay extraction and reopen.")
    try:
        require_use(project.data, frame["source_id"], "retain")
        pixels = cache.pixels(frame)
        return View(page, Bitmap.from_rgb(frame["width"], frame["height"], pixels))
    except WorkspaceError as error:
        return View(page, notice=str(error))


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
    return Project(path, data, store.version)


class Session:
    pages = ("Projects", "Browser", "Progress", "Jobs", "Storage")

    def __init__(self, preferences):
        self.preferences = preferences
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="studio")
        self.pending = None
        self.project = None
        self.view = None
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
            if page == "Browser" and self.view and self.view.page.current:
                return f"row{self.view.page.index}"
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

    def browse(self, **options):
        if self.project and not self.pending:
            page = self.view.page if self.view else None
            self.start("Browse", browse, self.project, page, **options)

    def decide(self, choice, reason):
        if self.view and self.view.page.current:
            self.start("Review", self.project.save, *self.cursor, choice=choice, reason=reason)

    def edit_region(self, sample_id, box):
        self.change_region(save_region, sample_id=sample_id, box=box)

    def transcribe(self, sample_id, *, automatic=False, **fields):
        self.change_region(save_transcription, sample_id=sample_id, automatic=automatic, **fields)

    def verify(self, sample_id):
        self.change_region(verify, sample_id=sample_id)

    def replay(self, action):
        self.change_region(replay, action=action)

    def change_region(self, operation, *, automatic=False, **fields):
        if self.view and self.view.bitmap:
            self.start("Autosave" if automatic else "Region", self.project.edit_region, operation,
                       self.view.page.current["frame_id"], **fields)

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
        if self.status == "Browse":
            self.view = None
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
                # Keep the crop open while typing. Apply filter changes when the form closes.
                if self.status != "Autosave":
                    self.view = self.view.refresh_regions(result) if self.status == "Region" else None
            elif isinstance(result, View):
                self.view = result
                if result.page.current:
                    frame = result.page.current["frame_id"]
                    if self.cursor[0] != frame:
                        self.cursor = frame, ""
            else:
                self.default = result
            self.status = {
                "Load settings": "Ready",
                "Update settings": "Default folder saved.",
                "Create": "Project created.",
                "Open": "Project opened.",
                "Duplicate": "Copy created and opened.",
                "Save": "Progress saved.",
                "Review": "Review and position saved.",
                "Region": "Region change and position saved.",
                "Autosave": "Transcription and position autosaved.",
                "Browse": "Position saves when leaving Browser.",
            }.get(self.status, "Ready")
            self.failed = False
        return True

    def close(self):
        self.worker.shutdown()
