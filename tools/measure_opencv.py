"""Classify a local OpenCV install and apply the FCT-45 adoption rule.

This tool does not download, configure, or build OpenCV. It only reads an
existing prefix or a recorded evidence document.
"""

import json
from pathlib import Path
import re
import sys


FORBIDDEN_MODULES = ("videoio", "highgui", "world")
REQUIRED_OPS = ("cvtColor", "matchTemplate", "resize")
RELEASE_TARGETS = ("windows-x64", "android-arm64")
LINKAGES = ("static", "shared")
ALLOWED_LICENSES = frozenset({"Apache-2.0", "BSD-3-Clause"})
SOURCE_SHA512 = (
    "3b6e0da8169449944715de9e66380977791069a1d8288534ec768eaa2fb68533821fd8e06eac"
    "925a26656baf42185258b13aa80579e1e9be3ebc18fcea66f24d"
)
WINDOWS_PACKAGE_SHA256 = (
    "7c9d1c0b70db1b1952cc815252fced9a07f51267563cf3eaa1674d734c49b8e4"
)
ANDROID_PAGE = 16384
ELF_MAGIC = b"\x7fELF"
PE_MAGIC = b"MZ"
LIBRARY_SUFFIXES = (".a", ".lib", ".dll", ".dylib")


def classify_notice(name, text):
    filename = name.lower()
    lowered = text.lower()
    if filename.endswith(".xml") or lowered.lstrip().startswith("<?xml"):
        return "not-a-notice"
    if "<opencv_storage" in lowered:
        return "not-a-notice"
    if "apache license" in lowered and "version 2.0" in lowered:
        return "Apache-2.0"
    if ("gnu lesser general public license" in lowered
            or "gnu library general public license" in lowered):
        return "LGPL"
    if "gnu general public license" in lowered or filename.endswith(".gpl"):
        return "GPL"
    if ("eula" in filename or "ippicv" in filename
            or "end user license" in lowered):
        return "proprietary"
    if "redistribution and use in source and binary forms" in lowered:
        return "BSD-3-Clause"
    if not text.strip():
        return "not-a-notice"
    return "unknown"


def _module_name(filename):
    lower = filename.lower()
    if ".so" not in lower and not lower.endswith(LIBRARY_SUFFIXES):
        return ""
    if lower.startswith("libopencv_"):
        stem = lower[len("libopencv_"):]
    elif lower.startswith("opencv_"):
        stem = lower[len("opencv_"):]
    else:
        return ""
    if ".so" in stem:
        stem = stem.split(".so", 1)[0]
    for suffix in LIBRARY_SUFFIXES:
        if stem.endswith(suffix):
            stem = stem[:-len(suffix)]
    for forbidden in FORBIDDEN_MODULES:
        if stem == forbidden or stem.startswith(forbidden):
            return forbidden
    if lower.endswith((".dll", ".lib")):
        # OpenCV 4.11.0 appends the version and an optional debug suffix on MSVC.
        stem = re.sub(r"4110d?$", "", stem)
    return stem


def _is_shared(filename):
    lower = filename.lower()
    return lower.endswith((".dll", ".dylib")) or ".so" in lower


def _is_notice(filename):
    lower = filename.lower()
    return any(token in lower for token in ("license", "copying", "copyright", "eula"))


def _header_text(path):
    name = path.name.lower()
    relevant = (path.parent.name.lower() in {"core", "imgproc"}
                or name in {"core.hpp", "imgproc.hpp"})
    if not relevant or path.suffix.lower() not in {".h", ".hpp", ".hxx"}:
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def analyze_install(root):
    root = Path(root)
    if not root.is_dir():
        return _result(False, ["empty"])
    files = [path for path in root.rglob("*") if path.is_file() or path.is_symlink()]
    if not files:
        return _result(False, ["empty"])

    failures = []
    modules = []
    libraries = {}
    for path in files:
        module = _module_name(path.name)
        if not module:
            continue
        modules.append(module)
        if _is_shared(path.name):
            try:
                size = path.stat().st_size
                with path.open("rb") as library:
                    magic = library.read(4)
            except OSError:
                failures.append("unreadable-shared")
                continue
            libraries[module] = max(libraries.get(module, 0), size)
            if size == 0 and module in {"core", "imgproc"}:
                failures.append("zero-byte")
            elif magic != ELF_MAGIC and magic[:2] != PE_MAGIC:
                failures.append("unreadable-shared")
            continue
        try:
            size = path.stat().st_size
        except OSError:
            failures.append("unreadable-shared" if _is_shared(path.name) else "zero-byte")
            continue
        libraries[module] = max(libraries.get(module, 0), size)
        if size == 0 and module in {"core", "imgproc"}:
            failures.append("zero-byte")

    for required in ("core", "imgproc"):
        if required not in modules:
            failures.append(f"missing-{required}")
    if any(module in modules for module in FORBIDDEN_MODULES):
        failures.append("forbidden-module")
    headers = []
    for path in files:
        if not path.is_file():
            continue
        name = path.name.lower()
        if any(forbidden in name for forbidden in FORBIDDEN_MODULES):
            if path.suffix.lower() in {".h", ".hpp", ".hxx"}:
                failures.append("forbidden-module")
        try:
            headers.append(_header_text(path))
        except OSError:
            failures.append("missing-op")
    joined = "\n".join(headers)
    if any(op not in joined for op in REQUIRED_OPS):
        failures.append("missing-op")

    licenses = []
    for path in files:
        if not path.is_file() or not _is_notice(path.name):
            continue
        relative = path.relative_to(root).as_posix()
        try:
            kind = classify_notice(path.name, path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            licenses.append({"file": relative, "license": "unreadable"})
            continue
        if kind != "not-a-notice":
            licenses.append({"file": relative, "license": kind})
    return _result(not _unique(failures), _unique(failures), _unique(modules), libraries, licenses)


def _result(ok, failures, modules=None, libraries=None, licenses=None):
    return {
        "ok": ok,
        "failures": failures,
        "modules": modules or [],
        "libraries": libraries or {},
        "licenses": licenses or [],
    }


def _unique(items):
    seen = []
    for item in items:
        if item not in seen:
            seen.append(item)
    return seen


def measurement_blocks(row):
    if not isinstance(row, dict):
        return ["measurement"]
    reasons = []
    if row.get("target") not in RELEASE_TARGETS:
        reasons.append("not-release-target")
    if row.get("linkage") not in LINKAGES:
        reasons.append("linkage")
    if row.get("configuration") != "sdk-minimal":
        reasons.append("configuration")
    if row.get("release_toolchain") is not True:
        reasons.append("toolchain")
    if row.get("built") is not True or row.get("probe_ran") is not True:
        reasons.append("unverified-runtime")
    if row.get("probe_ok") is not True:
        reasons.append("probe")
    if row.get("forbidden_modules") != []:
        reasons.append("forbidden-module")
    licenses = row.get("licenses") or []
    if (not isinstance(licenses, list) or "Apache-2.0" not in licenses
            or any(not isinstance(item, str) or item not in ALLOWED_LICENSES for item in licenses)):
        reasons.append("license")
    if row.get("apache_notice_installed") is not True:
        reasons.append("notice")
    if row.get("public_headers") is not False:
        reasons.append("public-abi")
    if row.get("target") == "android-arm64" and row.get("linkage") == "shared":
        align = row.get("max_load_align")
        if not isinstance(align, int) or align < ANDROID_PAGE:
            reasons.append("page-size")
    return reasons


def decide(evidence):
    if not isinstance(evidence, dict):
        raise ValueError("Expected an evidence object")
    measurements = evidence.get("measurements")
    unknowns = evidence.get("unknowns")
    if not isinstance(measurements, list) or not isinstance(unknowns, list):
        raise ValueError("Expected measurements and unknowns")
    if unknowns:
        return "no-go"
    for target in RELEASE_TARGETS:
        for linkage in LINKAGES:
            rows = [row for row in measurements
                    if isinstance(row, dict) and row.get("target") == target
                    and row.get("linkage") == linkage]
            if len(rows) != 1 or measurement_blocks(rows[0]):
                return "no-go"
    return "go"


def load_evidence(path):
    try:
        evidence = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError("Invalid evidence JSON") from error
    if not isinstance(evidence, dict):
        raise ValueError("Expected an evidence object")
    return evidence


def validate_document(evidence):
    for key in ("schema", "opencv_version", "source_sha512", "decision",
                "measurements", "unknowns"):
        if key not in evidence:
            raise ValueError(f"Missing evidence field: {key}")
    if evidence["schema"] != "champions-opencv-spike/1":
        raise ValueError("Unexpected evidence schema")
    if evidence["opencv_version"] != "4.11.0":
        raise ValueError("Unexpected OpenCV version")
    if evidence["source_sha512"] != SOURCE_SHA512:
        raise ValueError("Unexpected source digest")
    if evidence.get("windows_package_sha256") != WINDOWS_PACKAGE_SHA256:
        raise ValueError("Unexpected Windows package digest")
    decision = decide(evidence)
    if evidence["decision"] != decision:
        raise ValueError("Evidence decision does not match measurements")
    return decision


def main(argv):
    if len(argv) != 3 or argv[1] not in {"analyze", "decide"}:
        raise SystemExit(
            "usage: measure_opencv.py analyze <prefix> | decide <evidence.json>")
    if argv[1] == "analyze":
        result = analyze_install(argv[2])
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0 if result["ok"] else 1
    decision = validate_document(load_evidence(argv[2]))
    print(decision)
    return 0 if decision == "go" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
