"""Record local attestations and resolve current permissions for validation."""

from copy import deepcopy
from uuid import uuid4

from dataset_studio.domain.project import SCOPES, identifier, index, require
from dataset_studio.domain.provenance import LABEL_SCOPES, active, utc_day


def open_revision(workspace, project_id, revision):
    project = workspace.open()
    snapshot = project["snapshot"]
    require(type(revision) is int and (snapshot["project_id"], snapshot["revision"]) ==
            (project_id, revision), "Project conflict. Reopen before continuing.")
    return project


def record(workspace, project_id, revision, source_id, *, status, reviewer, evidence,
           scope=(), labels=(), expires="unknown", sequence_id=None, transformations=None):
    """Replace the entire decision. No scope carries over from an earlier review."""
    project = open_revision(workspace, project_id, revision)
    sources = index(project["snapshot"]["sources"], "source_id")
    identifier(source_id)
    require(source_id in sources, "Unknown source ID. Check the project.")
    source = sources[source_id]
    history = project.setdefault("permissions", {}).setdefault(
        source_id, [dict(source=deepcopy(source), review=None)])
    if sequence_id is None and history[-1]["review"]:
        sequence_id = history[-1]["review"]["sequence_id"]
    require(isinstance(scope, (list, tuple)) and isinstance(labels, (list, tuple)),
            "Supply lists of permission codes.")
    rights = dict(decision_id="decision-" + uuid4().hex, status=status,
                  scope=list(scope), expires=expires)
    source.update(revision=source["revision"] + 1, authorization=rights)
    if transformations is not None:
        source["transformations"] = transformations
    review = dict(reviewer=reviewer, evidence=evidence, decided=utc_day(),
                  labels=list(labels), sequence_id=sequence_id)
    history.append(dict(source=deepcopy(source), review=review))
    return workspace.save(project)


def require_use(project, source_id, purpose):
    """Resolve and check one source in a freshly opened workspace."""
    source = next((s for s in project["snapshot"]["sources"] if s["source_id"] == source_id), None)
    require(source is not None, "Unknown source ID. Reopen the project.")
    check_source(project, source, purpose, utc_day())
    return source


def check_source(project, source, purpose, day):
    require(isinstance(purpose, str) and purpose in SCOPES, "Unknown permission purpose.")
    rights = source["authorization"]
    require(active(rights, day), "Check permission status and expiry before use.")
    history = project.get("permissions", {}).get(source["source_id"])
    if not history and purpose == "retain":
        require("retain" in rights["scope"], "Check retention permission before use.")
        return
    require(history and history[-1]["source"] == source,
            "Record an evidence-backed permission review before use.")
    review = history[-1]["review"]
    require(review["decided"] <= day, "Check the permission review date.")
    required = {purpose}
    if purpose in ("annotate", "evaluate"):
        required.update(("capture", "retain", "annotate"))
    if purpose in ("export", "redistribute"):
        required.update(SCOPES - {"redistribute"})
    require(required <= set(rights["scope"]), "Insufficient media permissions.")
    require(required & LABEL_SCOPES <= set(review["labels"]), "Insufficient label permissions.")


def export_lineage(workspace, project_id, revision, sample_ids, *, distribution):
    """Return only authorized 0.1.0 lineage, or raise without returning partial results."""
    project = open_revision(workspace, project_id, revision)
    return snapshot_lineage(project, sample_ids, distribution, utc_day())


def snapshot_lineage(project, sample_ids, distribution, day):
    require(distribution in ("local", "redistributable"), "Check the intended distribution.")
    require(isinstance(sample_ids, (list, tuple)) and sample_ids, "Select samples for validation.")
    snapshot = project["snapshot"]
    samples = index(snapshot["annotations"], "sample_id")
    frames = index(snapshot["frames"], "frame_id")
    sources = index(snapshot["sources"], "source_id")
    selected = {}
    for key in sample_ids:
        identifier(key)
        require(key in samples, "Unknown sample. Check the selected revision.")
        frame_id = samples[key]["frame_id"]
        selected[frame_id] = frames[frame_id]
    purpose = "export" if distribution == "local" else "redistribute"
    lineage = []
    for key in sorted({frame["source_id"] for frame in selected.values()}):
        source = sources[key]
        check_source(project, source, purpose, day)
        # The manifest has one scope for the combined media and label package.
        rights = source["authorization"]
        labels = project["permissions"][key][-1]["review"]["labels"]
        scope = [code for code in rights["scope"] if code not in LABEL_SCOPES or code in labels]
        lineage.append(dict(source, authorization=dict(rights, scope=scope)))
    return dict(snapshot_revision=snapshot["revision"], distribution=distribution, sources=lineage,
                frames=[selected[key] for key in sorted(selected)])
