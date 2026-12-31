"""Register local sources in one optimistic workspace transaction."""

from contextlib import AbstractContextManager
from datetime import date
import hashlib
from typing import BinaryIO, Protocol
from uuid import uuid4

from dataset_studio.domain.project import (
    WorkspaceError, calendar_day, identifier, relative_path, require, video_record,
)
from dataset_studio.domain.video import VideoError
from dataset_studio.services.workspace import Workspace


class Media(Protocol):
    def open_video(self, relative: str) -> AbstractContextManager[BinaryIO]: ...


class Probe(Protocol):
    def probe(self, stream: BinaryIO, container: str) -> dict: ...


MESSAGES = {
    "unsafe": "Choose a relative file under the local root without links.",
    "missing": "Check the media root and file location.",
    "unreadable": "Check local read access and retry.",
    "unsupported": "Check the container, first video codec and timing against the format matrix.",
    "corrupt": "Check the video headers or restore the original file.",
    "limit": "Choose a file within the metadata and geometry limits.",
    "changed": "The file changed. Check the original or import a new source at a different path.",
    "duplicate": "Already registered. Use the returned source ID or relocate it explicitly.",
}


def retained_source(project, source_id):
    source = next((s for s in project["snapshot"]["sources"] if s["source_id"] == source_id), None)
    check_retention(source)
    return source


def check_retention(source):
    require(source is not None, "Unknown source ID. Reopen the project.")
    rights = source["authorization"]
    require(rights["status"] == "granted" and "retain" in rights["scope"] and
            (rights["expires"] == "never" or
             rights["expires"] != "unknown" and rights["expires"] >= date.today().isoformat()),
            "Check retention permission before using this source.")


class Videos:
    def __init__(self, workspace: Workspace, media: Media, probe: Probe):
        self.workspace = workspace
        self.media = media
        self.probe = probe

    def _inspect(self, path, *, digest):
        try:
            relative_path(path)
            container = path.rpartition(".")[2].lower()
            with self.media.open_video(path) as stream:
                video = self.probe.probe(stream, container)
                video_record(video)
                if digest:
                    # Full identity is a separate streaming pass, never a sampled checksum.
                    stream.seek(0)
                    return video, hashlib.file_digest(stream, "sha256").hexdigest()
                return video, None
        except WorkspaceError:
            raise VideoError("unsafe") from None
        except (FileNotFoundError, NotADirectoryError):
            raise VideoError("missing") from None
        except OSError:
            raise VideoError("unreadable") from None

    def inspect(self, paths):
        return self._batch(paths, None)

    def register(self, paths, *, origin, created, retain_decision, expires):
        try:
            identifier(retain_decision)
            calendar_day(created)
            if expires != "never":
                calendar_day(expires)
                require(expires >= date.today().isoformat())
            require(origin in ("recording", "synthetic"))
        except (WorkspaceError, ValueError):
            raise WorkspaceError("Check origin, creation date, retention decision and expiry.") from None
        provenance = dict(origin=origin, created=created, revision=1, transformations=[],
                          authorization=dict(decision_id=retain_decision, status="granted",
                                             scope=["retain"], expires=expires))
        return self._batch(paths, provenance)

    def _batch(self, paths, provenance):
        project = self.workspace.open()
        sources = project["snapshot"]["sources"]
        known = {item["sha256"]: item["source_id"] for item in sources}
        locations = {path.casefold(): key for key, path in project["paths"].items()}
        results = []
        for path in paths:
            try:
                video, digest = self._inspect(path, digest=provenance is not None)
                if digest is None:
                    results.append(dict(status="probed", video=video))
                elif path.casefold() in locations and locations[path.casefold()] != known.get(digest):
                    raise VideoError("changed")
                elif digest in known:
                    results.append(dict(status="duplicate", source_id=known[digest],
                                        message=MESSAGES["duplicate"]))
                else:
                    key = "source-" + uuid4().hex
                    known[digest] = key
                    locations[path.casefold()] = key
                    sources.append(dict(source_id=key, sha256=digest, **provenance))
                    project["paths"][key] = path
                    project.setdefault("videos", {})[key] = video
                    results.append(dict(status="imported", source_id=key, video=video))
            except VideoError as failure:
                code = str(failure)
                results.append(dict(status=code, message=MESSAGES[code]))
        if any(result["status"] == "imported" for result in results):
            project = self.workspace.save(project)
        return project, results

    def relocate(self, source_id, path):
        project = self.workspace.open()
        source = retained_source(project, source_id)
        require(all(key == source_id or other.casefold() != path.casefold()
                    for key, other in project["paths"].items()), "Location already registered.")
        try:
            video, digest = self._inspect(path, digest=True)
        except VideoError as failure:
            raise WorkspaceError(MESSAGES[str(failure)]) from None
        require(source["sha256"] == digest, MESSAGES["changed"])
        project["paths"][source_id] = path
        project.setdefault("videos", {})[source_id] = video
        return self.workspace.save(project)
