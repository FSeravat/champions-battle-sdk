"""Private project state around the approved 0.1.0 editing snapshot."""

from datetime import date
import json
import ntpath
from pathlib import PureWindowsPath
import re

from dataset_studio.domain.video import MATRIX

SCHEMA = "0.1.0"
FORMAT = 2
FRAME_CHOICES = ("include", "exclude", "reset")


class WorkspaceError(Exception):
    """Safe to display. Do not interpolate private values."""


def require(condition, message="Invalid project records. Check the workspace or restore a backup."):
    if not condition:
        raise WorkspaceError(message)


def fields(record, names):
    require(isinstance(record, dict) and record.keys() == set(names.split()))


def identifier(value):
    require(isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", value))


def integer(value, minimum=0):
    require(type(value) is int and value >= minimum)


def calendar_day(value):
    require(isinstance(value, str) and date.fromisoformat(value).isoformat() == value)


def index(records, key):
    require(isinstance(records, list))
    result = {}
    for record in records:
        require(isinstance(record, dict))
        identity = record[key]
        identifier(identity)
        require(identity not in result, f"Duplicate {key}. Check record identities.")
        result[identity] = record
    return result


def source_record(source):
    fields(source, "source_id sha256 origin created revision transformations authorization")
    require(re.fullmatch("[0-9a-f]{64}", source["sha256"]))
    require(source["origin"] in ("synthetic", "recording"))
    calendar_day(source["created"])
    integer(source["revision"], 1)
    require(isinstance(source["transformations"], list))
    for code in source["transformations"]:
        identifier(code)
    rights = source["authorization"]
    fields(rights, "decision_id status scope expires")
    identifier(rights["decision_id"])
    require(rights["status"] in ("unknown", "granted", "disputed", "revoked", "denied"))
    scope = rights["scope"]
    require(isinstance(scope, list) and len(scope) == len(set(scope)))
    require(set(scope) <= {"capture", "retain", "annotate", "export", "evaluate", "redistribute"})
    if rights["expires"] not in ("never", "unknown"):
        calendar_day(rights["expires"])


def video_record(video):
    fields(video, "container codec stream width height duration_ms time_base decoder")
    require(video["codec"] in MATRIX[video["container"]])
    require(video["decoder"] == ("mov-rgb24-v1" if video["codec"] == "rgb24" else "metadata_only"))
    integer(video["stream"])
    for key in ("width", "height", "duration_ms"):
        integer(video[key], 1)
    base = video["time_base"]
    require(isinstance(base, list) and len(base) == 2)
    for part in base:
        integer(part, 1)


def annotation_record(item, frames):
    fields(item, "schema_version sample_id revision frame_id box category_id language "
                 "layout_id review reason type type_version payload")
    require(item["schema_version"] == SCHEMA, "Unsupported annotation version. Check compatibility.")
    integer(item["revision"], 1)
    for key in ("category_id", "layout_id", "type"):
        identifier(item[key])
    require(re.fullmatch(r"(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*)){2}", item["type_version"]))
    require(re.fullmatch(r"unknown|[a-z]{2,3}(-[A-Z][a-z]{3})?(-[A-Z]{2}|-[0-9]{3})?",
                         item["language"]))
    frame = frames[item["frame_id"]]
    require(isinstance(item["box"], list))
    left, top, right, bottom = item["box"]
    for value in item["box"]:
        integer(value)
    require(left < right <= frame["width"] and top < bottom <= frame["height"],
            "Invalid annotation box. Check decoded frame dimensions.")
    review, reason = item["review"], item["reason"]
    require(review in ("pending", "verified", "excluded"))
    if reason is not None:
        identifier(reason)
        require(review != "verified")
    else:
        require(review != "excluded")
    payload = item["payload"]
    require(isinstance(payload, dict))
    if item["type"] == "ocr" and item["type_version"] == SCHEMA:
        fields(payload, "text")
        require(isinstance(payload["text"], str) or
                (payload["text"] is None and reason is not None))


def relative_path(value):
    message = "Unsafe source path. Select a relative file below the local media root."
    require(isinstance(value, str) and 0 < len(value) <= 1024, message)
    require(not PureWindowsPath(value).anchor and "\\" not in value and ":" not in value, message)
    for part in value.split("/"):
        require(part not in ("", ".", "..") and not ntpath.isreserved(part), message)


def extraction_links(job, sources, positions):
    from dataset_studio.domain.extraction import sampling

    checkpoint = job["checkpoint"]
    config = checkpoint["config"]
    fields(config, "plan decoder video sha256")
    source_id = job["source_id"]
    require(config["sha256"] == sources[source_id]["sha256"])
    require(isinstance(config["decoder"], str) and config["decoder"])
    video = config["video"]
    video_record(video)
    plan = config["plan"]
    require(isinstance(plan, dict) and
            plan == sampling(plan.get("interval_ms"), plan.get("timestamps_ms")))
    integer(checkpoint["next_index"], 1)
    indices = checkpoint["frame_indices"]
    require(isinstance(indices, list) and indices)
    previous = -1
    for number in indices:
        integer(number, previous + 1)
        require(number < checkpoint["next_index"])
        frame = positions[source_id, video["stream"], number]
        require(frame["width"] == video["width"] and frame["height"] == video["height"])
        previous = number


def validate(project, version=FORMAT):
    """Storage invariants only. This grants no permission to use or export media."""
    try:
        common = "format name snapshot paths"
        if version != 1:
            common += " progress jobs"
            if "videos" in project:
                common += " videos"
            if "frame_decisions" in project:
                common += " frame_decisions"
        fields(project, common)
        require(type(project["format"]) is int and project["format"] == version)
        require(isinstance(project["name"], str) and project["name"].strip())
        snapshot = project["snapshot"]
        fields(snapshot, "schema_version project_id revision sources frames annotations")
        require(snapshot["schema_version"] == SCHEMA,
                "Unsupported workspace schema. Check compatibility.")
        identifier(snapshot["project_id"])
        integer(snapshot["revision"], 1)
        sources = index(snapshot["sources"], "source_id")
        frames = index(snapshot["frames"], "frame_id")
        annotations = index(snapshot["annotations"], "sample_id")
        require(isinstance(project["paths"], dict) and project["paths"].keys() == sources.keys(),
                "Check the local path for each source ID.")
        for key, source in sources.items():
            source_record(source)
            relative_path(project["paths"][key])
        videos = project.get("videos", {})
        require(isinstance(videos, dict) and videos.keys() <= sources.keys())
        for video in videos.values():
            video_record(video)
        positions = {}
        for frame in frames.values():
            fields(frame, "frame_id source_id sequence_id stream index time_ms width height duplicate_group")
            require(frame["source_id"] in sources)
            identifier(frame["sequence_id"])
            if frame["duplicate_group"] is not None:
                identifier(frame["duplicate_group"])
            for key in ("stream", "index", "time_ms", "width", "height"):
                integer(frame[key], int(key in ("width", "height")))
            position = (frame["source_id"], frame["stream"], frame["index"])
            require(position not in positions, "Duplicate frame. Check source, stream and index.")
            positions[position] = frame
        for item in annotations.values():
            annotation_record(item, frames)
        if version == 1:
            return
        decisions = project.get("frame_decisions", [])
        require(isinstance(decisions, list))
        for decision in decisions:
            fields(decision, "frame_id choice reason")
            require(decision["frame_id"] in frames and decision["choice"] in FRAME_CHOICES)
            identifier(decision["reason"])
        progress = project["progress"]
        fields(progress, "frame_id sample_id")
        frame, sample = progress["frame_id"], progress["sample_id"]
        require(frame is None or frame in frames)
        require(sample is None or annotations[sample]["frame_id"] == frame)
        require(isinstance(project["jobs"], dict))
        for key, job in project["jobs"].items():
            identifier(key)
            fields(job, "source_id status checkpoint")
            require(job["source_id"] in sources and isinstance(job["checkpoint"], dict))
            require(job["status"] in ("queued", "running", "interrupted", "paused",
                                      "completed", "cancelled", "failed"))
            if "frame_indices" in job["checkpoint"]:
                extraction_links(job, sources, positions)
    except (KeyError, ValueError, TypeError, OverflowError):
        raise WorkspaceError("Invalid project data. Check fields and references or restore a backup.") from None


def check_edits(before, after):
    """Save is append/update. Retain assigned identities, including exclusions."""
    decisions = before.get("frame_decisions", [])
    require(after.get("frame_decisions", [])[:len(decisions)] == decisions,
            "Preserve frame decisions. Append a new choice to undo a selection.")
    for key, job in before["jobs"].items():
        old = job["checkpoint"]
        if "frame_indices" in old:
            new = after["jobs"].get(key, {})
            checkpoint = new.get("checkpoint", {})
            indices = old["frame_indices"]
            require(new.get("source_id") == job["source_id"] and
                    checkpoint.get("config") == old["config"] and
                    checkpoint.get("frame_indices", [])[:len(indices)] == indices,
                    "Preserve extraction settings and committed frame links.")
    before, after = before["snapshot"], after["snapshot"]
    for collection, key in (("sources", "source_id"), ("frames", "frame_id"),
                            ("annotations", "sample_id")):
        current = index(after[collection], key)
        for old in before[collection]:
            new = current.get(old[key])
            require(new is not None, "Missing record. Preserve identities and use exclusions.")
            if collection == "frames":
                for field in ("source_id", "sequence_id", "stream", "index", "time_ms", "width", "height"):
                    require(new[field] == old[field], "Frame changed. Assign a new frame ID.")
                continue
            if collection == "annotations" and (old["type"], old["type_version"]) != ("ocr", SCHEMA):
                # Python equality alone treats true and 1 as interchangeable.
                require(json.dumps(new, sort_keys=True) == json.dumps(old, sort_keys=True),
                        "Unsupported annotation is read-only.")
                continue
            if new == old:
                continue
            require(new["revision"] > old["revision"], "Increment the edited record revision.")
            if collection == "sources":
                require(new["sha256"] == old["sha256"], "Media changed. Assign a new source ID.")
            else:
                require(all(old[k] == new[k] for k in ("frame_id", "type", "type_version")),
                        "Annotation identity changed. Assign a new sample ID.")
                if new["box"] != old["box"] or new["payload"] != old["payload"]:
                    require(new["review"] == "pending", "Reset edited annotation to pending.")
