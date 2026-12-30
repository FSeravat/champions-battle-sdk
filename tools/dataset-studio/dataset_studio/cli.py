"""Headless entry point. Keep desktop dependencies out of this module."""


import json
import sys

from dataset_studio.adapters.headers import HeaderProbe
from dataset_studio.adapters.local import LocalMedia, LocalStore
from dataset_studio.domain.project import WorkspaceError, require
from dataset_studio.services.videos import Videos
from dataset_studio.services.workspace import Workspace

# ADR 015 requires owner approval before enabling ingestion.
REGISTRATION_APPROVED = False


def main(args):
    if args.command == "launch":
        print("Dataset Studio development scaffold ready (headless).")
        return 0

    try:
        workspace = Workspace(LocalStore(args.directory))
        results = None
        if args.action == "create":
            project = workspace.create(args.name)
        elif args.action == "duplicate":
            project = workspace.duplicate(LocalStore(args.destination))
        elif args.action == "migrate":
            project = workspace.migrate()
        elif args.action in ("probe", "import", "relocate"):
            require(args.action == "probe" or REGISTRATION_APPROVED,
                    "Registration pending approval. Use project probe for metadata only.")
            videos = Videos(workspace, LocalMedia(args.media_root), HeaderProbe())
            if args.action == "probe":
                project, results = videos.inspect(args.paths)
            elif args.action == "import":
                project, results = videos.register(
                    args.paths, origin=args.origin, created=args.created,
                    retain_decision=args.retain_decision, expires=args.expires)
            else:
                project = videos.relocate(args.source_id, args.path)
        else:
            project = workspace.open()
            if args.action == "save-progress":
                snapshot = project["snapshot"]
                require((snapshot["project_id"], snapshot["revision"]) ==
                        (args.project_id, args.revision), "Project conflict. Reopen before saving.")
                project["progress"] = dict(frame_id=args.frame_id, sample_id=args.sample_id)
                project = workspace.save(project)

        snapshot = project["snapshot"]
        report = {key: snapshot[key] for key in ("project_id", "revision")}
        report.update({key: len(snapshot[key]) for key in ("sources", "frames", "annotations")})
        report["progress"] = project["progress"]
        report["jobs"] = {key: job["status"] for key, job in project["jobs"].items()}
        if args.action == "open" and args.media_root:
            report["missing_sources"] = workspace.missing_sources(project, LocalMedia(args.media_root))
        if results is not None:
            report["results"] = results
        print(json.dumps(report))
        if results and any(item["status"] not in ("probed", "imported", "duplicate")
                           for item in results):
            return 1
        return 0
    except WorkspaceError as error:
        print(error, file=sys.stderr)
        return 1
