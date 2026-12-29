"""Run from the repository root. Extra arguments configure both projects."""

from pathlib import Path
import subprocess
import sys
import tempfile


def configure(source, build, *options):
    return ["cmake", "-S", source, "-B", build, "-DCMAKE_BUILD_TYPE=Release",
            *sys.argv[1:], *options]


def run(*args):
    subprocess.run(args, check=True)


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    for value in ("", "invalid"):
        result = subprocess.run(
            configure(".", root / "bad", f"-DCHAMPIONS_BUILD_BATCH={value}"),
            capture_output=True, text=True,
        )
        if not result.returncode or "must be ON or OFF" not in result.stderr:
            raise RuntimeError(result.stdout + result.stderr)

    for batch in (0, 1):
        build = root / f"build-{batch}"
        prefix = root / f"install-{batch}"
        consumer = root / f"consumer-{batch}"
        options = ["-DCHAMPIONS_BUILD_BATCH=ON"] if batch else []
        run(*configure(".", build, *options))
        run("cmake", "--build", build, "--config", "Release")
        run("cmake", "--install", build, "--config", "Release", "--prefix", prefix)
        if list(prefix.rglob("*.hpp")) != [prefix / "include/champions/build.hpp"]:
            raise RuntimeError("Unexpected installed headers")
        config = next(prefix.rglob("ChampionsBattleSDKConfig.cmake"))
        run(*configure("tests/consumer", consumer,
                       f"-DChampionsBattleSDK_DIR={config.parent}",
                       f"-DEXPECT_BATCH={batch}"))
        run("cmake", "--build", consumer, "--config", "Release")
