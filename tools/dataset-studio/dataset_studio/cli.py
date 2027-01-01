"""Headless entry point. Keep desktop dependencies out of this module."""

import json
import signal
import sys

from dataset_studio.adapters.headers import HeaderProbe
from dataset_studio.adapters.ffmpeg import FFmpeg
from dataset_studio.adapters.frames import FrameCache
from dataset_studio.adapters.local import LocalMedia, LocalStore
from dataset_studio.domain.project import WorkspaceError, fields, require
from dataset_studio.domain.splitting import SPLITS
from dataset_studio.services.catalog import FrameCatalog
from dataset_studio.services.extraction import Extraction
from dataset_studio.services.provenance import export_lineage, record
from dataset_studio.services.selection import FrameSelection
from dataset_studio.services.splitting import check_split, split
from dataset_studio.services.statistics import statistics
from dataset_studio.services.taxonomy import configure
from dataset_studio.services.validation import human_report, validate_dataset
from dataset_studio.services.videos import Videos
from dataset_studio.services.workspace import Workspace, unique_keys


def private_references():
    """Read one short JSON line without putting references on the command line."""
    try:
        data = sys.stdin.buffer.readline(4097)
        require(len(data) <= 4096)
        references = json.loads(data.decode("utf-8"), object_pairs_hook=unique_keys)
        fields(references, "reviewer evidence")
        return references
    except (WorkspaceError, ValueError, OSError, RecursionError):
        raise WorkspaceError("Supply reviewer and evidence references as one JSON line.") from None


def extract(workspace, args):
    worker = Extraction(workspace, LocalMedia(args.media_root), FFmpeg(args.ffmpeg),
                        FrameCache(args.directory))
    stopped = False
    last_percent = -1

    def cancel(*_):
        nonlocal stopped
        stopped = True

    def report(event):
        nonlocal last_percent
        if event["phase"] == "verify":
            percent = 100 * event["bytes_read"] // event["total_bytes"]
            if percent == last_percent:
                return
            last_percent = percent
        print(json.dumps(event), file=sys.stderr, flush=True)

    previous = signal.signal(signal.SIGINT, cancel)
    try:
        return worker.run(args.source_id, args.job_id, quota=args.quota_bytes,
                          interval_ms=args.interval_ms, timestamps_ms=args.timestamps_ms,
                          progress=report, cancelled=lambda: stopped)
    finally:
        signal.signal(signal.SIGINT, previous)


def main(args):
    try:
        workspace = Workspace(LocalStore(args.directory))
        results = None
        if args.action in ("stats", "validate", "split", "check-split"):
            if args.action in ("stats", "validate"):
                options = dict(distribution=args.distribution, min_category=args.min_category,
                               min_language=args.min_language, min_layout=args.min_layout,
                               min_split=args.min_split)
                if args.action == "validate":
                    report = validate_dataset(workspace, FrameCache(args.directory),
                                              args.project_id, args.revision, **options)
                    print(human_report(report) if args.human else json.dumps(report, sort_keys=True))
                    return 0 if report["approved"] else 1
                report = statistics(workspace, args.project_id, args.revision, **options)
            elif args.action == "split":
                weights = {name: getattr(args, name) for name in SPLITS
                           if getattr(args, name) is not None}
                report = split(workspace, args.project_id, args.revision, weights,
                               seed=args.seed, distribution=args.distribution,
                               exact=args.exact, near=args.near)
            else:
                report = check_split(workspace, args.project_id, args.revision)
            print(json.dumps(report, sort_keys=True))
            return 0
        if args.action in ("review-frames", "select-frame"):
            selection = FrameSelection(workspace, FrameCache(args.directory))
            if args.action == "review-frames":
                report = selection.review(args.source_id, offset=args.offset, limit=args.limit,
                                          max_distance=args.max_distance,
                                          min_sharpness=args.min_sharpness)
            else:
                report = selection.decide(args.project_id, args.revision, args.frame_id,
                                          args.choice, args.reason)
            print(json.dumps(report))
            return 0
        if args.action == "check-export":
            report = export_lineage(workspace, args.project_id, args.revision, args.sample_ids,
                                    distribution=args.distribution)
            print(json.dumps(report))
            return 0
        if args.action in ("frames", "inspect-frame"):
            catalog = FrameCatalog(workspace, FrameCache(args.directory))
            if args.action == "frames":
                report = catalog.page(source_id=args.source_id, start_ms=args.start_ms,
                                      end_ms=args.end_ms, state=args.state,
                                      offset=args.offset, limit=args.limit)
            else:
                report = catalog.inspect(args.frame_id)
            print(json.dumps(report))
            return 0
        if args.action == "create":
            project = workspace.create(args.name)
        elif args.action == "duplicate":
            project = workspace.duplicate(LocalStore(args.destination))
        elif args.action == "migrate":
            project = workspace.migrate()
        elif args.action == "review-source":
            project = record(workspace, args.project_id, args.revision, args.source_id,
                             status=args.status, scope=args.scope, labels=args.labels,
                             expires=args.expires, sequence_id=args.sequence_id,
                             transformations=args.transformations, **private_references())
        elif args.action == "taxonomy" and args.operation:
            project = configure(workspace, args.project_id, args.revision, args.operation,
                                args.group, args.key, getattr(args, "label", None))
        elif args.action == "extract":
            project, result = extract(workspace, args)
            results = [result]
        elif args.action in ("probe", "import", "relocate"):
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
        if args.action == "taxonomy":
            report["taxonomy"] = project["taxonomy"]
        if args.action == "open" and args.media_root:
            report["missing_sources"] = workspace.missing_sources(project, LocalMedia(args.media_root))
        if results is not None:
            report["results"] = results
        print(json.dumps(report))
        if results and any(item["status"] not in ("probed", "imported", "duplicate", "completed")
                           for item in results):
            return 1
        return 0
    except WorkspaceError as error:
        print(error, file=sys.stderr)
        return 1
