# Native compilation matrix

FCT-33 validates compilation of the current scaffold, including the installed
consumer, on fresh GitHub-hosted runners. It does not establish extraction or
Android runtime support. No external library ports or FFmpeg are included.

| Target | Clean runner | Compiler selection | Configuration |
| --- | --- | --- | --- |
| Windows x64 | windows-2022 | Visual Studio 2022, MSVC v143 supplied by the image | Debug and Release presets; dynamic CRT |
| Android ARM64 | ubuntu-24.04 | NDK r27c (27.2.12479018), bundled Clang and libc++ | Debug and Release presets; arm64-v8a, API 24, static libc++ |

Windows image servicing may update MSVC. CMake and Ninja come from the runner
image; their versions are not frozen. The Android CI job installs and selects
the exact NDK rather than inheriting the image's default. Local presets continue
to accept the developer's `ANDROID_NDK_HOME`.

Run `python tests/check_presets.py windows` or
`python3 tests/check_presets.py android` from a clean checkout with CMake 3.23+
and the corresponding toolchain. The check builds both configurations, rejects
empty and unknown preset names, checks cached settings and validates the actual
compiler family and target recorded by CMake. Missing tools, an invalid NDK root,
configuration failures, build failures or unexpected settings fail the command.
These commands do not execute Android binaries.

The subsequent `tests/check_build.py` commands in
[native CI](../.github/workflows/native.yml) use the pinned vcpkg checkout to
build and install Live-only and Batch-enabled archives and compile an installed
consumer. Temporary build and consumer directories are cleaned on exit.

Each preset generates `build/<preset>/generated/native-build-info.txt`, containing
the revision (or `local` when invoked by the check outside CI), CMake version,
generator, compiler path and version, target and runtime settings. Empty Android
fields on Windows and empty MSVC fields on Android are expected. These records
are build evidence only, not installed SDK headers. CI prints them and retains
them as `native-windows-<sha>` and `native-android-<sha>` artifacts, including
partial records when a later step fails. A record alone does not mean the build
passed: review the job conclusion and logs at the same revision. Missing records
fail artifact collection. Artifact retention follows repository defaults.

The Windows, Android, quality and structure jobs also copy check output and
errors to `checks.log` in the runner's temporary directory. On failure, look
for the job's `*-diagnostics-<sha>` artifact. This includes console output
from disposable builds even after their directories are removed. Bash jobs
use the explicit Bash shell for pipeline failure propagation. PowerShell
preserves the native command's exit code through Tee-Object. If checkout or
tool setup fails before logging starts, use the Actions step log.

Both required native jobs must pass for the same revision. Exact observed
compiler/NDK versions belong to those artifacts, rather than a manually copied
version that could drift from the runner. Runtime tests, release packages and
binding validation remain future work under the [platform policy](../PLATFORMS.md).
