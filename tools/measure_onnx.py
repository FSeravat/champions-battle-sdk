"""Combine two probe outputs with sizes from the local ONNX Runtime packages."""

import hashlib
import json
import math
from pathlib import Path
from zipfile import ZipFile


PACKAGES = {
    "windows-x64": ("windows.zip", "runtimes/win-x64/native/onnxruntime.dll",
                    "d571e63a2329baacb713f441e65ad75284de354db6e1ac435fe4bebbb417986a"),
    "android-arm64": ("android.aar", "jni/arm64-v8a/libonnxruntime.so",
                      "04a4617a9c797cf49225595e45b5546081cb34c86ac817581141577d3b7dbfe2"),
}
MODEL = "b1f33397fc4c5f95f22fb5c96e06e290695da160c6f1ec760188a7fb5e9b7f11"
REFERENCE = (0.2851971, 0.33135176, 0.38345116)


def summarize(target, run):
    if (not isinstance(run, dict) or run.get("target") != target
            or run.get("runtime") != "1.22.0" or run.get("model_sha256") != MODEL
            or run.get("model_bytes") != 795):
        raise ValueError(f"{target}: unexpected target, runtime or model")
    output = run.get("output")
    if (not isinstance(output, list) or len(output) != len(REFERENCE)
            or any(type(x) not in (int, float) or not math.isclose(x, y, abs_tol=1e-5)
                   for x, y in zip(output, REFERENCE))):
        raise ValueError(f"{target}: reference mismatch")
    samples = run.get("warm_ns")
    if not isinstance(samples, list) or len(samples) != 50:
        raise ValueError(f"{target}: expected 50 warm samples")
    for value in [run.get("init_ns"), run.get("first_ns"), run.get("peak_bytes"), *samples]:
        if type(value) is not int or value <= 0:
            raise ValueError(f"{target}: invalid measurement")
    ordered = sorted(samples)
    return {"p50_ns": ordered[24], "p95_ns": ordered[47]}


def collect(root, target):
    archive, member, expected = PACKAGES[target]
    run = json.loads((root / Path(archive).with_suffix(".json")).read_text(encoding="ascii"))
    summary = summarize(target, run)
    package = root / archive
    with package.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != expected:
            raise ValueError(f"{archive}: package digest mismatch")
    with ZipFile(package) as contents:
        library = contents.getinfo(member)
        return {"probe": run, **summary, "archive_sha256": expected,
                "archive_bytes": package.stat().st_size, "library": member,
                "library_bytes": library.file_size,
                "library_sha256": hashlib.sha256(contents.read(member)).hexdigest()}


if __name__ == "__main__":
    try:
        results = [collect(Path("build/ort"), target) for target in PACKAGES]
    except (OSError, ValueError) as error:
        raise SystemExit(f"onnx evidence: {error}") from error
    print(json.dumps(results, indent=2))
