"""Prepare a fresh vcpkg checkout for the SDK native build checks."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys


def revision(manifest):
    pin = manifest.get("builtin-baseline") if isinstance(manifest, dict) else None
    if not isinstance(pin, str) or not re.fullmatch("[0-9a-f]{40}", pin):
        raise ValueError("Expected a full lowercase vcpkg commit")
    if manifest.get("dependencies") != [] or set(manifest) != {
        "name", "version-string", "builtin-baseline", "dependencies", "features", "overrides"
    }:
        raise ValueError("Expected an empty SDK dependency list and no default features")
    tests = {"description": "Native SDK smoke tests", "dependencies": ["gtest"]}
    overrides = [{"name": "gtest", "version": "1.17.0#1"}]
    if manifest["features"] != {"tests": tests} or manifest["overrides"] != overrides:
        raise ValueError("Only the pinned GoogleTest feature is allowed")
    return pin


def prepare(destination):
    root = Path(__file__).resolve().parents[1]
    pin = revision(json.loads((root / "vcpkg.json").read_text(encoding="utf-8")))
    destination.mkdir()

    def run(*args):
        subprocess.run(args, cwd=destination, check=True)

    run("git", "init")
    run("git", "fetch", "--depth=1", "https://github.com/microsoft/vcpkg.git", pin)
    run("git", "checkout", "--detach", pin)
    script = "bootstrap-vcpkg.bat" if os.name == "nt" else "bootstrap-vcpkg.sh"
    run(str(destination / script), "-disableMetrics")


if __name__ == "__main__":
    prepare(Path(sys.argv[1]).resolve())
