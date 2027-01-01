"""Private project state around the approved 0.1.0 editing snapshot."""

from contextlib import contextmanager
from datetime import date
import json
import ntpath
from pathlib import PureWindowsPath
import re

from dataset_studio.domain.video import MATRIX

SCHEMA = "0.1.0"
FORMAT = 2
FRAME_CHOICES = ("include", "exclude", "reset")
OCR_EXCLUSIONS = ("ambiguous", "uncertain", "unreadable")
OCR_HISTORY_LIMIT = 32
SCOPES = {"capture", "retain", "annotate", "export", "evaluate", "redistribute"}
TAXONOMY_FIELDS = {"categories": "category_id", "languages": "language", "layouts": "layout_id"}


class WorkspaceError(Exception):
    """Safe to display. Do not interpolate private values."""


class RecordError(WorkspaceError):
    """Preserve the first schema failure and an already validated record ID."""

    def __init__(self, message, code, kind, key):
        super().__init__(message)
        self.code, self.kind, self.key = code, kind, key


@contextmanager
def checking(code, kind, key=None):
    try:
        yield
    except RecordError:
        raise
    except WorkspaceError as error:
        raise RecordError(str(error), code, kind, key) from None
    except (KeyError, ValueError, TypeError, OverflowError):
        raise RecordError("Invalid project data. Check fields and references or restore a backup.",
                          code, kind, key) from None


def require(condition, message="Invalid project records. Check the workspace or restore a backup."):
    if not condition:
        raise WorkspaceError(message)


def fields(record, names):
    require(isinstance(record, dict) and record.keys() == set(names.split()))


def identifier(value):
    require(isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", value))


def language(value):
    require(isinstance(value, str) and re.fullmatch(
        r"unknown|[a-z]{2,3}(-[A-Z][a-z]{3})?(-[A-Z]{2}|-[0-9]{3})?", value),
        "Invalid language tag. Check spelling and case.")


def supported_ocr(item):
    return item["type"] == "ocr" and item["type_version"] == SCHEMA


def seed_taxonomy(annotations):
    """Seed a new project or retain every existing OCR value on first use."""
    seeds = {
        "categories": {
            "name": "Character or creature name", "action": "Action or move",
            "message": "Battle message", "number": "Numeric value",
            "status": "Status indicator", "interface": "Interface label", "other": "Other text",
        },
        "languages": {"mul": "Multiple languages"},
        "layouts": {"wide": "Wide"},
    }
    for entries in seeds.values():
        entries["unknown"] = "Unknown"
    for item in annotations:
        if supported_ocr(item):
            for group, field in TAXONOMY_FIELDS.items():
                seeds[group].setdefault(item[field], item[field])
    return {group: {key: dict(label=label, retired=False) for key, label in entries.items()}
            for group, entries in seeds.items()}


def validate_taxonomy(taxonomy):
    fields(taxonomy, "categories languages layouts")
    for group, entries in taxonomy.items():
        require(isinstance(entries, dict) and "unknown" in entries)
        for key, entry in entries.items():
            if group == "languages":
                language(key)
            else:
                identifier(key)
            fields(entry, "label retired")
            require(isinstance(entry["label"], str) and entry["label"].strip(),
                    "Supply a non-empty display label.")
            require(type(entry["retired"]) is bool)
        require(entries["unknown"] == {"label": "Unknown", "retired": False},
                "Keep the reserved unknown value.")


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
        if identity in result:
            raise RecordError(f"Duplicate {key}. Check record identities.",
                              "duplicate-id", key.removesuffix("_id"), identity)
        result[identity] = record
    return result


def source_record(source):
    identifier(source["source_id"])
    with checking("invalid-authorization", "source", source["source_id"]):
        authorization_record(source["authorization"])
    fields(source, "source_id sha256 origin created revision transformations authorization")
    require(re.fullmatch("[0-9a-f]{64}", source["sha256"]))
    require(source["origin"] in ("synthetic", "recording"))
    calendar_day(source["created"])
    integer(source["revision"], 1)
    require(isinstance(source["transformations"], list))
    for code in source["transformations"]:
        identifier(code)


def authorization_record(rights):
    fields(rights, "decision_id status scope expires")
    identifier(rights["decision_id"])
    require(rights["status"] in ("unknown", "granted", "disputed", "revoked", "denied"))
    scope = rights["scope"]
    require(isinstance(scope, list) and len(scope) == len(set(scope)))
    require(set(scope) <= SCOPES)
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


def validate_box(box, width, height):
    message = "Invalid annotation box. Check decoded frame dimensions."
    require(isinstance(box, (list, tuple)) and len(box) == 4 and
            all(type(value) is int for value in box), message)
    left, top, right, bottom = box
    require(0 <= left < right <= width and 0 <= top < bottom <= height, message)


def validate_review(item):
    review, reason = item["review"], item["reason"]
    require(review in ("pending", "verified", "excluded"))
    if reason is not None:
        identifier(reason)
        require(review != "verified")
    else:
        require(review != "excluded")


def annotation_record(item, frames, taxonomy):
    fields(item, "schema_version sample_id revision frame_id box category_id language "
                 "layout_id review reason type type_version payload")
    require(item["schema_version"] == SCHEMA, "Unsupported annotation version. Check compatibility.")
    integer(item["revision"], 1)
    for key in ("category_id", "layout_id", "type"):
        identifier(item[key])
    require(re.fullmatch(r"(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*)){2}", item["type_version"]))
    language(item["language"])
    identifier(item["sample_id"])
    frame = frames[item["frame_id"]]
    with checking("invalid-box", "sample", item["sample_id"]):
        require(isinstance(item["box"], list))
        validate_box(item["box"], frame["width"], frame["height"])
    validate_review(item)
    payload = item["payload"]
    require(isinstance(payload, dict))
    if supported_ocr(item):
        if taxonomy is not None:
            for group, field in TAXONOMY_FIELDS.items():
                require(item[field] in taxonomy[group], f"Configure {group} before assigning a value.")
        with checking("missing-label", "sample", item["sample_id"]):
            require(isinstance(payload["text"], str) or
                    (payload["text"] is None and item["reason"] is not None))
        fields(payload, "text")


def validate_ocr_history(project, annotations, frames):
    history = project.get("ocr_history", {"undo": [], "redo": []})
    fields(history, "undo redo")
    require(all(isinstance(stack, list) for stack in history.values()))
    require(len(history["undo"]) + len(history["redo"]) <= OCR_HISTORY_LIMIT)
    for stack in history.values():
        for entry in stack:
            fields(entry, "annotation notes")
            item = entry["annotation"]
            annotation_record(item, frames, project.get("taxonomy"))
            current = annotations[item["sample_id"]]
            require(supported_ocr(item) and supported_ocr(current) and
                    item["frame_id"] == current["frame_id"] and isinstance(entry["notes"], str))
            if item["review"] == "excluded":
                require(item["reason"] in (*OCR_EXCLUSIONS, "deleted"))
    reviews = project.get("ocr_reviews", [])
    require(isinstance(reviews, list))
    last = {}
    for event in reviews:
        fields(event, "sample_id revision review reason")
        key = event["sample_id"]
        item = annotations[key]
        integer(event["revision"], 1)
        require(supported_ocr(item) and last.get(key, 0) < event["revision"] <= item["revision"])
        last[key] = event["revision"]
        validate_review(event)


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
            if "taxonomy" in project:
                common += " taxonomy"
            if "ocr_notes" in project:
                common += " ocr_notes"
            if "ocr_history" in project:
                common += " ocr_history"
            if "ocr_reviews" in project:
                common += " ocr_reviews"
            if "permissions" in project:
                common += " permissions"
            if "split_plan" in project:
                common += " split_plan"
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
            with checking("invalid-provenance", "source", key):
                source_record(source)
            relative_path(project["paths"][key])
        videos = project.get("videos", {})
        require(isinstance(videos, dict) and videos.keys() <= sources.keys())
        for video in videos.values():
            video_record(video)
        positions = {}
        for frame in frames.values():
            fields(frame, "frame_id source_id sequence_id stream index time_ms width height duplicate_group")
            with checking("invalid-provenance", "frame", frame["frame_id"]):
                require(frame["source_id"] in sources)
            identifier(frame["sequence_id"])
            if frame["duplicate_group"] is not None:
                identifier(frame["duplicate_group"])
            for key in ("stream", "index", "time_ms", "width", "height"):
                integer(frame[key], int(key in ("width", "height")))
            position = (frame["source_id"], frame["stream"], frame["index"])
            if position in positions:
                raise RecordError("Duplicate frame. Check source, stream and index.",
                                  "duplicate-position", "frame", frame["frame_id"])
            positions[position] = frame
        if "permissions" in project:
            from dataset_studio.domain.provenance import validate_permissions

            with checking("invalid-authorization", "permissions"):
                validate_permissions(project["permissions"], sources, frames)
        if "taxonomy" in project:
            validate_taxonomy(project["taxonomy"])
        for item in annotations.values():
            with checking("invalid-metadata", "sample", item["sample_id"]):
                annotation_record(item, frames, project.get("taxonomy"))
        if "split_plan" in project:
            from dataset_studio.domain.splitting import validate_plan

            with checking("invalid-split", "split"):
                validate_plan(project["split_plan"], sources, frames, annotations)
        if version == 1:
            return
        validate_ocr_history(project, annotations, frames)
        notes = project.get("ocr_notes", {})
        require(isinstance(notes, dict))
        for sample, note in notes.items():
            require(supported_ocr(annotations[sample]) and isinstance(note, str))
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


def check_taxonomy_edits(before, after):
    taxonomy = after["taxonomy"]
    for group, entries in before["taxonomy"].items():
        require(entries.keys() <= taxonomy[group].keys(), "Retire taxonomy IDs instead of deleting them.")
        for key, entry in entries.items():
            require(not entry["retired"] or taxonomy[group][key] == entry,
                    "Retired taxonomy entries are read-only.")
    original = index(before["snapshot"]["annotations"], "sample_id")
    for item in after["snapshot"]["annotations"]:
        if supported_ocr(item):
            previous = original.get(item["sample_id"], {})
            for group, field in TAXONOMY_FIELDS.items():
                if previous.get(field) != item[field]:
                    require(not taxonomy[group][item[field]]["retired"],
                            "Choose an active taxonomy entry.")


def check_edits(before, after):
    """Save is append/update. Retain assigned identities, including exclusions."""
    from dataset_studio.domain.provenance import check_permissions
    from dataset_studio.domain.splitting import check_plan_edits

    decisions = before.get("frame_decisions", [])
    reviews = before.get("ocr_reviews", [])
    require(after.get("ocr_reviews", [])[:len(reviews)] == reviews,
            "Preserve OCR review history.")
    require(after.get("frame_decisions", [])[:len(decisions)] == decisions,
            "Preserve frame decisions. Append a new choice to undo a selection.")
    check_permissions(before, after)
    check_plan_edits(before, after)
    check_taxonomy_edits(before, after)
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
            if collection == "annotations" and not supported_ocr(old):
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
                if any(new[k] != old[k] for k in ("box", "payload", *TAXONOMY_FIELDS.values())):
                    excluded = (new["review"] == "excluded" and new["reason"] in OCR_EXCLUSIONS)
                    require(new["review"] == "pending" or excluded,
                            "Reset edited annotation to pending or explicitly exclude it.")
