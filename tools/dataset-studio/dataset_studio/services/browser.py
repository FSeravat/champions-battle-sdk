"""Keyset navigation over the open workspace without building a second catalog."""

from dataclasses import dataclass, replace
from heapq import nlargest, nsmallest
from itertools import islice

from dataset_studio.domain.project import WorkspaceError, require
from dataset_studio.services.catalog import ORDER
from dataset_studio.services.provenance import require_use
from dataset_studio.services.selection import FrameSelection

PAGE = 8
FILTERS = ("All", "Pending", "Completed", "Included", "Excluded")
HISTORY = 10


@dataclass(frozen=True)
class Page:
    source: int
    mode: str
    offset: int
    total: int
    rows: list
    index: int = 0
    notice: str = ""

    @property
    def current(self):
        return self.rows[self.index] if self.rows else None

    def move(self, delta):
        """Return an in-page selection or None to request a neighboring page."""
        target = self.index + delta
        if 0 <= target < len(self.rows):
            return replace(self, index=target)
        return None


def completed(annotations, keys=None):
    # An unannotated frame or even one outstanding label still needs review.
    done = {a["frame_id"] for a in annotations if keys is None or a["frame_id"] in keys}
    done.difference_update(a["frame_id"] for a in annotations if a["review"] == "pending")
    return done


def excluded(decisions):
    omitted = set()
    for item in decisions:
        if item["choice"] == "exclude":
            omitted.add(item["frame_id"])
        else:
            omitted.discard(item["frame_id"])
    return omitted


def history(project, key, start=0):
    entries = (d for d in reversed(project.get("frame_decisions", ())) if d["frame_id"] == key)
    batch = list(islice(entries, start, start + HISTORY + 1))
    return batch[:HISTORY], len(batch) > HISTORY


def candidates(report):
    """Link both sides of a match, using page row numbers for navigation."""
    rows = report["frames"]
    positions = {r["frame_id"]: i for i, r in enumerate(rows)}

    def link(keys, kind):
        indices = [positions[key] for key in keys]
        for i in indices:
            rows[i]["groups"][kind] = indices

    for keys in report["exact_groups"]:
        link(keys, "Exact")
    for group in report["near_groups"]:
        link([group["anchor"], *(m["frame_id"] for m in group["matches"])], "Near")
        for match in group["matches"]:
            rows[positions[match["frame_id"]]]["change"] = match


class Browser:
    def __init__(self, project, images):
        self.project = project
        self.images = images
        self.snapshot = project["snapshot"]

    def resume(self):
        key = self.project["progress"]["frame_id"]
        if key:
            frame = next(f for f in self.snapshot["frames"] if f["frame_id"] == key)
            source = next(i for i, s in enumerate(self.snapshot["sources"])
                          if s["source_id"] == frame["source_id"])
            return self.page(source, anchor=ORDER(frame))
        return self.page(0)

    def neighbor(self, page, forward):
        if forward:
            return self.page(page.source, page.mode, after=ORDER(page.rows[-1]))
        return self.page(page.source, page.mode, before=ORDER(page.rows[0]))

    def page(self, source, mode="All", *, after=None, before=None, anchor=None):
        sources = self.snapshot["sources"]
        if not sources:
            return Page(0, mode, 0, 0, [], notice="Import a video to start browsing.")
        require(0 <= source < len(sources) and mode in FILTERS)
        source_id = sources[source]["source_id"]
        annotations = self.snapshot["annotations"]
        decisions = self.project.get("frame_decisions", ())
        # Only the active filter needs a temporary set of matching IDs across pages.
        done = completed(annotations) if mode in ("Pending", "Completed") else None
        omitted = excluded(decisions) if mode in ("Included", "Excluded") else None

        def matches():
            for frame in self.snapshot["frames"]:
                if frame["source_id"] != source_id:
                    continue
                key = frame["frame_id"]
                if done is not None and (key in done) != (mode == "Completed"):
                    continue
                if omitted is not None and (key in omitted) != (mode == "Excluded"):
                    continue
                yield frame

        # Find the page containing the saved key even for unsorted, overlapping jobs.
        total = offset = 0
        for frame in matches():
            total += 1
            if ((after is not None and ORDER(frame) <= after)
                    or (before is not None and ORDER(frame) < before)
                    or (anchor is not None and ORDER(frame) < anchor)):
                offset += 1
        index = 0
        if before is not None:
            frames = nlargest(PAGE, (f for f in matches() if ORDER(f) < before), key=ORDER)
            frames.reverse()
            offset -= len(frames)
        elif anchor is not None:
            index = offset % PAGE
            offset -= index
            preceding = nlargest(index, (f for f in matches() if ORDER(f) < anchor), key=ORDER)
            frames = preceding[::-1] + nsmallest(
                PAGE - index, (f for f in matches() if ORDER(f) >= anchor), key=ORDER)
        else:
            frames = nsmallest(PAGE, (f for f in matches() if after is None or ORDER(f) > after),
                               key=ORDER)

        rows = []
        page_done = done if done is not None else completed(annotations, {f["frame_id"] for f in frames})
        for frame, path, state in self.images.assets(frames):
            key = frame["frame_id"]
            latest = next((d for d in reversed(decisions) if d["frame_id"] == key), None)
            choice = latest["choice"] if latest else "default"
            rows.append(dict(frame, state=state, image_path=path, groups={}, signals=[],
                             completed=key in page_done, included=choice != "exclude", choice=choice))
        notice = ""
        if not rows:
            notice = "No matching frames. Change the filter or extract frames for this video."
        else:
            try:
                require_use(self.project, source_id, "retain")
            except WorkspaceError as error:
                notice = str(error)
            else:
                report = FrameSelection.analyze(self.images, dict(frames=rows), tolerate_damage=True)
                candidates(report)
        return Page(source, mode, offset, total, rows, index, notice)
