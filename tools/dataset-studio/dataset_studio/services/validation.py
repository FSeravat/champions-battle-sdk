"""Read-only pre-export checks over one workspace revision, permission day and pixel pass."""

from collections import defaultdict
from hashlib import sha256

from dataset_studio.domain.project import RecordError, WorkspaceError, index, require, supported_ocr
from dataset_studio.domain.provenance import utc_day
from dataset_studio.domain.splitting import components
from dataset_studio.domain.video import supported_size
from dataset_studio.services.annotations import reviewed
from dataset_studio.services.eligibility import Eligibility
from dataset_studio.services.selection import DEFAULT_DISTANCE, grid_distance, measure
from dataset_studio.services.splitting import check_snapshot_split
from dataset_studio.services.statistics import snapshot_statistics
from dataset_studio.services.workspace import encode

POLICY = "reviewed-ocr"
VERSION = "0.1.0"
STALE = "Missing, failed or stale approval. Validate the current dataset again."
FIXES = {
    "invalid-metadata": "Check schema versions, IDs, references and configured taxonomy or restore a backup.",
    "duplicate-id": "Restore one current record per ID.",
    "duplicate-position": "Keep one frame per source, stream and presentation index.",
    "invalid-box": "Redraw the box within the original decoded dimensions and verify again.",
    "invalid-provenance": "Restore the source digest, origin, creation date and frame lineage.",
    "invalid-authorization": "Restore consistent permission history and record a current grant with evidence.",
    "invalid-split": "Restore a valid plan and preserve protected holdout boundaries.",
    "empty-dataset": "Include at least one authorized, verified OCR crop.",
    "missing-label": "Annotate the frame or exclude it. Resolve missing text before verification.",
    "unsupported-annotation": "Exclude this frame or use a compatible annotation reader.",
    "unreviewed": "Save a resolved draft and have a human verify the saved transcription.",
    "missing-image": "Replay extraction to restore the cached frame.",
    "invalid-image": "Repair cache access and replay extraction with the original dimensions.",
    "missing-split": "Generate a grouped split for this distribution.",
    "stale-split": "Review eligibility, then regenerate the split for this distribution.",
    "split-leakage": "Keep connected sources together and preserve the holdout boundary.",
    "exact-leakage": "Exclude repeated images or group their frames with --exact and regenerate.",
    "visual-leakage": "Inspect similar images, exclude repeats or group frames with --near and regenerate.",
    "exact-duplicate": "Review identical pixels within the split and exclude redundant examples.",
    "visual-duplicate": "Inspect similar images within the split for redundant examples.",
    "coverage-gap": "Add reviewed examples or revisit the advisory coverage target.",
    "grouped-proportions": "Inspect actual split counts and add independent sources if needed.",
}
WARNINGS = {"coverage-gap", "exact-duplicate", "visual-duplicate", "grouped-proportions"}


def finding(code, kind, *keys, **details):
    return dict(code=code, kind=kind, ids=list(keys), fix=FIXES[code], **details)


def check_groups(project, frames, findings):
    plan = project["split_plan"]
    snapshot = project["snapshot"]
    sources = index(snapshot["sources"], "source_id")
    assignments = defaultdict(set)
    for row in snapshot["annotations"]:
        split = plan["memberships"].get(row["sample_id"])
        if split:
            assignments[frames[row["frame_id"]]["source_id"]].add(split)
    boundaries = plan["boundaries"]
    for group in components(sources, frames, plan["links"]).values():
        splits = {name for key in group for name in assignments[key]}
        sides = {boundaries[key] for key in group if key in boundaries}
        if len(splits) > 1 or len(sides) > 1:
            findings.append(finding("split-leakage", "source", *group))


class Duplicates:
    """Keep compact grids, never decoded frames. Report a witness per matching split."""

    def __init__(self):
        self.exact = defaultdict(dict)
        self.grids = defaultdict(list)

    def inspect(self, kind, key, split, rgb, width, height, findings):
        features = measure(rgb, width, height)
        shape = kind, width, height
        matches = self.exact[shape, features.digest]
        for other, previous in matches.items():
            code = "exact-duplicate" if split == other else "exact-leakage"
            findings.append(finding(code, kind, previous, key))
        if split not in matches:
            means = bytes(features.means)
            # Mean difference lower-bounds mean absolute difference. Search all
            # possible buckets, including non-anchor matches across sources.
            average = sum(means) // len(means)
            seen = set(matches)
            for level in range(average - DEFAULT_DISTANCE, average + DEFAULT_DISTANCE + 1):
                for other, previous, grid in self.grids.get((shape, level), ()):
                    if other not in seen and grid_distance(means, grid) <= DEFAULT_DISTANCE:
                        code = "visual-duplicate" if split == other else "visual-leakage"
                        findings.append(finding(code, kind, previous, key))
                        seen.add(other)
            self.grids[shape, average].append((split, key, means))
            matches[split] = key
        return features.digest


def crop(rgb, stride, box):
    left, top, right, bottom = box
    view = memoryview(rgb)
    return b"".join(view[y * stride + left * 3:y * stride + right * 3] for y in range(top, bottom))


def inspect_pixels(images, frames, rows, memberships, findings, digest, fingerprints, check):
    duplicates = Duplicates()
    states = {frame["frame_id"]: state for frame, _, state in images.assets(frames)}
    for frame in frames:
        check()
        key = frame["frame_id"]
        state = states.get(key, "missing")
        width, height = frame["width"], frame["height"]
        if state == "missing":
            findings.append(finding("missing-image", "frame", key))
            continue
        try:
            require(state == "ready" and supported_size(width, height))
            rgb = images.pixels(frame)
            require(len(rgb) == width * height * 3)
        except (WorkspaceError, OSError):
            findings.append(finding("invalid-image", "frame", key))
            continue
        samples = [row for row in rows[key] if row["sample_id"] in memberships]
        if not samples:
            continue
        split = memberships[samples[0]["sample_id"]]
        fingerprint = duplicates.inspect("frame", key, split, rgb, width, height, findings)
        if fingerprints is not None:
            fingerprints[key] = fingerprint
        digest.update(bytes.fromhex(fingerprint))
        for sample in samples:
            check()
            sample_id = sample["sample_id"]
            left, top, right, bottom = sample["box"]
            full = sample["box"] == [0, 0, width, height]
            pixels = rgb if full else crop(rgb, width * 3, sample["box"])
            duplicates.inspect("sample", sample_id, memberships[sample_id], pixels,
                               right - left, bottom - top, findings)
            del pixels
        del rgb


def candidates(project, eligibility, findings):
    snapshot = project["snapshot"]
    reviews = {event["sample_id"]: event for event in project.get("ocr_reviews", [])}
    rows = defaultdict(list)
    annotated = set()
    for item in sorted(snapshot["annotations"], key=lambda row: row["sample_id"]):
        frame, key = item["frame_id"], item["sample_id"]
        annotated.add(frame)
        if frame in eligibility.excluded or item["review"] == "excluded":
            continue
        rows[frame].append(item)
        if not supported_ocr(item):
            findings.append(finding("unsupported-annotation", "sample", key))
            continue
        if item["payload"]["text"] is None:
            findings.append(finding("missing-label", "sample", key))
        if not reviewed(item, reviews.get(key)):
            findings.append(finding("unreviewed", "sample", key))

    sources = index(snapshot["sources"], "source_id")
    denied = set()
    frames = []
    for key, frame in sorted(eligibility.frames.items()):
        if key in eligibility.excluded or (key in annotated and key not in rows):
            continue
        if key not in annotated:
            findings.append(finding("missing-label", "frame", key))
        source = frame["source_id"]
        if source in eligibility.denied:
            denied.add(source)
        elif sources[source]["created"] > eligibility.day:
            findings.append(finding("invalid-provenance", "source", source))
        else:
            frames.append(frame)
    for source in sorted(denied):
        findings.append(finding("invalid-authorization", "source", source))
    return frames, rows


def _new_report(distribution):
    require(distribution in ("local", "redistributable"), "Check the intended distribution.")
    return dict(report_version=1, policy=POLICY, version=VERSION, checked_on=utc_day(),
                distribution=distribution, approved=False, errors=[], warnings=[],
                warning_policy="advisory", visual_distance=DEFAULT_DISTANCE)


def validate_dataset(workspace, images, project_id, revision, *, distribution="local",
                     min_category=1, min_language=1, min_layout=1, min_split=1):
    report = _new_report(distribution)
    try:
        project = workspace.open()
    except RecordError as error:
        keys = [error.key] if error.key is not None else []
        report["errors"].append(finding(error.code, error.kind, *keys))
        return report
    except WorkspaceError:
        report["errors"].append(finding("invalid-metadata", "project"))
        return report

    return _validate_snapshot(project, images, project_id, revision, report,
                              min_category, min_language, min_layout, min_split)


def revalidate(project, images, approval, check):
    """Bind the exact report to a fresh snapshot and keep frame hashes for the encoder."""
    require(isinstance(approval, dict) and approval.get("approved") is True and
            isinstance(approval.get("minimums"), dict), STALE)
    limits = approval["minimums"]
    fingerprints = {}
    report = _new_report(approval.get("distribution"))
    fresh = _validate_snapshot(project, images, approval.get("project_id"),
                               approval.get("snapshot_revision"), report,
                               limits.get("categories"), limits.get("languages"),
                               limits.get("layouts"), limits.get("splits"), fingerprints, check)
    require(fresh["approved"] and fresh == approval, STALE)
    return fresh, fingerprints


def _validate_snapshot(project, images, project_id, revision, report, min_category, min_language,
                       min_layout, min_split, fingerprints=None, check=lambda: None):
    day, distribution = report["checked_on"], report["distribution"]
    snapshot = project["snapshot"]
    require(type(revision) is int and (project_id, revision) ==
            (snapshot["project_id"], snapshot["revision"]), "Project conflict. Reopen before continuing.")
    eligibility = Eligibility(project, distribution, day)
    stats = snapshot_statistics(project, eligibility, min_category, min_language, min_layout, min_split)
    report.update(project_id=project_id, snapshot_revision=revision, minimums=stats["minimums"],
                  coverage=stats["coverage"])
    findings = []
    if not stats["readiness"]["ready"]:
        findings.append(finding("empty-dataset", "project", project_id))
    frames, rows = candidates(project, eligibility, findings)
    plan = project.get("split_plan")
    if plan:
        check_groups(project, eligibility.frames, findings)
        try:
            checked = check_snapshot_split(project, eligibility)
        except WorkspaceError:
            findings.append(finding("stale-split", "project", project_id))
        else:
            for code in checked["warnings"]:
                findings.append(finding(code, "project", project_id))
    else:
        findings.append(finding("missing-split", "project", project_id))

    digest = sha256(encode(project))
    digest.update(encode(report))
    inspect_pixels(images, frames, rows, plan["memberships"] if plan else {}, findings, digest,
                   fingerprints, check)
    for gap in stats["gaps"]:
        findings.append(finding("coverage-gap", gap["dimension"], gap["value"],
                                count=gap["count"], minimum=gap["minimum"]))
    for item in findings:
        report["warnings" if item["code"] in WARNINGS else "errors"].append(item)
    if not report["errors"]:
        report.update(approved=True, input_sha256=digest.hexdigest(),
                      validation=dict(snapshot_revision=revision, policy=POLICY, version=VERSION,
                                      checked_on=day, errors=0,
                                      warnings=sorted({item["code"] for item in report["warnings"]})))
    return report


def human_report(report):
    status = "APPROVED" if report["approved"] else "BLOCKED"
    lines = [f"{status} {report['distribution']} | {report['policy']} {report['version']} "
             f"| {report['checked_on']} | warnings are advisory"]
    if "snapshot_revision" in report:
        lines.append(f"{report['project_id']} revision {report['snapshot_revision']}")
        lines.append("Minimums " + ", ".join(f"{k}={v}" for k, v in report["minimums"].items()))
    for severity in ("errors", "warnings"):
        for item in report[severity]:
            count = f" ({item['count']}/{item['minimum']})" if "count" in item else ""
            lines.append(f"{severity[:-1].upper()} {item['code']} {item['kind']} "
                         f"{', '.join(item['ids'])}{count} - {item['fix']}")
    return "\n".join(lines)
