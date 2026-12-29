"""Run from a clean checkout on the corresponding native CI host."""

import argparse
import os
from pathlib import Path
import subprocess
import tempfile


parser = argparse.ArgumentParser()
parser.add_argument("platform", choices=("windows", "android"))
platform = parser.parse_args().platform

for invalid in ("", f"{platform}-unknown"):
    result = subprocess.run(["cmake", f"--preset={invalid}"], capture_output=True)
    if result.returncode == 0:
        raise RuntimeError(f"Accepted invalid preset {invalid!r}")

for mode in ("Debug", "Release"):
    name = f"{platform}-{mode.lower()}"
    subprocess.run(["cmake", "--preset", name,
                    f"-DCHAMPIONS_BUILD_REVISION={os.environ.get('GITHUB_SHA', 'local')}"],
                   check=True)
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

    report = dict(line.split("=", 1) for line in
                  Path("build", name, "generated", "native-build-info.txt").read_text().splitlines())
    for key in ("cmake", "compiler", "compiler_version", "compiler_path", "system"):
        if not report.get(key):
            raise RuntimeError(f"{name}: missing toolchain evidence: {key}")
    target = {"compiler": "MSVC", "system": "Windows"} if platform == "windows" else {
        "compiler": "Clang", "system": "Android", "android_abi": "arm64-v8a",
        "android_api": "24", "android_stl": "c++_static",
    }
    for key, value in target.items():
        if report.get(key) != value:
            raise RuntimeError(f"{name}: expected report {key}={value}, got {report.get(key)!r}")
    print(Path("build", name, "generated", "native-build-info.txt").read_text())

if platform == "android":
    with tempfile.TemporaryDirectory() as directory:
        for legacy, requested, effective in (("ON", "16", "21"), ("OFF", "26", "26")):
            build = Path(directory, legacy)
            subprocess.run([
                "cmake", "-S", ".", "-B", build, "-G", "Ninja",
                f"-DCMAKE_TOOLCHAIN_FILE={Path(os.environ['ANDROID_NDK_HOME'], 'build/cmake/android.toolchain.cmake')}",
                "-DANDROID_ABI=arm64-v8a", f"-DANDROID_PLATFORM=android-{requested}",
                f"-DANDROID_USE_LEGACY_TOOLCHAIN_FILE={legacy}",
            ], check=True)
            report = dict(line.split("=", 1) for line in
                          (build / "generated/native-build-info.txt").read_text().splitlines())
            if report.get("android_api") != effective:
                raise RuntimeError(
                    f"legacy={legacy}: expected API {effective}, got {report.get('android_api')!r}")
