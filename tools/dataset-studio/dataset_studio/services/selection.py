"""Bounded recommendations over one catalog page. Only a reviewer changes selection."""

from dataclasses import dataclass
from hashlib import sha256
from typing import Protocol

from dataset_studio.domain.project import FRAME_CHOICES, WorkspaceError, identifier, require
from dataset_studio.domain.video import supported_size
from dataset_studio.services.catalog import Assets, FrameCatalog
from dataset_studio.services.workspace import Workspace

MAX_FRAMES = 64
GRID = 16
DEFAULT_DISTANCE = 4
DEFAULT_SHARPNESS = 8


class Images(Assets, Protocol):
    def pixels(self, frame: dict) -> bytes: ...


@dataclass
class Features:
    digest: str
    means: list[int]
    tiles: list[tuple[tuple[int, int, int, int], bytes]]
    sharpness: int
    empty: bool


def spans(size, count):
    count = min(size, count)
    for i in range(count):
        yield i * size // count, (i + 1) * size // count


def centers(start, stop):
    return [start + (a + b) // 2 for a, b in spans(stop - start, 4)]


def measure(rgb, width, height):
    """Sample luma for similarity and focus, but fingerprint every pixel for changes."""
    def luma(i):
        return (77 * rgb[i] + 150 * rgb[i + 1] + 29 * rgb[i + 2]) >> 8

    means, tiles = [], []
    edges = samples = 0
    stride = width * 3
    view = memoryview(rgb)
    for top, bottom in spans(height, GRID):
        for left, right in spans(width, GRID):
            digest = sha256()
            for y in range(top, bottom):
                start = y * stride
                digest.update(view[start + left * 3:start + right * 3])
            tiles.append(((left, top, right, bottom), digest.digest()))

            values = []
            columns = centers(left, right)
            for y in centers(top, bottom):
                for x in columns:
                    i = y * stride + x * 3
                    value = luma(i)
                    values.append(value)
                    if 0 < x < width - 1:
                        edges += abs(luma(i - 3) + luma(i + 3) - 2 * value)
                        samples += 1
                    if 0 < y < height - 1:
                        edges += abs(luma(i - stride) + luma(i + stride) - 2 * value)
                        samples += 1
            means.append(sum(values) // len(values))
    return Features(sha256(rgb).hexdigest(), means, tiles, edges // max(1, samples),
                    rgb.count(rgb[:3]) == width * height)


def distance(first, second):
    return grid_distance(first.means, second.means)


def grid_distance(first, second):
    differences = sum(abs(a - b) for a, b in zip(first, second, strict=True))
    count = len(first)
    return (differences + count - 1) // count


def changed_box(first, second):
    changed = [box for (box, a), (_, b) in zip(first.tiles, second.tiles, strict=True) if a != b]
    left, top, right, bottom = zip(*changed)
    return [min(left), min(top), max(right), max(bottom)]


class FrameSelection:
    def __init__(self, workspace: Workspace, images: Images):
        self.workspace = workspace
        self.images = images

    def review(self, source_id, *, offset=0, limit=MAX_FRAMES,
               max_distance=DEFAULT_DISTANCE, min_sharpness=DEFAULT_SHARPNESS):
        require(type(limit) is int and 1 <= limit <= MAX_FRAMES,
                f"Review between 1 and {MAX_FRAMES} frames per page.")
        require(type(max_distance) is int and 0 <= max_distance <= 255,
                "Use a maximum distance from 0 to 255.")
        require(type(min_sharpness) is int and 0 <= min_sharpness <= 510,
                "Use a minimum sharpness from 0 to 510.")
        catalog = FrameCatalog(self.workspace, self.images)
        catalog.check_retention(source_id)
        report = catalog.page(source_id=source_id, offset=offset, limit=limit)
        report["settings"] = dict(algorithm="rgb-grid-v1", source_id=source_id, offset=offset,
                                  limit=limit, max_distance=max_distance, min_sharpness=min_sharpness)
        return self.analyze(self.images, report, max_distance, min_sharpness)

    @staticmethod
    def analyze(images, report, max_distance=DEFAULT_DISTANCE, min_sharpness=DEFAULT_SHARPNESS,
                *, tolerate_damage=False):
        """Score a bounded page from one retention-checked source."""
        require(len(report["frames"]) <= MAX_FRAMES)
        exact, anchors = {}, {}
        groups = []
        for frame in report["frames"]:
            signals = frame["signals"] = []
            if frame["state"] != "ready":
                signals.append(frame["state"])
                continue

            width, height = frame["width"], frame["height"]
            try:
                require(supported_size(width, height),
                        "Review requires decoded video dimensions within the import limits.")
                features = measure(images.pixels(frame), width, height)
            except WorkspaceError:
                if not tolerate_damage:
                    raise
                frame["state"] = "unavailable"
                signals.append("unavailable")
                continue
            frame.update(rgb_sha256=features.digest, sharpness=features.sharpness)
            if features.empty:
                signals.append("empty")
            elif features.sharpness < min_sharpness:
                signals.append("possible-blur")

            key = frame["frame_id"]
            shape = frame["stream"], width, height
            repeats = exact.setdefault((shape, features.digest), [])
            repeats.append(key)
            if len(repeats) > 1:
                signals.append("exact-repeat")
                continue

            # Compare to representatives only. Avoid chains of increasingly distant frames.
            candidates = anchors.setdefault(shape, [])
            match = min(((distance(features, ref), group, ref) for group, ref in candidates),
                        key=lambda item: item[0], default=None)
            if match is None or match[0] > max_distance:
                group = dict(anchor=key, matches=[])
                candidates.append((group, features))
                groups.append(group)
            else:
                score, group, ref = match
                signals.append("review-pixel-change")
                group["matches"].append(dict(frame_id=key, distance=score,
                                             changed_box=changed_box(ref, features)))

        report["exact_groups"] = [ids for ids in exact.values() if len(ids) > 1]
        report["near_groups"] = [group for group in groups if group["matches"]]
        return report

    def decide(self, project_id, revision, frame_id, choice, reason):
        identifier(frame_id)
        identifier(reason)
        require(choice in FRAME_CHOICES, "Choose include, exclude or reset.")
        project = self.workspace.open()
        snapshot = project["snapshot"]
        require(type(revision) is int and (project_id, revision) ==
                (snapshot["project_id"], snapshot["revision"]), "Project conflict. Reopen before saving.")
        require(any(f["frame_id"] == frame_id for f in snapshot["frames"]), "Unknown frame ID.")
        saved = self.save_choice(self.workspace, project, frame_id, choice, reason)
        decision = saved["frame_decisions"][-1]
        return dict(project_id=project_id, revision=saved["snapshot"]["revision"], decision=decision)

    @staticmethod
    def save_choice(workspace, project, frame_id, choice, reason):
        """Append without mutating the caller's snapshot on conflict."""
        try:
            identifier(reason)
        except WorkspaceError:
            raise WorkspaceError("Enter a reason code (1-64 lowercase letters, digits, _ or -, "
                                 "starting with a letter).") from None
        require(choice in FRAME_CHOICES, "Choose include, exclude or reset.")
        decision = dict(frame_id=frame_id, choice=choice, reason=reason)
        return workspace.save(dict(project, frame_decisions=[
            *project.get("frame_decisions", ()), decision]))
