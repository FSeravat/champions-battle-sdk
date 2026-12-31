"""Opt-in Windows x64 benchmark. Emit one JSON record per completed observation."""

import ctypes
import errno
import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dataset_studio.adapters.ffmpeg import FFmpeg
from dataset_studio.adapters.frames import FrameCache
from dataset_studio.adapters.headers import HeaderProbe
from dataset_studio.adapters.local import LocalMedia, LocalStore
from dataset_studio.services.catalog import FrameCatalog
from dataset_studio.services.extraction import Extraction
from dataset_studio.services.videos import Videos
from dataset_studio.services.workspace import Workspace

QUOTA = 800_000_000
FRAME_BYTES = 1280 * 720 * 3 + len(b"P6\n1280 720\n255\n")
CRASH = 73


def check(condition, detail):
    if not condition:
        raise AssertionError(detail)


def emit(**data):
    print(json.dumps(data), flush=True)


def track_memory():
    """Start a fresh Windows job for this worker and its FFmpeg descendants."""
    kernel = ctypes.windll.kernel32
    kernel.CreateJobObjectW.restype = ctypes.c_void_p
    job = ctypes.c_void_p(kernel.CreateJobObjectW(None, None))
    if not job or not kernel.AssignProcessToJobObject(job, ctypes.c_void_p(-1)):
        raise ctypes.WinError()

    class ExtendedLimits(ctypes.Structure):
        # JOBOBJECT_EXTENDED_LIMIT_INFORMATION on Windows x64.
        _fields_ = [("basic_limits", ctypes.c_byte * 64), ("io_counters", ctypes.c_uint64 * 6),
                    ("process_limit", ctypes.c_size_t), ("job_limit", ctypes.c_size_t),
                    ("process_peak", ctypes.c_size_t), ("job_peak", ctypes.c_size_t)]

    def peak():
        info = ExtendedLimits()
        if not kernel.QueryInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info), None):
            raise ctypes.WinError()
        check(info.job_peak > 0, "Missing job memory counter")
        return info.job_peak

    return peak  # The worker exits after one measurement, releasing the job handle.


def project_bytes(project, pending_fd=None):
    # Windows directory entries can retain the old size until the writer closes.
    total = 0 if pending_fd is None else os.fstat(pending_fd).st_size
    for folder in (project, project / "studio-frames"):
        if folder.exists():
            for entry in os.scandir(folder):
                if pending_fd is not None and entry.name.endswith(".pending"):
                    continue
                if entry.is_file():
                    total += entry.stat().st_size
    return total


def worker(pipe, project, executable, source, interval, scenario, quota):
    peak = track_memory()
    cache = FrameCache(project)
    extraction = Extraction(Workspace(LocalStore(project)), LocalMedia(project.parent / "media"),
                            FFmpeg(executable), cache)
    disk = project_bytes(project)
    committed = 0
    verified = 0
    verify_end = None
    replace, sync = os.replace, os.fsync

    def progress(event):
        nonlocal committed, verified, verify_end
        if event["phase"] == "extract":
            committed += 1
        else:
            verified = event["bytes_read"]
            if verified == event["total_bytes"]:
                verify_end = perf_counter()

    def report(status, message=None):
        seconds = perf_counter() - start
        check(verify_end is not None, "Incomplete verification pass")
        pipe.send(dict(status=status, message=message, seconds=round(seconds, 6),
                       read_bytes=verified, through_read_seconds=round(verify_end - start, 6),
                       new_frames=committed,
                       peak_commit_bytes=peak(), peak_project_bytes=disk))

    def publish(pending, target):
        replace(pending, target)
        if scenario == "crash" and pending == cache.pending:
            report("interrupted")
            os._exit(CRASH)  # Leave an orphan PPM and the last committed job on disk.

    def flush(fd):
        nonlocal disk
        # Include the full pending file even when fsync fails before rename.
        disk = max(disk, project_bytes(project, fd))
        if scenario == "enospc" and cache.pending.exists() and committed == 1:
            raise OSError(errno.ENOSPC, "Injected disk full")
        sync(fd)

    with patch("os.replace", publish), patch("os.fsync", flush):
        start = perf_counter()
        _, result = extraction.run(source, "measure", interval_ms=interval, quota=quota,
                                   progress=progress,
                                   cancelled=lambda: scenario == "cancel" and committed == 1)
        report(result["status"], result["message"])


def inspect(project, source, interval, count, status):
    workspace = Workspace(LocalStore(project))
    job = workspace.open()["jobs"]["measure"]
    checkpoint = job["checkpoint"]
    indices = [i * interval // 40 for i in range(count)]
    check(job["status"] == status and checkpoint["frame_indices"] == indices, job)
    check(checkpoint["next_index"] == indices[-1] + 1, checkpoint)
    cache = FrameCache(project)
    catalog = FrameCatalog(workspace, cache)
    page = catalog.page(limit=256)
    check(page["total"] == len(page["frames"]) == count, "Wrong catalog size")
    files = len(list(cache.root.glob("*.ppm")))
    check(files == count + (status == "interrupted"), "Wrong cache size")
    check(not (cache.root / "frame.pending").exists(), "Uncommitted cache write")
    hashes = []
    for index, row in zip(indices, page["frames"], strict=True):
        check(row["state"] == "ready" and row["index"] == index and row["time_ms"] == index * 40
              and row["source_id"] == source, row)
        links = catalog.inspect(row["frame_id"])["extractions"]
        check([link["job_id"] for link in links] == ["measure"], links)
        with (project / row["image_path"]).open("rb") as image:
            hashes.append((row["frame_id"], hashlib.file_digest(image, "sha256").hexdigest()))
    return checkpoint["next_index"], files, hashes


def run(project, executable, source, interval, scenario, count, status, reason=None):
    quota = 2 * FRAME_BYTES if scenario == "quota" else QUOTA
    before = len(Workspace(LocalStore(project)).open()["snapshot"]["frames"])
    reader, writer = multiprocessing.Pipe(duplex=False)
    process = multiprocessing.Process(target=worker, args=(
        writer, project, executable, source, interval, scenario, quota))
    process.start()
    writer.close()
    with reader:
        process.join()
        check(process.exitcode == (CRASH if scenario == "crash" else 0), process.exitcode)
        result = reader.recv()
    check(result["status"] == status and (not reason or reason in result["message"]), result)
    check(result["read_bytes"] == (project.parent / "media/source.mp4").stat().st_size, result)
    next_index, files, hashes = inspect(project, source, interval, count, status)
    check(result["new_frames"] == count - before, "Progress disagrees with catalog")
    end = project_bytes(project)
    check(result["peak_project_bytes"] >= end, (result, end))
    emit(case=project.name, interval_ms=interval, scenario=scenario, quota_bytes=quota,
         **result, end_project_bytes=end, ppm_files=files, ready=count, next_index=next_index,
         frames_per_second=round(result["new_frames"] / result["seconds"], 3))
    return hashes


def exercise(root, executable, codec, seconds, interval, recovery=False):
    project = root / f"{codec}-{seconds}-{interval}"
    project.mkdir()
    media = root / "media"
    clip = media / "source.mp4"
    workspace = Workspace(LocalStore(project))
    workspace.create("evaluation")
    start = perf_counter()
    _, results = Videos(workspace, LocalMedia(media), HeaderProbe()).register(
        [clip.name], origin="synthetic", created="2026-12-31",
        retain_decision="synthetic-test", expires="never")
    registration = perf_counter() - start
    video = results[0]["video"]
    check(video["codec"] == codec and video["duration_ms"] == seconds * 1000, video)
    source = results[0]["source_id"]
    emit(case=project.name, source_bytes=clip.stat().st_size, video=video,
         register_seconds=round(registration, 6))
    args = project, executable, source, interval
    count = seconds * 1000 // interval
    if recovery:
        recovery_project = root / "recovery"
        shutil.copytree(project, recovery_project)
    clean = run(*args, "clean", count, "completed")
    if recovery:
        args = recovery_project, executable, source, interval
        check(run(*args, "cancel", 1, "cancelled") == clean[:1], "Cancellation")
        check(run(*args, "quota", 2, "failed", "quota") == clean[:2], "Quota")
        check(run(*args, "enospc", 3, "failed", "disk space") == clean[:3], "Disk full")
        check(run(*args, "crash", 3, "interrupted") == clean[:3], "Crash")
        check(run(*args, "resume", count, "completed") == clean, "Resume")
        with clip.open("r+b") as stream:
            stream.seek(4096)
            original = stream.read(1)
            stream.seek(4096)
            stream.write(bytes([original[0] ^ 1]))
        check(run(*args, "corrupt", count, "failed", "changed") == clean, "Corruption")
        with clip.open("r+b") as stream:
            stream.seek(4096)
            stream.write(original)
        check(run(*args, "replay", count, "completed") == clean, "Replay")
    shutil.rmtree(project)


def measure(executable):
    check(sysconfig.get_platform() == "win-amd64", "Windows x64 required")
    check(executable.is_absolute(), "Supply an absolute FFmpeg path")
    with executable.open("rb") as binary:
        check(hashlib.file_digest(binary, "sha256").hexdigest() == FFmpeg(executable).digest,
              "Wrong FFmpeg build")
    emit(host=platform.platform(), python=sys.version, processors=os.cpu_count())
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        media = root / "media"
        media.mkdir()
        seed = root / "seed.mp4"
        clip = media / "source.mp4"
        command = [executable, "-nostdin", "-loglevel", "error", "-y"]
        for codec, encoder, tag in [("hevc", "libx265", "hvc1"), ("h264", "libx264", "avc1")]:
            options = ["-x265-params", "pools=none:log-level=error"] if codec == "hevc" else []
            subprocess.run([*command, "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=25",
                            "-t", "10", "-threads", "1", "-c:v", encoder, "-preset", "ultrafast",
                            "-crf", "25", "-g", "25", "-bf", "0", *options,
                            "-tag:v", tag, "-use_editlist", "0", seed], check=True, timeout=120)
            for seconds in ([60] if codec == "hevc" else [60, 3600]):
                subprocess.run([*command, "-stream_loop", str(seconds // 10 - 1), "-i", seed,
                                "-c", "copy", "-tag:v", tag, "-use_editlist", "0", clip],
                               check=True, timeout=180)
                if seconds == 60:
                    exercise(root, executable, codec, seconds, 1000)
                else:
                    check(clip.stat().st_size > 1024**3, "Recording too small")
                    exercise(root, executable, codec, seconds, 15000)
                    exercise(root, executable, codec, seconds, 60000, recovery=True)
    emit(catalog_and_recovery_checks="completed")


if __name__ == "__main__":
    measure(Path(sys.argv[1]))
