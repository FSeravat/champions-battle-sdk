"""Run from the repository root. Extra CMake arguments configure both projects."""

import argparse
import json
from pathlib import Path
import subprocess
import tempfile


def configure(source, build, *options):
    return ["cmake", "-S", source, "-B", build, "-DCMAKE_BUILD_TYPE=Release",
            *cmake_args, *options]


def run(*args):
    subprocess.run(args, check=True)


def check_smoke(build, batch):
    ctest = ["ctest", "--test-dir", build, "-C", "Release"]
    listing = json.loads(subprocess.check_output([*ctest, "--show-only=json-v1"]))
    commands = {test["name"]: test.get("command", []) for test in listing["tests"]}
    for name in ("SdkBuild.LiveTargetIsPresent", "SdkBuild.BatchMatchesTarget"):
        if f"--gtest_filter={name}" not in commands.get(name, []):
            raise RuntimeError(f"Missing isolated CTest case: {name}")

    ctest.extend(["--output-on-failure", "--no-tests=error"])
    run(*ctest)
    if batch:
        return

    # Break only this disposable build, after checking its installed consumer.
    header = build / "generated/champions/build.hpp"
    header.write_text("#define CHAMPIONS_BUILD_BATCH 1\n")
    # MSBuild can skip incremental header changes under the system temp directory.
    run("cmake", "--build", build, "--config", "Release", "--clean-first",
        "--target", "champions-smoke")
    result = subprocess.run([*ctest, "-R", r"^SdkBuild\.BatchMatchesTarget$"],
                            capture_output=True, text=True)
    if not result.returncode or "[  FAILED  ] SdkBuild.BatchMatchesTarget" not in result.stdout:
        raise RuntimeError(f"Expected a failing Batch assertion: {result.stdout}{result.stderr}")


parser = argparse.ArgumentParser()
parser.add_argument("--smoke", action="store_true", help="Build and run native GoogleTests")
args, cmake_args = parser.parse_known_args()

with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    for option in ("CHAMPIONS_BUILD_BATCH", "CHAMPIONS_BUILD_TESTS"):
        for value in ("", "invalid"):
            result = subprocess.run(
                configure(".", root / "bad", f"-D{option}={value}"),
                capture_output=True, text=True,
            )
            if not result.returncode or f"{option} must be ON or OFF" not in result.stderr:
                raise RuntimeError(result.stdout + result.stderr)

    for batch in (0, 1):
        build = root / f"build-{batch}"
        prefix = root / f"install-{batch}"
        consumer = root / f"consumer-{batch}"
        options = ["-DCHAMPIONS_BUILD_BATCH=ON"] if batch else []
        if args.smoke:
            options.append("-DCHAMPIONS_BUILD_TESTS=ON")
        run(*configure(".", build, *options))
        run("cmake", "--build", build, "--config", "Release")
        run("cmake", "--install", build, "--config", "Release", "--prefix", prefix)
        for path in prefix.rglob("*"):
            if path.suffix in {".py", ".pyc"} or path.name.startswith(
                    ("dataset-studio", "dataset_studio", "ocr_dataset")):
                raise RuntimeError("Developer tooling installed with the SDK")
        if list(prefix.rglob("*.hpp")) != [prefix / "include/champions/build.hpp"]:
            raise RuntimeError("Unexpected installed headers")
        config = next(prefix.rglob("ChampionsBattleSDKConfig.cmake"))
        run(*configure("tests/consumer", consumer,
                       f"-DChampionsBattleSDK_DIR={config.parent}",
                       f"-DEXPECT_BATCH={batch}"))
        run("cmake", "--build", consumer, "--config", "Release")
        if args.smoke:
            check_smoke(build, batch)
