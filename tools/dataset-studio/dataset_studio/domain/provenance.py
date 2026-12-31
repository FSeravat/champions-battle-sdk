"""Private, append-only source decisions. The snapshot carries only the public record."""

from datetime import UTC, datetime

from dataset_studio.domain.project import (
    SCOPES, calendar_day, fields, identifier, index, require, source_record,
)

LABEL_SCOPES = {"evaluate", "export", "redistribute"}


def utc_day():
    return datetime.now(UTC).date().isoformat()


def active(rights, day):
    end = rights["expires"]
    return (rights["status"] == "granted" and
            (end == "never" or end != "unknown" and day < end))


def validate_permissions(permissions, sources, frames):
    require(isinstance(permissions, dict) and permissions.keys() <= sources.keys())
    for key, history in permissions.items():
        require(isinstance(history, list) and len(history) >= 2)
        previous = None
        decisions = set()
        for entry in history:
            fields(entry, "source review")
            source = entry["source"]
            source_record(source)
            require(all(source[k] == sources[key][k] for k in
                        ("source_id", "sha256", "origin", "created")))
            rights = source["authorization"]
            require(rights["decision_id"] not in decisions, "Use a new decision ID.")
            decisions.add(rights["decision_id"])
            review = entry["review"]
            if previous is None:
                # Preserve the initial import or legacy state without inventing evidence.
                require(review is None)
            else:
                require(source["revision"] == previous["revision"] + 1)
                fields(review, "reviewer evidence decided labels sequence_id")
                for name in ("reviewer", "evidence"):
                    identifier(review[name])
                    require(review[name] != "unknown", "Supply private review references.")
                calendar_day(review["decided"])
                labels = review["labels"]
                require(isinstance(labels, list) and len(labels) == len(set(labels))
                        and set(labels) <= LABEL_SCOPES)
                if review["sequence_id"] is not None:
                    identifier(review["sequence_id"])
                if rights["status"] != "granted":
                    require(not rights["scope"] and not labels)
            previous = source
        require(previous == sources[key], "Source decision differs from its audit history.")
    for frame in frames.values():
        history = permissions.get(frame["source_id"])
        if history:
            sequence = history[-1]["review"]["sequence_id"]
            require(sequence is None or frame["sequence_id"] == sequence,
                    "Preserve the existing sequence group.")


def check_permissions(before, after):
    old = before.get("permissions", {})
    new = after.get("permissions", {})
    require(old.keys() <= new.keys(), "Preserve the permission history.")
    original = index(before["snapshot"]["sources"], "source_id")
    current = index(after["snapshot"]["sources"], "source_id")
    for key, history in new.items():
        require(key in original)
        prefix = old.get(key, [dict(source=original[key], review=None)])
        require(history[:len(prefix)] == prefix and len(history) <= len(prefix) + 1,
                "Preserve prior decisions and record one update at a time.")
    for key, source in original.items():
        if key not in new and key in current:
            require(current[key] == source, "Record a permission review for source changes.")
