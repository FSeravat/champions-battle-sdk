"""Synchronous extraction worker. Progress callbacks run on the caller's thread."""

from contextlib import AbstractContextManager
from fractions import Fraction
import hashlib
from typing import BinaryIO, Callable, Iterator, Protocol
from uuid import uuid4

from dataset_studio.domain.extraction import Picture, sampling, select
from dataset_studio.domain.project import WorkspaceError, identifier, require
from dataset_studio.domain.video import VideoError
from dataset_studio.services.provenance import require_use
from dataset_studio.services.videos import MESSAGES
from dataset_studio.services.workspace import Workspace


class Media(Protocol):
    def open_checked(self, relative: str) -> AbstractContextManager[
            tuple[BinaryIO, Callable[[], None]]]: ...


class Decoder(Protocol):
    identity: str
    scale: int
    duration: int

    def prepare(self, stream: BinaryIO, video: dict) -> None: ...
    def pictures(self, check: Callable[[], None]) -> Iterator[Picture]: ...
    def rgb(self, picture: Picture) -> Iterator[bytes]: ...


class Cache(Protocol):
    def session(self, quota: int) -> AbstractContextManager: ...
    def publish(self, frame: dict, blocks: Iterator[bytes],
                check: Callable[[], None]) -> AbstractContextManager: ...


class Cancelled(Exception):
    pass


def verify(stream, expected, check, progress):
    total = stream.seek(0, 2)
    stream.seek(0)
    digest = hashlib.sha256()
    done = 0
    while done < total:
        check()
        block = stream.read(min(1024 * 1024, total - done))
        if not block:
            raise VideoError("corrupt")
        digest.update(block)
        done += len(block)
        progress(dict(phase="verify", bytes_read=done, total_bytes=total))
    if digest.hexdigest() != expected:
        raise VideoError("changed")


class Extraction:
    def __init__(self, workspace: Workspace, media: Media, decoder: Decoder, cache: Cache):
        self.workspace = workspace
        self.media = media
        self.decoder = decoder
        self.cache = cache

    def run(self, source_id, job_id, *, quota, interval_ms=None, timestamps_ms=None,
            cancelled=lambda: False, progress=lambda event: None):
        identifier(job_id)
        require(type(quota) is int and quota >= 0, "Supply a nonnegative byte quota.")
        plan = sampling(interval_ms, timestamps_ms)

        def check():
            if cancelled():
                raise Cancelled

        with self.cache.session(quota):
            project = self.workspace.open()
            source = require_use(project, source_id, "retain")
            video = project.get("videos", {}).get(source_id)
            require(video is not None, "Register the video before extracting frames.")
            config = dict(plan=plan, decoder=self.decoder.identity, video=video,
                          sha256=source["sha256"])
            job = project["jobs"].setdefault(job_id, dict(
                source_id=source_id, checkpoint=dict(config=config, next_index=0)))
            checkpoint = job["checkpoint"]
            require(job["source_id"] == source_id and checkpoint.get("config") == config and
                    type(checkpoint.get("next_index")) is int and checkpoint["next_index"] >= 0,
                    "Job settings changed. Restore the original settings or use another job ID.")
            job["status"] = "running"
            project = self.workspace.save(project)
            status, message = "completed", None
            try:
                with self.media.open_checked(project["paths"][source_id]) as (stream, unchanged):
                    verify(stream, source["sha256"], check, progress)
                    check()
                    unchanged()
                    self.decoder.prepare(stream, video)
                    for updated in self._extract(project, job_id, source_id, video, plan,
                                                 check, unchanged):
                        project = updated
                        checkpoint = project["jobs"][job_id]["checkpoint"]
                        progress(dict(phase="extract", next_index=checkpoint["next_index"],
                                      ticks=checkpoint["last_ticks"], duration=self.decoder.duration))
                    check()
            except Cancelled:
                status = "cancelled"
            except VideoError as error:
                status, message = "failed", MESSAGES.get(str(error), "Check the decoder and source.")
            except WorkspaceError as error:
                status, message = "failed", str(error)
            except (FileNotFoundError, NotADirectoryError):
                status, message = "failed", MESSAGES["missing"]
            except OSError:
                status, message = "failed", "Check the original media, local permissions and disk space."
            project["jobs"][job_id]["status"] = status
            project = self.workspace.save(project)
            return project, dict(status=status, job_id=job_id, message=message)

    def _extract(self, project, job_id, source_id, video, plan, check, unchanged):
        decoder = self.decoder
        frames = {f["index"]: f for f in project["snapshot"]["frames"]
                  if f["source_id"] == source_id and f["stream"] == video["stream"]}
        history = project.get("permissions", {}).get(source_id)
        group = history[-1]["review"]["sequence_id"] if history else None
        sequence = (next(iter(frames.values()))["sequence_id"] if frames
                    else group or "sequence-" + uuid4().hex)
        resume = project["jobs"][job_id]["checkpoint"]["next_index"]
        selected = select(decoder.pictures(check), decoder.scale, decoder.duration, **plan)
        for ordinal, picture in enumerate(selected):
            check()
            position = dict(source_id=source_id, stream=video["stream"], index=picture.index,
                            width=video["width"], height=video["height"],
                            time_ms=round(Fraction(picture.ticks * 1000, decoder.scale)))
            frame = frames.get(picture.index)
            if frame is None:
                require(picture.index >= resume, "Checkpoint has missing frames. Restore the project.")
                # Deterministic cache key across a crash between rename and checkpoint.
                key = f"{source_id}/{video['stream']}/{picture.index}".encode("ascii")
                frame = dict(position, frame_id="frame-" + hashlib.sha256(key).hexdigest()[:40],
                             sequence_id=sequence, duplicate_group=None)
            else:
                require(all(frame[k] == v for k, v in position.items()),
                        "Stored timing or geometry differs. Check the source and decoder.")
            with self.cache.publish(frame, decoder.rgb(picture), check):
                unchanged()
                job = project["jobs"][job_id]
                checkpoint = job["checkpoint"]
                indices = checkpoint.get("frame_indices", [])
                if ordinal < len(indices):
                    require(indices[ordinal] == picture.index,
                            "Frame selection changed. Check the source and decoder.")
                    continue
                check()
                snapshot = project["snapshot"]
                if picture.index not in frames:
                    snapshot = dict(snapshot, frames=[*snapshot["frames"], frame])
                jobs = dict(project["jobs"])
                # Replaying a legacy job can prove links before its existing checkpoint.
                checkpoint = dict(checkpoint, frame_indices=[*indices, picture.index])
                if picture.index >= resume:
                    checkpoint.update(next_index=picture.index + 1, last_ticks=picture.ticks)
                jobs[job_id] = dict(job, checkpoint=checkpoint)
                project = self.workspace.save(dict(project, snapshot=snapshot, jobs=jobs))
            yield project
