"""Build the isolated OpenCV experiment. See docs/007-opencv.md for source pins."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess


HERE = Path(__file__).resolve().parent


def run(*args):
    subprocess.run(args, check=True)


def measure(target, root, shared):
    mode = "ON" if shared else "OFF"
    build = root / f"{target}-{mode}"
    consumer = build / "consumer"
    package = consumer / "payload"
    notices = consumer / "notices"
    source = root / "opencv-4.11.0"
    options = ["-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release"]
    android = target == "android"
    if android:
        ndk = Path(os.environ["ANDROID_NDK_HOME"])
        if "Pkg.Revision = 27.2.12479018" not in (ndk / "source.properties").read_text():
            raise ValueError("Expected NDK r27c")
        options.extend([
            f"-DCMAKE_TOOLCHAIN_FILE={ndk}/build/cmake/android.toolchain.cmake",
            "-DANDROID_ABI=arm64-v8a", "-DANDROID_PLATFORM=android-24",
            "-DANDROID_STL=c++_shared" if shared else "-DANDROID_STL=c++_static",
        ])

    run("cmake", "-S", source, "-B", build, "-C", HERE / "minimal.cmake",
        "-DCMAKE_POLICY_VERSION_MINIMUM=3.5", f"-DBUILD_SHARED_LIBS={mode}", *options)
    run("cmake", "--build", build, "--target", "opencv_imgproc", "--parallel", "6")
    run("cmake", "-S", HERE, "-B", consumer, f"-DOpenCV_DIR={build}", *options)
    run("cmake", "--build", consumer)
    run("cmake", "--install", consumer, "--prefix", package)
    run("cmake", "--install", build, "--component", "licenses", "--prefix", notices)
    # Upstream puts the top-level license in a different install component.
    shutil.copyfile(source / "LICENSE", notices / "LICENSE")
    required = {"LICENSE", "SoftFloat-COPYING.txt",
                "cpufeatures-LICENSE" if android else "zlib-LICENSE"}
    missing = required - {p.name for p in notices.rglob("*") if p.is_file() and p.stat().st_size}
    if missing:
        raise ValueError(f"Missing notices: {missing}")

    expected = {"probe" if android else "probe.exe"}
    if shared:
        expected.update({"libopencv_core.so", "libopencv_imgproc.so", "libc++_shared.so"}
                        if android else {"opencv_core4110.dll", "opencv_imgproc4110.dll"})
    files = sorted(package.iterdir())
    if {p.name for p in files} != expected:
        raise ValueError(f"Unexpected payload: {files}")
    if android:
        tools = next((ndk / "toolchains/llvm/prebuilt").glob("*/bin"))
        for path in files:
            run(tools / "llvm-strip", "--strip-unneeded", path)
            run(tools / "llvm-readelf", "-h", "-d", path)
        print("Cross-linked only. Run probe on Android to check pixels.")
    else:
        for path in files:
            run("dumpbin", "/dependents", path)
        run(package / "probe.exe")

    for path in files:
        print(path.name, path.stat().st_size)
    print(build.name, "payload bytes", sum(p.stat().st_size for p in files))
    print(build.name, "notice bytes", sum(p.stat().st_size for p in notices.rglob("*") if p.is_file()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", choices=("windows", "android"))
    parser.add_argument("root", type=Path, help="scratch directory containing opencv-4.11.0")
    args = parser.parse_args()
    for shared in (False, True):
        measure(args.target, args.root.resolve(), shared)
