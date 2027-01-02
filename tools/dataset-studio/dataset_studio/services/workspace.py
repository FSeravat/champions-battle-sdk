"""Shared project operations. No paths or media access without an explicit adapter."""

from contextlib import AbstractContextManager, contextmanager
import json
from typing import Protocol
from uuid import uuid4

from dataset_studio.domain.project import (
    FORMAT, SCHEMA, WorkspaceError, check_edits, require, seed_taxonomy, validate,
)

MAX_BYTES = 16 * 1024 * 1024
LIMIT_ERROR = "Project exceeds 16 MiB. Split the project before saving."
INVALID = "Invalid project data. Check the format or restore a backup."


class Store(Protocol):
    def locked(self) -> AbstractContextManager: ...
    def read(self, limit: int) -> bytes: ...
    def write(self, data: bytes, *, create: bool = False) -> None: ...
    def backup(self, data: bytes) -> None: ...


class MediaRoot(Protocol):
    def available(self, relative: str) -> bool: ...


def unique_keys(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "Duplicate JSON key. Restore a valid project.")
    return result


def encode(project):
    try:
        output = bytearray()
        encoder = json.JSONEncoder(allow_nan=False, ensure_ascii=False, sort_keys=True)
        for token in encoder.iterencode(project):
            require(len(token) <= MAX_BYTES, LIMIT_ERROR)
            output.extend(token.encode("utf-8"))
            require(len(output) <= MAX_BYTES, LIMIT_ERROR)
        return bytes(output)
    except (TypeError, ValueError, RecursionError, OverflowError):
        raise WorkspaceError(INVALID) from None


def decode(data, version=FORMAT):
    require(len(data) <= MAX_BYTES, LIMIT_ERROR)
    try:
        project = json.loads(data.decode("utf-8"), object_pairs_hook=unique_keys)
    except (ValueError, RecursionError, OverflowError):
        raise WorkspaceError(INVALID) from None
    require(isinstance(project, dict), INVALID)
    if version == FORMAT and project.get("format") == 1:
        raise WorkspaceError("Storage format 1. Run migrate explicitly before opening.")
    require(project.get("format") == version, "Unsupported storage format. Check compatibility.")
    validate(project, version)
    encode(project)  # Reject non-finite numbers and unpaired Unicode surrogates.
    if version == FORMAT and "taxonomy" not in project:
        project["taxonomy"] = seed_taxonomy(project["snapshot"]["annotations"])
    return project


def new_id():
    return "project-" + uuid4().hex


def initial_state(snapshot):
    return {"progress": {"frame_id": None, "sample_id": None}, "jobs": {},
            "taxonomy": seed_taxonomy(snapshot["annotations"])}


class Workspace:
    def __init__(self, store: Store):
        self.store = store

    def _create(self, project):
        validate(project)
        data = encode(project)
        with self.store.locked():
            self.store.write(data, create=True)
        return project

    def create(self, name):
        snapshot = dict(schema_version=SCHEMA, project_id=new_id(), revision=1,
                        sources=[], frames=[], annotations=[])
        return self._create(dict(format=FORMAT, name=name, snapshot=snapshot,
                                 paths={}, **initial_state(snapshot)))

    def open(self):
        with self.locked_snapshot() as project:
            return project

    @contextmanager
    def locked_snapshot(self):
        """Keep Studio writers out during the final check and publication."""
        with self.store.locked():
            project = decode(self.store.read(MAX_BYTES))
            # Never assume ownership of a worker from another session.
            for job in project["jobs"].values():
                if job["status"] == "running":
                    job["status"] = "interrupted"
            yield project

    def save(self, project):
        """The supplied project ID and revision are preconditions. Return the next revision."""
        validate(project)
        require("taxonomy" in project, "Missing taxonomy. Reopen before saving.")
        with self.store.locked():
            previous = decode(self.store.read(MAX_BYTES))
            snapshot = project["snapshot"]
            require(all(previous["snapshot"][k] == snapshot[k] for k in ("project_id", "revision")),
                    "Project conflict. Reopen before saving.")
            updated = dict(project, snapshot=dict(snapshot, revision=snapshot["revision"] + 1))
            data = encode(updated)
            saved = decode(data)
            require(saved == updated, INVALID)
            check_edits(previous, saved)
            self.store.write(data)
        return saved

    def duplicate(self, destination: Store):
        project = self.open()
        project["snapshot"].update(project_id=new_id(), revision=1)
        return Workspace(destination)._create(project)

    def migrate(self):
        """Upgrade only private storage. The portable schema stays pinned."""
        with self.store.locked():
            original = self.store.read(MAX_BYTES)
            old = decode(original, version=1)
            upgraded = dict(old, format=FORMAT, **initial_state(old["snapshot"]))
            data = encode(upgraded)
            require(decode(data) == upgraded, "Migration verification failed. Keep the original.")
            self.store.backup(original)
            self.store.write(data)
        return upgraded

    @staticmethod
    def missing_sources(project, media: MediaRoot):
        validate(project)
        return [key for key, path in project["paths"].items() if not media.available(path)]
