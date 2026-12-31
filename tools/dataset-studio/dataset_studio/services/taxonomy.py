"""Change one project display label or choice in a revision-checked transaction."""

from dataset_studio.domain.project import TAXONOMY_FIELDS, require
from dataset_studio.services.workspace import Workspace


def configure(workspace: Workspace, project_id, revision, operation, group, key, label=None):
    project = workspace.open()
    snapshot = project["snapshot"]
    require((project_id, revision) == (snapshot["project_id"], snapshot["revision"]),
            "Project conflict. Reopen before saving.")
    require(group in TAXONOMY_FIELDS and isinstance(key, str), "Check taxonomy group and ID.")
    require(key != "unknown", "Keep the reserved unknown value.")
    entries = project["taxonomy"][group]
    if operation == "add":
        require(key not in entries, "Duplicate taxonomy ID. Choose a new ID.")
        entries[key] = dict(label=label, retired=False)
    else:
        require(key in entries and not entries[key]["retired"], "Choose an active taxonomy entry.")
        if operation == "rename":
            entries[key]["label"] = label
        else:
            require(operation == "retire" and label is None, "Check taxonomy operation.")
            entries[key]["retired"] = True
    return workspace.save(project)
