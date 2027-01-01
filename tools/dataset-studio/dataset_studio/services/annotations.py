"""Commit decoded-pixel OCR regions through the normal workspace transaction."""

from uuid import uuid4

from dataset_studio.domain.project import OCR_EXCLUSIONS, SCHEMA, require, supported_ocr, validate_box
from dataset_studio.services.provenance import require_use


def editable(item, frame_id):
    return (item["frame_id"] == frame_id and supported_ocr(item) and
            (item["review"] != "excluded" or item["reason"] in OCR_EXCLUSIONS))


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


def commit(workspace, project, annotations, frame_id, sample_id):
    return workspace.save(dict(project, snapshot=dict(project["snapshot"], annotations=annotations),
                               progress=dict(frame_id=frame_id, sample_id=sample_id)))


def save_transcription(workspace, project, frame_id, sample_id, *, text, category_id, language,
                       layout_id, notes, exclusion=None):
    """Save a human draft or an explicit exclusion. Only None denotes missing text."""
    _, annotations = editable_annotations(project, frame_id)
    index = selected_index(annotations, frame_id, sample_id)
    old = annotations[index]
    require(exclusion is None or exclusion in OCR_EXCLUSIONS, "Choose an OCR exclusion reason.")
    require(text is None or isinstance(text, str), "Enter an exact transcription or leave it missing.")
    require(isinstance(notes, str), "Enter notes as text.")
    reason = exclusion or ("untranscribed" if text is None else None)
    annotations[index] = dict(old, revision=old["revision"] + 1, payload=dict(text=text),
                              category_id=category_id, language=language, layout_id=layout_id,
                              review="excluded" if exclusion else "pending", reason=reason)
    private = project.get("ocr_notes", {}).copy()
    if notes:
        private[sample_id] = notes
    else:
        private.pop(sample_id, None)
    return commit(workspace, dict(project, ocr_notes=private), annotations, frame_id, sample_id)


def save_region(workspace, project, frame_id, sample_id, box):
    """A missing ID creates a region. A missing box retires an existing ID."""
    frame, annotations = editable_annotations(project, frame_id)
    if box is not None:
        validate_box(box, frame["width"], frame["height"])
    if sample_id is None:
        require(box is not None, "Draw a box first.")
        sample_id = "sample-" + uuid4().hex
        annotations.append(dict(
            schema_version=SCHEMA, sample_id=sample_id, frame_id=frame_id, revision=1,
            box=list(box), category_id="unknown", language="unknown", layout_id="unknown",
            review="pending", reason="untranscribed", type="ocr", type_version=SCHEMA,
            payload=dict(text=None)))
    else:
        index = selected_index(annotations, frame_id, sample_id)
        old = annotations[index]
        updated = dict(old, revision=old["revision"] + 1)
        if box is None:
            updated.update(review="excluded", reason="deleted")
            sample_id = None
        else:
            updated.update(box=list(box), review="excluded" if old["review"] == "excluded" else "pending")
        annotations[index] = updated
    return commit(workspace, project, annotations, frame_id, sample_id)
