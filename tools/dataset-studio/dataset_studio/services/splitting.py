"""Generate and recheck splits from one reviewed workspace revision."""

from collections import Counter, defaultdict

from dataset_studio.domain.project import index, require
from dataset_studio.domain.provenance import utc_day
from dataset_studio.domain.splitting import allocate, components, policy
from dataset_studio.services.eligibility import Eligibility
from dataset_studio.services.provenance import open_revision


def _links(previous, frames, exact, near):
    links = set(map(tuple, previous.get("links", [])))
    for kind, pairs in (("exact", exact), ("near", near)):
        for pair in pairs:
            require(isinstance(pair, (list, tuple)) and len(pair) == 2
                    and all(isinstance(key, str) and key in frames for key in pair)
                    and pair[0] != pair[1], "Link two different known frame IDs.")
            links.add((kind, *sorted(pair)))
    return [list(link) for link in sorted(links)]


def _eligible(project, eligibility):
    samples = defaultdict(list)
    gaps = Counter()
    for item in project["snapshot"]["annotations"]:
        state = eligibility.readiness(item)
        if state == "ready":
            frame = eligibility.frames[item["frame_id"]]
            samples[frame["source_id"]].append(item["sample_id"])
        else:
            gaps[state] += 1
    return samples, dict(sorted(gaps.items()))


def _generate(project, weights, seed, eligibility, exact=(), near=()):
    distribution = eligibility.distribution
    splitting = policy(weights, seed, distribution)
    snapshot = project["snapshot"]
    sources = index(snapshot["sources"], "source_id")
    frames = eligibility.frames
    previous = project.get("split_plan", {})
    boundaries = previous.get("boundaries", {}).copy()
    links = _links(previous, frames, exact, near)
    eligible, gaps = _eligible(project, eligibility)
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
    eligibility = Eligibility(project, distribution, utc_day())
    plan, gaps = _generate(project, weights, seed, eligibility, exact, near)
    if project.get("split_plan") != plan:
        project = workspace.save(dict(project, split_plan=plan))
    return _report(project["snapshot"], plan, gaps)


def check_split(workspace, project_id, revision):
    """Recompute eligibility and grouped assignments before consuming a saved plan."""
    project = open_revision(workspace, project_id, revision)
    distribution = project.get("split_plan", {}).get("distribution", "local")
    return check_snapshot_split(project, Eligibility(project, distribution, utc_day()))


def check_snapshot_split(project, eligibility):
    plan = project.get("split_plan")
    require(plan, "Generate a split first.")
    require(plan["distribution"] == eligibility.distribution, "Regenerate for the requested distribution.")
    expected, gaps = _generate(project, plan["weights"], plan["splitting"]["seed"], eligibility)
    require(expected == plan, "Split is inconsistent with current data or permissions. Regenerate.")
    return _report(project["snapshot"], plan, gaps)
