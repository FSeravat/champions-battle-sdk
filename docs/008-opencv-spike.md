# ADR 008 - OpenCV spike on Windows and Android

## Approval status

Proposed for FCT-45. This is not an acceptance decision. Owner review,
release-toolchain feasibility, and license approval are pending. Do not add
OpenCV to the SDK while this status remains proposed.

## Context

Vision needs RGB, BGR, RGBA, and YUV conversion plus template matching.
[ADR 003](003-offline-pipeline.md) keeps candidate libraries private to
their adapters and requires the same comparison on both release targets.
[ADR 001](architecture.md) leaves capture in the application. The empty
dependency list in [ADR 011](011-dependencies.md) is intentional.

This spike asks whether OpenCV 4.11.0 can supply those image operations
without video I/O, a world library, or a public `cv::` ABI. Windows x64
and Android ARM64 are the release targets. Linux x64 is evaluation only,
as recorded in the [platform matrix](../PLATFORMS.md).

## Options

Adopting OpenCV from the Linux builds and the official Windows package
would answer the size question quickly, but that package is a shared world
build with capture, FFmpeg, a GPL notice, and an IPP EULA. It was not built
with the SDK's Visual Studio 2022 dynamic-CRT preset.

Deferring a decision until a private `core` and `imgproc` build is measured
on both release toolchains preserves the option without putting OpenCV in
the default graph. A smaller task-specific implementation remains available
if those measurements fail the size, ABI, or license gates.

Shipping OpenCV types in public headers would make the C and C++ ABI depend
on one OpenCV build. That option is rejected even if a later build is accepted.

## Decision

No-go for adding OpenCV 4.11.0 to vcpkg dependencies, installed packages,
or public headers. This does not reject OpenCV as a future private adapter.
It rejects adoption on the evidence below. The recorded measurements are
not proposed targets.

### Linking

The minimal static and shared Linux builds, and the Android ARM64
cross-compiles, contain only `core` and `imgproc`. They link zlib even
with `BUILD_ZLIB=OFF`. Android static consumers also need `libtegra_hal`
and `libcpufeatures` when Carotene is enabled. The Android static probe
did not need `libc++_shared` when built with `c++_static`.

The official Windows package provides `opencv_world4110.dll`,
`opencv_videoio_ffmpeg4110_64.dll`, and vc16 import libraries. It does not
provide a minimal static archive. The world DLL imports the MSVC 140 runtime,
the universal CRT, windowing libraries, and Media Foundation. The package
path is `x64/vc16`, not the SDK's Visual Studio 2022 preset.

### Packaging size

Unstripped Android static archives are much larger than the stripped
archives. Packaging numbers below use `strip --strip-unneeded` where a
strip tool was available. Linux static stripped sizes were about 8.6 MB
for `core` and 12.8 MB for `imgproc`. A stripped Linux static probe of the
required operations was 3.8 MB and still needed `libz.so.1`.

Android stripped static archives were about 6.6 MB and 7.0 MB, plus a
stripped Carotene archive of about 1.2 MB. A stripped static-linked
consumer shared object was 4.9 MB. Android shared libraries stripped to
about 3.9 MB and 3.5 MB, but their own LOAD alignment is 4 KB.

The official world DLL is 64,825,856 bytes and the FFmpeg helper DLL is
27,954,688 bytes. Neither is a candidate package.

### Image operations

The [probe](../tests/opencv_probe.cpp) converts an 8-bit BGR image to RGB,
RGBA, and YUV, matches a smaller template, and resizes. On Linux static
and shared builds it printed `opencv-probe ok rgb=30 match=0 threads=1`.
`cv::setNumThreads(1)` stayed in effect for that process. An empty
`cvtColor` threw `cv::Exception`. A template larger than the image did
not throw in OpenCV 4.11.0; the probe observed `opencv-oversized no-throw 7x7`.
The SDK must reject that case before calling OpenCV.

The Android probe was cross-compiled and was not executed. No Windows
minimal build was probed. These operations are synchronous. An OpenCV call
is not cancellable once it has started, so a cancelled SDK operation must
not enter the call. The probe does not retain OpenCV matrices beyond the
process, and public headers must not expose them.

### ABI and runtime

Linux shared SONAMEs are `libopencv_core.so.411` and
`libopencv_imgproc.so.411`, with 4 KB LOAD alignment, on ELF64 x86-64.
Android shared SONAMEs omit the `.411` suffix. Their LOAD alignment is
also 4 KB, which is below the 16 KB page size required by newer Android
devices. Linking the static archives into a consumer with
`-Wl,-z,max-page-size=16384` produced a 16 KB-aligned shared object.
That consumer was not run.

The local NDK was r27d (`27.3.13750724`). CI selects r27c
(`27.2.12479018`), as recorded in
[native compilation](native-compilation.md). No MSVC compiler was available
on the measurement host, so no Windows runtime result exists. Linux remains
non-blocking.

### License notices

The hashed source is Apache-2.0. The Linux install did not copy that
LICENSE. It did install SoftFloat's BSD-3-Clause notice and Apache notices
for ade and flatbuffers, which were not objects in the static archives.
The Android install copied the Apache LICENSE, SoftFloat, and the
cpufeatures Apache notice. Carotene's 3-clause BSD header was not installed
beside `libtegra_hal.a`.

The official Windows LICENSE matches the Unix Apache text after CRLF
normalization. Extracted notices include FFmpeg LGPL text, ittnotify GPL
text, and `ippicv-EULA.rtf`. The archive lists further notice files that
were not classified. Those extra notices make the official package a
redistribution no-go even before the missing MSVC build is considered.
No license approval is claimed. The [inventory](../THIRD-PARTY.md) keeps
OpenCV unapproved.

### Go or no-go

The decision is no-go. Reopen it only after all of the following exist:
a Visual Studio 2022 x64 minimal static build and shared build using the
SDK dynamic CRT, with the probe executed; an Android arm64-v8a API 24 run
of that probe on a device, using the CI NDK unless the difference is
explicitly accepted; Android shared libraries either rebuilt for 16 KB
pages or not shipped; installed Apache, SoftFloat, Carotene, and
cpufeatures notices; and owner license approval. Until then, keep
`vcpkg.json` dependencies empty and keep `cv::` out of installed headers.

## Evidence

Machine-readable results, sizes, linkage, and unknowns are in
[opencv-spike-evidence.json](opencv-spike-evidence.json). The source
tarball SHA-512 matches the pinned vcpkg portfile. The official Windows
package SHA-256 was computed locally and was not cross-checked against a
published digest.

`python tools/measure_opencv.py analyze <prefix>` classifies a local
install. It checks for both libraries, including MSVC 4.11.0 names such as
`opencv_core4110.lib` and `opencv_imgproc4110.dll`. It reports
`empty`, `missing-core`, `missing-imgproc`, `zero-byte`, `missing-op`,
`forbidden-module`, and `unreadable-shared` without downloading OpenCV.
`python tools/measure_opencv.py decide docs/opencv-spike-evidence.json`
prints `no-go` unless both release targets have one clean sdk-minimal
static measurement and one clean shared measurement, with no unknowns.
Each must explicitly report an empty forbidden module list and no public
OpenCV headers. File detection alone cannot establish linkage or approval.
License text is classified as Apache-2.0, BSD-3-Clause, LGPL, GPL,
proprietary, unknown, or not-a-notice. A cascade XML whose name contains
"license" is not a notice.

These commands were not a substitute for the Windows and Android runtime
runs, which remain unrun. Run `python tests/check_structure.py` and
`python -B -m unittest discover -s tests` for the document and decision
checks. They do not compile OpenCV.

## Consequences

Vision can keep a private adapter later, but this proposal changes no
public API, ABI, package, or dependency. Live and Batch still share no
OpenCV code. Capture stays in the application. There is no network,
account, or upload requirement. Callers cannot cancel an OpenCV call in
progress, so the SDK must bound the image size and check cancellation
before the call. Empty input must become an SDK error, not a leaked
`cv::Exception`. An oversized template must be rejected locally.

The official Windows package must not be redistributed. A future minimal
build still has to account for zlib and, on Android, Carotene. Package
size has to use stripped artifacts. Unstripped Android archives overstate
the payload.

## Licensing

OpenCV 4.11.0 source that was hashed is Apache-2.0. SoftFloat and Carotene
are BSD-3-Clause. cpufeatures is Apache-2.0. ade and flatbuffers notices
were installed but those libraries were not linked into the measured
static archives. The official Windows package adds LGPL, GPL, and a
proprietary IPP EULA and is out of scope for redistribution.

No approval is granted. Follow the [license review](../LICENSE-REVIEW.md)
before any later adoption. Keep the [inventory](../THIRD-PARTY.md) on hold
for this candidate. Game captures and templates remain out of the repository.

## Reversibility

Nothing in the SDK build depends on OpenCV, so rollback is deletion of
this ADR's adoption claim, which is already no-go. The last reversible
point is the current empty dependency list. If a later ADR accepts a
private build, remove that adapter, its notices, and its package inputs,
then repeat the installed-consumer check. Public headers must still
compile without OpenCV include paths.
