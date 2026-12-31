"""Read-only, project-local index of committed frames and their extraction jobs."""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from copy import deepcopy
from operator import itemgetter
from typing import Iterable, Iterator, Protocol

from dataset_studio.domain.project import WorkspaceError, identifier, require
from dataset_studio.services.provenance import require_use
from dataset_studio.services.workspace import Workspace

MAX_PAGE = 256
STATES = ("ready", "missing", "unavailable")
TIME = itemgetter("time_ms")
ORDER = itemgetter("time_ms", "source_id", "stream", "index")


class Assets(Protocol):
    def assets(self, frames: Iterable[dict]) -> Iterator[tuple[dict, str, str]]: ...


def query_id(value):
    try:
        identifier(value)
    except WorkspaceError:
        raise WorkspaceError("Check the requested source or frame ID.") from None


class FrameCatalog:
    """One immutable view per open. Reopen after a save or cache repair."""

    def __init__(self, workspace: Workspace, cache: Assets):
        project = workspace.open()
        self._project = project
        snapshot = project["snapshot"]
        self.project_id = snapshot["project_id"]
        self.revision = snapshot["revision"]
        self._sources = {s["source_id"]: s for s in snapshot["sources"]}
        self._frames = {}
        self._pages = defaultdict(list)
        self._jobs = defaultdict(list)
        self._history = defaultdict(list)
        for decision in project.get("frame_decisions", []):
            self._history[decision["frame_id"]].append(decision)
        for frame, path, state in cache.assets(sorted(snapshot["frames"], key=ORDER)):
            history = self._history.get(frame["frame_id"])
            choice = history[-1]["choice"] if history else "reset"
            row = dict(frame, image_path=path, state=state, included=choice != "exclude",
                       override=None if choice == "reset" else choice)
            self._frames[frame["frame_id"]] = row
            for source in (None, row["source_id"]):
                self._pages[source, None].append(row)
                self._pages[source, state].append(row)

        for key, job in sorted(project["jobs"].items()):
            checkpoint = job["checkpoint"]
            if "frame_indices" not in checkpoint:
                continue
            config = checkpoint["config"]
            detail = dict(job_id=key, status=job["status"], config=config)
            for number in checkpoint["frame_indices"]:
                self._jobs[job["source_id"], config["video"]["stream"], number].append(detail)

    def check_retention(self, source_id):
        query_id(source_id)
        require_use(self._project, source_id, "retain")

    def page(self, *, source_id=None, start_ms=0, end_ms=None, state=None, offset=0, limit=50):
        """Inclusive elapsed times. Offset counts only matching rows."""
        if source_id is not None:
            query_id(source_id)
        require(type(start_ms) is int and start_ms >= 0 and
                (end_ms is None or type(end_ms) is int and end_ms >= start_ms),
                "Use nonnegative integer milliseconds with start at or before end.")
        require(type(offset) is int and offset >= 0, "Use a nonnegative integer offset.")
        require(type(limit) is int and 1 <= limit <= MAX_PAGE,
                f"Request between 1 and {MAX_PAGE} frames per page.")
        require(state is None or state in STATES, "Unknown frame state.")
        rows = self._pages.get((source_id, state), ())
        first = bisect_left(rows, start_ms, key=TIME)
        stop = len(rows) if end_ms is None else bisect_right(rows, end_ms, key=TIME)
        begin = first + offset
        end = min(begin + limit, stop)
        following = offset + limit if end < stop else None
        return dict(project_id=self.project_id, revision=self.revision, total=stop - first,
                    next_offset=following, frames=[row.copy() for row in rows[begin:end]])

    def inspect(self, frame_id):
        query_id(frame_id)
        require(frame_id in self._frames, "Unknown frame ID. Reopen the catalog and check the ID.")
        frame = self._frames[frame_id]
        source = self._sources[frame["source_id"]]
        position = frame["source_id"], frame["stream"], frame["index"]
        return dict(project_id=self.project_id, revision=self.revision, frame=frame.copy(),
                    decisions=deepcopy(self._history.get(frame_id, [])),
                    source_sha256=source["sha256"], source_revision=source["revision"],
                    extractions=deepcopy(self._jobs.get(position, [])))
