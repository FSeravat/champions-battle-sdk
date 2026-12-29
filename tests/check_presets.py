"""Run from a clean checkout on the corresponding native CI host."""

import argparse
from pathlib import Path
import subprocess


parser = argparse.ArgumentParser()
parser.add_argument("platform", choices=("windows", "android"))
platform = parser.parse_args().platform

for invalid in ("", f"{platform}-unknown"):
    result = subprocess.run(["cmake", f"--preset={invalid}"], capture_output=True)
    if result.returncode == 0:
        raise RuntimeError(f"Accepted invalid preset {invalid!r}")

for mode in ("Debug", "Release"):
    name = f"{platform}-{mode.lower()}"
    subprocess.run(["cmake", "--preset", name], check=True)
    subprocess.run(["cmake", "--build", "--preset", name], check=True)

    cache = Path("build", name, "CMakeCache.txt").read_text().splitlines()
    settings = {}
    for line in cache:
        if line and not line.startswith(("#", "//")):
            key, _, value = line.partition("=")
            settings[key.split(":")[0]] = value

    expected = {"CHAMPIONS_BUILD_BATCH": "OFF", "CHAMPIONS_BUILD_TESTS": "OFF"}
    if platform == "windows":
        expected.update(
            CMAKE_CONFIGURATION_TYPES=mode,
            CMAKE_GENERATOR_PLATFORM="x64",
            CMAKE_MSVC_RUNTIME_LIBRARY="MultiThreaded$<$<CONFIG:Debug>:Debug>DLL",
        )
    else:
        expected.update(
            CMAKE_BUILD_TYPE=mode,
            ANDROID_ABI="arm64-v8a",
            ANDROID_PLATFORM="android-24",
            ANDROID_STL="c++_static",
        )
    for key, value in expected.items():
        if settings.get(key) != value:
            raise RuntimeError(f"{name}: expected {key}={value}, got {settings.get(key)!r}")
