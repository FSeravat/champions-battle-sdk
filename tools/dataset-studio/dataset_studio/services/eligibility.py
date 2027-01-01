"""Shared metadata checks for reporting and splitting one workspace revision."""

from dataset_studio.domain.project import WorkspaceError, index, require, supported_ocr
from dataset_studio.services.provenance import check_source


class Eligibility:
    def __init__(self, project, distribution, day):
        require(distribution in ("local", "redistributable"), "Check the intended distribution.")
        self.distribution = distribution
        self.day = day
        purpose = "export" if distribution == "local" else "redistribute"
        snapshot = project["snapshot"]
        self.frames = index(snapshot["frames"], "frame_id")
        self.denied = set()
        for source in snapshot["sources"]:
            try:
                check_source(project, source, purpose, day)
            except WorkspaceError:
                self.denied.add(source["source_id"])
        latest = {d["frame_id"]: d for d in project.get("frame_decisions", [])}
        self.excluded = {key: d["reason"] for key, d in latest.items() if d["choice"] == "exclude"}

    def readiness(self, item):
        """Return the first blocker so the counts partition all annotation rows."""
        if not supported_ocr(item):
            return "unsupported"
        if item["review"] != "verified":
            return item["review"]
        if item["frame_id"] in self.excluded:
            return "excluded_frame"
        if self.frames[item["frame_id"]]["source_id"] in self.denied:
            return "permission"
        return "ready"
