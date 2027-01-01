"""Generate and recheck splits from one reviewed workspace revision."""

from collections import Counter, defaultdict

from dataset_studio.domain.project import WorkspaceError, index, require, supported_ocr
from dataset_studio.domain.provenance import utc_day
from dataset_studio.domain.splitting import allocate, components, policy
from dataset_studio.services.provenance import check_source, open_revision


def _links(previous, frames, exact, near):
    links = set(map(tuple, previous.get("links", [])))
    for kind, pairs in (("exact", exact), ("near", near)):
        for pair in pairs:
            require(isinstance(pair, (list, tuple)) and len(pair) == 2
                    and all(isinstance(key, str) and key in frames for key in pair)
                    and pair[0] != pair[1], "Link two different known frame IDs.")
            links.add((kind, *sorted(pair)))
    return [list(link) for link in sorted(links)]


def _eligible(project, sources, frames, distribution):
    purpose = "export" if distribution == "local" else "redistribute"
    day = utc_day()
    denied = set()
    for key, source in sources.items():
        try:
            check_source(project, source, purpose, day)
        except WorkspaceError:
            denied.add(key)
    choices = {d["frame_id"]: d["choice"] for d in project.get("frame_decisions", [])}
    samples = defaultdict(list)
    gaps = Counter()
    for item in project["snapshot"]["annotations"]:
        frame = frames[item["frame_id"]]
        key = frame["source_id"]
        if not supported_ocr(item):
            gaps["unsupported"] += 1
        elif item["review"] != "verified":
            gaps[item["review"]] += 1
        elif choices.get(frame["frame_id"]) == "exclude":
            gaps["excluded_frame"] += 1
        elif key in denied:
            gaps["permission"] += 1
        else:
            samples[key].append(item["sample_id"])
    return samples, dict(sorted(gaps.items()))


def _generate(project, weights, seed, distribution, exact=(), near=()):
    splitting = policy(weights, seed, distribution)
    snapshot = project["snapshot"]
    sources = index(snapshot["sources"], "source_id")
    frames = index(snapshot["frames"], "frame_id")
    previous = project.get("split_plan", {})
    boundaries = previous.get("boundaries", {}).copy()
    links = _links(previous, frames, exact, near)
    eligible, gaps = _eligible(project, sources, frames, distribution)
    groups = []
    for keys in components(sources, frames, links).values():
        samples = [sample for key in keys for sample in eligible.get(key, ())]
        if samples:
            groups.append((keys, samples))
    require(len(groups) >= len(weights),
            f"Found {len(groups)} independent eligible groups for {len(weights)} splits. "
            f"Add reviewed sources or request fewer splits. Skipped samples: {gaps}.")

    memberships = {}
    group_counts = Counter()
    for (keys, samples), name in allocate(groups, weights, seed, boundaries):
        boundaries.update(dict.fromkeys(keys, name == "holdout"))
        memberships.update(dict.fromkeys(samples, name))
        group_counts[name] += 1
    stats = dict(samples=len(memberships), by_split=dict(Counter(memberships.values())))
    plan = dict(splitting=splitting, weights=weights, distribution=distribution,
                boundaries=boundaries, links=links, memberships=memberships,
                statistics=stats, group_counts=dict(group_counts))
    return plan, gaps


def _report(snapshot, plan, gaps):
    weights = plan["weights"]
    stats = plan["statistics"]
    approximate = any(count * sum(weights.values()) != stats["samples"] * weights[name]
                      for name, count in stats["by_split"].items())
    return dict(project_id=snapshot["project_id"], snapshot_revision=snapshot["revision"],
                splitting=plan["splitting"], weights=weights, distribution=plan["distribution"],
                memberships=plan["memberships"], statistics=stats, group_counts=plan["group_counts"],
                skipped=gaps, warnings=["grouped-proportions"] if approximate else [])


def split(workspace, project_id, revision, weights, *, seed, distribution="local",
          exact=(), near=()):
    project = open_revision(workspace, project_id, revision)
    plan, gaps = _generate(project, weights, seed, distribution, exact, near)
    if project.get("split_plan") != plan:
        project = workspace.save(dict(project, split_plan=plan))
    return _report(project["snapshot"], plan, gaps)


def check_split(workspace, project_id, revision):
    """Recompute eligibility and grouped assignments before consuming a saved plan."""
    project = open_revision(workspace, project_id, revision)
    plan = project.get("split_plan")
    require(plan, "Generate a split first.")
    expected, gaps = _generate(project, plan["weights"], plan["splitting"]["seed"],
                               plan["distribution"])
    require(expected == plan, "Split is inconsistent with current data or permissions. Regenerate.")
    return _report(project["snapshot"], plan, gaps)
