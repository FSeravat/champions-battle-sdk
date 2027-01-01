"""Read-only coverage of reviewed OCR samples, independent of media and validation."""

from collections import Counter, defaultdict

from dataset_studio.domain.project import TAXONOMY_FIELDS, require
from dataset_studio.domain.provenance import utc_day
from dataset_studio.services.eligibility import Eligibility
from dataset_studio.services.provenance import open_revision


def _decisions(project):
    """Count recorded events separately from the current rows they affect."""
    return dict(
        frames=dict(Counter(d["choice"] for d in project.get("frame_decisions", []))),
        ocr=dict(Counter(d["review"] for d in project.get("ocr_reviews", []))),
        sources=dict(Counter(entry["source"]["authorization"]["status"]
                             for history in project.get("permissions", {}).values()
                             for entry in history if entry["review"] is not None)),
    )


def statistics(workspace, project_id, revision, *, distribution="local",
               min_category=1, min_language=1, min_layout=1, min_split=1):
    """Report counts and advisory gaps without saving or opening any media."""
    project = open_revision(workspace, project_id, revision)
    day = utc_day()
    return snapshot_statistics(project, Eligibility(project, distribution, day),
                               min_category, min_language, min_layout, min_split)


def snapshot_statistics(project, eligibility,
                        min_category, min_language, min_layout, min_split):
    distribution, day = eligibility.distribution, eligibility.day
    minimums = dict(categories=min_category, languages=min_language,
                    layouts=min_layout, splits=min_split)
    require(all(type(n) is int and n >= 0 for n in minimums.values()),
            "Use nonnegative integer coverage minimums.")
    snapshot = project["snapshot"]

    targets = {group: [key for key, entry in entries.items()
                       if key != "unknown" and not entry["retired"]]
               for group, entries in project["taxonomy"].items()}
    plan = project.get("split_plan")
    memberships = {}
    if plan and plan["distribution"] == distribution:
        memberships = plan["memberships"]
        targets["splits"] = plan["splitting"]["splits"]
    else:
        targets["splits"] = []
    coverage = {group: Counter(dict.fromkeys(keys, 0)) for group, keys in targets.items()}
    readiness = dict.fromkeys(("unsupported", "pending", "excluded", "excluded_frame",
                               "permission", "ready"), 0)
    blocked = defaultdict(list)
    reasons = Counter()
    for item in snapshot["annotations"]:
        state = eligibility.readiness(item)
        readiness[state] += 1
        if state != "ready":
            blocked[state].append(item["sample_id"])
            if state == "excluded":
                reasons[item["reason"]] += 1
            continue
        for group, field in TAXONOMY_FIELDS.items():
            coverage[group][item[field]] += 1
        coverage["splits"][memberships.get(item["sample_id"], "unassigned")] += 1

    gaps = []
    for group in sorted(targets):
        for key in sorted(targets[group]):
            count = coverage[group][key]
            if count < minimums[group]:
                gaps.append(dict(dimension=group, value=key, count=count, minimum=minimums[group]))

    sources = len(snapshot["sources"])
    frames = len(eligibility.frames)
    return dict(
        report_version=1, project_id=snapshot["project_id"], snapshot_revision=snapshot["revision"],
        distribution=distribution, permission_day=day,
        totals=dict(sources=sources, frames=frames, crops=len(snapshot["annotations"])),
        sources=dict(authorized=sources - len(eligibility.denied), unauthorized=len(eligibility.denied)),
        frames=dict(included=frames - len(eligibility.excluded), excluded=len(eligibility.excluded)),
        decisions=_decisions(project),
        exclusion_reasons=dict(frames=dict(Counter(eligibility.excluded.values())), crops=dict(reasons)),
        readiness=readiness, blocked={state: sorted(ids) for state, ids in blocked.items()},
        split_distribution=plan["distribution"] if plan else None,
        coverage={group: dict(counts) for group, counts in coverage.items()},
        minimums=minimums, gaps=gaps,
    )
