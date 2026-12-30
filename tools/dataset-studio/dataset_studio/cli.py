"""Headless entry point. Keep desktop dependencies out of this module."""


import json
import sys

from dataset_studio.adapters.local import LocalMedia, LocalStore
from dataset_studio.domain.project import WorkspaceError, require
from dataset_studio.services.workspace import Workspace


def main(args):
    if args.command == "launch":
        print("Dataset Studio development scaffold ready (headless).")
        return 0

    try:
        workspace = Workspace(LocalStore(args.directory))
        if args.action == "create":
            project = workspace.create(args.name)
        elif args.action == "duplicate":
            project = workspace.duplicate(LocalStore(args.destination))
        elif args.action == "migrate":
            project = workspace.migrate()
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
        print(json.dumps(report))
        return 0
    except WorkspaceError as error:
        print(error, file=sys.stderr)
        return 1
