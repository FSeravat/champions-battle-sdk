"""Commit decoded-pixel OCR regions through the normal workspace transaction."""

from uuid import uuid4

from dataset_studio.domain.project import (
    OCR_EXCLUSIONS, OCR_HISTORY_LIMIT, SCHEMA, require, supported_ocr, validate_box,
)
from dataset_studio.services.provenance import require_use


def editable(item, frame_id):
    return (item["frame_id"] == frame_id and supported_ocr(item) and
            (item["review"] != "excluded" or item["reason"] in OCR_EXCLUSIONS))


def reviewed(item, event):
    return (item["review"] == "verified" and event is not None
            and event["review"] == "verified" and event["revision"] == item["revision"])


def can_verify(project, item):
    if item["review"] == "excluded" or item["reason"] is not None or item["payload"]["text"] is None:
        return False
    event = next((e for e in reversed(project.get("ocr_reviews", []))
                  if e["sample_id"] == item["sample_id"]), None)
    return not reviewed(item, event)


def regions(project, frame_id):
    return {a["sample_id"]: tuple(a["box"]) for a in project["snapshot"]["annotations"]
            if editable(a, frame_id)}


def editable_annotations(project, frame_id):
    snapshot = project["snapshot"]
    frame = next((f for f in snapshot["frames"] if f["frame_id"] == frame_id), None)
    require(frame, "Unknown frame. Reopen the project.")
    require_use(project, frame["source_id"], "annotate")
    return frame, snapshot["annotations"].copy()


def selected_index(annotations, frame_id, sample_id):
    index = next((i for i, a in enumerate(annotations) if a["sample_id"] == sample_id), None)
    require(index is not None and editable(annotations[index], frame_id),
            "Select an active OCR region on this frame.")
    return index


def history_index(project, frame_id, action):
    stack = project.get("ocr_history", {}).get(action, [])
    return next((i for i in reversed(range(len(stack)))
                 if stack[i]["annotation"]["frame_id"] == frame_id), None)


def commit(workspace, project, annotations, index, updated, *, notes=None, action="edit"):
    """Move history, review decisions, private notes and cursor in one transaction."""
    key, frame_id = updated["sample_id"], updated["frame_id"]
    private = project.get("ocr_notes", {}).copy()
    previous = annotations[index] if index < len(annotations) else None
    # A private notes-only change must not detach a verified row from its review.
    if (action != "verify" and updated["review"] == "verified"
            and previous == dict(updated, revision=updated["revision"] - 1)):
        updated = previous
    # Undo creation by retiring the same ID. The workspace never removes records.
    inverse = previous or dict(updated, review="excluded", reason="deleted")
    entry = dict(annotation=inverse, notes=private.get(key, ""))
    history = {name: project.get("ocr_history", {}).get(name, []).copy() for name in ("undo", "redo")}
    if action in ("undo", "redo"):
        history[action].pop(history_index(project, frame_id, action))
        history["redo" if action == "undo" else "undo"].append(entry)
    else:
        history["redo"].clear()
        if action == "edit":
            history["undo"].append(entry)
            history["undo"] = history["undo"][-OCR_HISTORY_LIMIT:]
    if notes is not None:
        if notes:
            private[key] = notes
        else:
            private.pop(key, None)
    reviews = project.get("ocr_reviews", []).copy()
    if action == "verify" or not previous or any(previous[k] != updated[k] for k in ("review", "reason")):
        reviews.append({k: updated[k] for k in ("sample_id", "revision", "review", "reason")})
    annotations[index:index + 1] = [updated]
    progress = dict(frame_id=frame_id, sample_id=key if editable(updated, frame_id) else None)
    return workspace.save(dict(project, snapshot=dict(project["snapshot"], annotations=annotations),
                               progress=progress, ocr_history=history, ocr_reviews=reviews, ocr_notes=private))


def replay(workspace, project, frame_id, *, action):
    """Replay the last edit on this frame, regardless of the current selection."""
    require(action in ("undo", "redo"))
    position = history_index(project, frame_id, action)
    require(position is not None, "No edits available on this frame.")
    entry = project["ocr_history"][action][position]
    target = entry["annotation"]
    _, annotations = editable_annotations(project, frame_id)
    index = next(i for i, item in enumerate(annotations) if item["sample_id"] == target["sample_id"])
    current = annotations[index]
    require(editable(current, frame_id) or current["reason"] == "deleted")
    updated = dict(target, revision=current["revision"] + 1)
    # Keep a current approval only for a notes-only edit. Never reinstate an old one.
    if updated["review"] == "verified" and updated != dict(current, revision=updated["revision"]):
        updated["review"] = "pending"
    return commit(workspace, project, annotations, index, updated, notes=entry["notes"], action=action)


def verify(workspace, project, frame_id, sample_id):
    """Human confirmation of an already committed transcription, without accepting edits."""
    _, annotations = editable_annotations(project, frame_id)
    index = selected_index(annotations, frame_id, sample_id)
    old = annotations[index]
    require(can_verify(project, old),
            "Resolve the pending transcription and save before verifying.")
    updated = dict(old, revision=old["revision"] + 1, review="verified")
    return commit(workspace, project, annotations, index, updated, action="verify")


def save_transcription(workspace, project, frame_id, sample_id, *, text, category_id, language,
                       layout_id, notes, exclusion=None):
    """Save a human draft or an explicit exclusion. Only None denotes missing text."""
    _, annotations = editable_annotations(project, frame_id)
    index = selected_index(annotations, frame_id, sample_id)
    old = annotations[index]
    require(exclusion is None or exclusion in OCR_EXCLUSIONS, "Choose an OCR exclusion reason.")
    require(text is None or isinstance(text, str), "Enter an exact transcription or leave it missing.")
    require(isinstance(notes, str), "Enter notes as text.")
    updated = dict(old, payload=dict(text=text), category_id=category_id, language=language,
                   layout_id=layout_id)
    if exclusion:
        updated.update(review="excluded", reason=exclusion)
    elif updated != old or old["review"] == "excluded":
        reason = "untranscribed" if text is None else None
        if old["review"] == "pending" and text == old["payload"]["text"]:
            reason = old["reason"]
        updated.update(review="pending", reason=reason)
    updated["revision"] += 1
    return commit(workspace, project, annotations, index, updated, notes=notes)


def save_region(workspace, project, frame_id, sample_id, box):
    """A missing ID creates a region. A missing box retires an existing ID."""
    frame, annotations = editable_annotations(project, frame_id)
    if box is not None:
        validate_box(box, frame["width"], frame["height"])
    if sample_id is None:
        require(box is not None, "Draw a box first.")
        sample_id = "sample-" + uuid4().hex
        index = len(annotations)
        updated = dict(
            schema_version=SCHEMA, sample_id=sample_id, frame_id=frame_id, revision=1,
            box=list(box), category_id="unknown", language="unknown", layout_id="unknown",
            review="pending", reason="untranscribed", type="ocr", type_version=SCHEMA,
            payload=dict(text=None))
    else:
        index = selected_index(annotations, frame_id, sample_id)
        old = annotations[index]
        updated = dict(old, revision=old["revision"] + 1)
        if box is None:
            updated.update(review="excluded", reason="deleted")
        else:
            updated.update(box=list(box), review="excluded" if old["review"] == "excluded" else "pending")
    return commit(workspace, project, annotations, index, updated)
