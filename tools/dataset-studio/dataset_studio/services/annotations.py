"""Commit decoded-pixel OCR regions through the normal workspace transaction."""

from uuid import uuid4

from dataset_studio.domain.project import SCHEMA, require, supported_ocr, validate_box
from dataset_studio.services.provenance import require_use


def editable(item, frame_id):
    return item["frame_id"] == frame_id and supported_ocr(item) and item["review"] != "excluded"


def regions(project, frame_id):
    return {a["sample_id"]: tuple(a["box"]) for a in project["snapshot"]["annotations"]
            if editable(a, frame_id)}


def save_region(workspace, project, frame_id, sample_id, box):
    """A missing ID creates a region. A missing box retires an existing ID."""
    snapshot = project["snapshot"]
    frame = next((f for f in snapshot["frames"] if f["frame_id"] == frame_id), None)
    require(frame, "Unknown frame. Reopen the project.")
    require_use(project, frame["source_id"], "annotate")
    if box is not None:
        validate_box(box, frame["width"], frame["height"])
    annotations = snapshot["annotations"].copy()
    if sample_id is None:
        require(box is not None, "Draw a box first.")
        sample_id = "sample-" + uuid4().hex
        annotations.append(dict(
            schema_version=SCHEMA, sample_id=sample_id, frame_id=frame_id, revision=1,
            box=list(box), category_id="unknown", language="unknown", layout_id="unknown",
            review="pending", reason="untranscribed", type="ocr", type_version=SCHEMA,
            payload=dict(text=None)))
    else:
        index = next((i for i, a in enumerate(annotations) if a["sample_id"] == sample_id), None)
        require(index is not None and editable(annotations[index], frame_id),
                "Select an active OCR region on this frame.")
        old = annotations[index]
        updated = dict(old, revision=old["revision"] + 1)
        if box is None:
            updated.update(review="excluded", reason="deleted")
            sample_id = None
        else:
            updated.update(box=list(box), review="pending")
        annotations[index] = updated
    return workspace.save(dict(project, snapshot=dict(snapshot, annotations=annotations),
                               progress=dict(frame_id=frame_id, sample_id=sample_id)))
