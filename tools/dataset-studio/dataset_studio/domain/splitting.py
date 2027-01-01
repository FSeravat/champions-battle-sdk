"""Private split definition and source independence constraints."""

from collections import defaultdict
from hashlib import sha256

from dataset_studio.domain.project import fields, integer, require

SPLITS = ("development", "validation", "holdout", "training")
RULE = "grouped"
VERSION = "0.1.0"


def policy(weights, seed, distribution):
    require(type(seed) is int and seed >= 0, "Use a nonnegative integer seed.")
    require(isinstance(weights, dict) and weights and weights.keys() <= set(SPLITS)
            and all(type(value) is int and value > 0 for value in weights.values()),
            "Request at least one known split with positive integer weights.")
    require(distribution in ("local", "redistributable"), "Check the intended distribution.")
    return dict(rule=RULE, version=VERSION, seed=seed,
                splits=[name for name in SPLITS if name in weights])


def validate_plan(plan, sources, frames, annotations):
    # Stale assignments must remain readable after edits or permission changes.
    fields(plan, "splitting weights distribution boundaries links memberships statistics group_counts")
    splitting = plan["splitting"]
    require(splitting == policy(plan["weights"], splitting["seed"], plan["distribution"]))
    boundaries = plan["boundaries"]
    require(isinstance(boundaries, dict))
    require(boundaries.keys() <= sources.keys() and all(type(v) is bool for v in boundaries.values()))
    require(isinstance(plan["links"], list))
    for link in plan["links"]:
        require(isinstance(link, list) and len(link) == 3 and link[0] in ("exact", "near")
                and link[1] in frames and link[2] in frames and link[1] < link[2])
    memberships = plan["memberships"]
    require(isinstance(memberships, dict))
    require(memberships.keys() <= annotations.keys())
    for key, name in memberships.items():
        source = frames[annotations[key]["frame_id"]]["source_id"]
        require(name in plan["weights"] and boundaries[source] == (name == "holdout"),
                "Invalid membership. Preserve the protected holdout boundary.")
    stats = plan["statistics"]
    fields(stats, "samples by_split")
    integer(stats["samples"], 1)
    for counts in (stats["by_split"], plan["group_counts"]):
        require(isinstance(counts, dict) and counts.keys() == plan["weights"].keys())
        for count in counts.values():
            integer(count, 1)


def check_plan_edits(before, after):
    old = before.get("split_plan", {})
    new = after.get("split_plan", {})
    require(old.get("boundaries", {}).items() <= new.get("boundaries", {}).items(),
            "Preserve both sides of the protected holdout boundary.")
    require(set(map(tuple, old.get("links", []))) <= set(map(tuple, new.get("links", []))),
            "Preserve reviewed duplicate links.")


def components(sources, frames, links):
    """Connect all sources, even through frames without eligible samples."""
    parent = {key: key for key in sources}

    def root(key):
        while key != parent[key]:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    def join(a, b):
        a, b = root(a), root(b)
        parent[max(a, b)] = min(a, b)

    seen = {}
    for key, source in sources.items():
        join(key, seen.setdefault(("digest", source["sha256"]), key))
    for frame in frames.values():
        key = frame["source_id"]
        for field in ("sequence_id", "duplicate_group"):
            if frame[field] is not None:
                join(key, seen.setdefault((field, frame[field]), key))
    for _, first, second in links:
        join(frames[first]["source_id"], frames[second]["source_id"])
    groups = defaultdict(list)
    for key in sorted(sources):
        groups[root(key)].append(key)
    return groups


def allocate(groups, weights, seed, boundaries):
    """Assign (source IDs, sample IDs) components. All comparisons use integer counts."""
    def rank(group):
        return sha256(f"{seed}:{group[0][0]}".encode("ascii")).digest()

    total = sum(len(samples) for _, samples in groups)
    scale = sum(weights.values())
    targets = {name: total * weight for name, weight in weights.items()}
    regular = [name for name in SPLITS if name in weights and name != "holdout"]
    held, other, free = [], [], []
    for group in groups:
        sides = {boundaries[key] for key in group[0] if key in boundaries}
        require(len(sides) <= 1, "Related sources cross the protected holdout. Review the evidence.")
        if not sides:
            free.append(group)
        elif True in sides:
            held.append(group)
        else:
            other.append(group)

    require(not held or "holdout" in weights, "Cannot remove a protected holdout.")
    require(not other or regular, "Cannot move previously exposed sources into holdout.")
    if "holdout" in weights:
        # Take large groups that fit, then consider the smallest overshoot.
        # Reserve at least one group for each requested non-holdout split.
        limit = len(free) - max(0, len(regular) - len(other))
        require(limit >= (0 if held else 1),
                "Protected boundaries leave too few independent groups. Add sources.")
        count = sum(len(samples) for _, samples in held)
        remaining = targets["holdout"] - count * scale
        deferred = []
        for group in sorted(free, key=lambda g: (-len(g[1]), rank(g))):
            cost = len(group[1]) * scale
            if limit and cost <= remaining:
                held.append(group)
                remaining -= cost
                limit -= 1
            else:
                deferred.append(group)
        if limit and deferred:
            smallest = min(deferred, key=lambda g: (len(g[1]), rank(g)))
            if not held or len(smallest[1]) * scale < 2 * remaining:
                held.append(smallest)
                deferred.remove(smallest)
        free = deferred
    other.extend(free)
    other.sort(key=lambda group: (-len(group[1]), rank(group)))
    assigned = [(group, "holdout") for group in held]
    counts = dict.fromkeys(regular, 0)
    for i, group in enumerate(other):
        empty = [name for name in regular if not counts[name]]
        candidates = empty if len(other) - i == len(empty) else regular
        name = max(candidates, key=lambda n: targets[n] - counts[n] * scale)
        counts[name] += len(group[1])
        assigned.append((group, name))
    return assigned
