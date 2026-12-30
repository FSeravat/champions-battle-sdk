# SDK platform and architecture matrix

## Decision (M01-004)

Every SDK release requires **Windows x64 and Android ARM64**. Both must pass
independently. A Windows host cross-compiling Android binaries can verify
compilation, but only an Android ARM64 run can verify the Android runtime.

The matrix describes release requirements. No release packages are available
yet. The native C++20 core serves both Live and Batch. The planned C ABI lets
bindings use that core without depending on a compiler-specific C++ ABI.

| Target | Native language and package | Planned binding packages | Release gate |
| --- | --- | --- | --- |
| Windows x64 (x86-64) | C++20 headers and x64 libraries, C header and C ABI library | C# via NuGet (win-x64), Python via wheel (win_amd64) | Required |
| Android ARM64 (arm64-v8a) | C++20 headers and ARM64 libraries, C header and C ABI library for NDK consumers | Kotlin and Java via one AAR with arm64-v8a JNI libraries | Required |
| All other OS or CPU combinations | Evaluation only | None required | Never blocks release |

Windows ARM64, Android x86-64, Linux, macOS and iOS are examples of evaluation
targets. Unlisted language and target pairs have no support guarantee.
A successful experimental build does not promote a target. Changing release
scope requires explicit approval and an update to this matrix.

Package formats above are planning assumptions. Binding delivery belongs to
the binding and packaging milestones. Minimum OS, API level, toolchain and
runtime versions, package names and linkage choices remain open. Record
feasibility and [license review](LICENSE-REVIEW.md) before adopting a dependency
or distributing it. Maintain the [third-party inventory](THIRD-PARTY.md).

## Release verification

1. For the same candidate revision on each required target, build the native
   SDK and run its automated tests. Include a live-only build without FFmpeg.
   Normal extraction must work offline without accounts, keys or automatic uploads.
2. For each package offered in that release, install it in a clean consumer
   for the listed architecture and exercise the public entry point. Check
   both Kotlin and Java consumers of the Android package. Record the revision,
   target, toolchain, package versions, commands and results with the release.
3. Block release if a required build, test or applicable package check fails,
   is skipped or lacks evidence. Report evaluation failures separately.
   For example, a passing Android x86-64 emulator run cannot replace missing
   arm64-v8a results. A failed Linux build alone cannot block release.

## Feasibility assessment (M01-022)

These are recommendations for experiments only. Start with Linux x64 because
the Ubuntu quality job already exercises the build and installed consumer.
Next check Linux ARM64 and both macOS architectures. Defer iOS packaging until a
device run establishes memory use and sustained throughput. All three platforms
remain non-blocking. Minimum OS versions, bindings and distribution formats
are undecided.

### Linux

Evaluate GCC and Clang with libstdc++ on glibc. Build the static archive,
headers and CMake package separately for x64 (`x86_64`) and ARM64 (`aarch64`).
Record the oldest tested glibc and [libstdc++ ABI](https://gcc.gnu.org/onlinedocs/libstdc++/manual/abi.html)
for the final linked consumer and its dependencies. A build on a newer distribution
can require symbols unavailable on an older host. Treat musl as a separate trial.

Use a portable CPU baseline for vision and OCR. Check x64 SIMD assumptions
against the ARM64 implementation with the same model and a scalar reference.
For Batch, compare a pinned FFmpeg build per CPU with the codecs available
on a clean host. Record enabled formats so developer-installed codecs cannot
mask missing dependencies.

### macOS

Evaluate Apple Clang and libc++ with a recorded Xcode version, macOS SDK and
deployment target. Test ARM64 (Apple silicon) and x64 (Intel) consumers
natively. Start with separate CMake installs. Consider a universal archive
only when the SDK and every linked dependency supply both slices with
compatible deployment targets.

Compare local model loading and CPU results on both architectures before
trying acceleration. Resolve data from an explicit location such as the
application bundle, independent of the working directory. Compare a private
[AVFoundation reader](https://developer.apple.com/documentation/avfoundation/avassetreader)
with FFmpeg for local Batch files, especially pixel conversion and presentation
times across OS versions.

### iOS

Use Xcode, Apple Clang and libc++ with an explicit deployment target. Configure
the [device and simulator SDKs](https://cmake.org/cmake/help/latest/manual/cmake-toolchains.7.html#cross-compiling-for-ios-tvos-visionos-or-watchos)
separately. Evaluate an [XCFramework](https://developer.apple.com/documentation/xcode/creating-a-multiplatform-binary-framework-bundle)
with headers and distinct static libraries for ARM64 devices (`iphoneos`)
and simulators (`iphonesimulator`, ARM64 or x64 where available). Even ARM64
libraries from these two SDKs are not interchangeable.

Exercise a signed consumer on device. Load bundled model data read-only and
measure peak memory with model, decoder buffers and queued frames resident
together. Check sustained performance under thermal pressure. Try AVFoundation
first for app-accessible local files to limit bundled code. Compare format
coverage, cancellation and size before considering an FFmpeg variant.
Simulator results cannot establish device resource limits.

### Shared runtime and failure checks

Follow the [offline pipeline](docs/003-offline-pipeline.md). Applications
own capture. Live must work without FFmpeg. Batch alone may decode files.
Both paths must use the same local recognition pipeline without accounts,
keys, internet access or automatic uploads of media, text or player data.
Keep adapters private and relink static consumers on upgrade. No C++ or C
ABI changes are proposed.

For each trial, use the same authorized clip and equivalent Live frames.
Pin the [model and profile](docs/005-versioning.md), including the model
digest, engine version, preprocessing and label mapping. Compare presentation
order, elapsed milliseconds, raw text, confidence, explicit unknowns and
events. Check these proposed [outcomes](docs/004-errors-and-logging.md)
before considering a candidate viable.

| Case | Expected outcome |
| --- | --- |
| Matching local model and supported inputs | Process offline. Preserve ambiguous observations as unknown. |
| Empty required model version or digest mismatch | Reject start with `invalid_argument`, without a handle or callbacks. |
| Unsupported engine requirement or disabled Batch | Reject start with `unsupported`. Never download a replacement. |
| Finished empty Live input or valid zero-frame recording | Complete with `ok` and no frames. |
| Unreadable recording, empty file or corrupt stream | Report `io_error` for access failure and `decode_error` for invalid media. |

Verify [ownership and cleanup](docs/006-native-memory.md) at the queue limit.
Live copies accepted frames and returns `would_block` when full. Batch pauses.
If cancellation wins, discard pending work, preserve delivered results and
serialize one `cancelled` completion after any active callback on the operation
worker. Release must join the worker and free resources even after failure.

### Evidence and open questions

At `d42cf4c`, the [native build](README.md#native-build) requires CMake 3.23+,
C++20 and `std::span`. Only Windows and Android have [presets](CMakePresets.json).
[Native CI](.github/workflows/native.yml) uses Ubuntu for analysis and Android
cross-compilation. The installed consumer compiles against `Champions::sdk`
and checks archive presence. Batch defaults to OFF and ON adds an empty
module. Native smoke tests are disabled by default and rejected during
cross-compilation. The [pinned dependency setup](docs/011-dependencies.md)
selects GoogleTest only for tests. Each candidate port and its transitive
dependencies still need verification for each target. There is no benchmark
job, engine, model or decoder.

This assessment is a source review. No target runtime or package was verified.
Track native builds in FCT-98 (Linux), FCT-99 (macOS) and FCT-112 (iOS).
Record the revision, commands, toolchain, OS, CPU, dependency versions and
clean consumer results with Batch off and on. For runtime trials record
fixture IDs, accuracy, latency, throughput, peak memory and package size.
Missing evidence stays unknown. Require feasibility and [license approval](LICENSE-REVIEW.md)
before adoption. The proposed [OpenCV spike](docs/008-opencv-spike.md) does not
adopt OpenCV. Inventory [third-party inputs](THIRD-PARTY.md) per build,
including model data rights, decoder flags, linkage and redistribution duties.

## Documentation checks

Run `python tests/check_structure.py` and `python -B -m unittest discover -s tests`
for release gates, assessment sections and local links.
Compare the targets in the [README](README.md) with the
required rows above, resolve each local link and run `git diff --cached --check`
after staging. These checks provide no runtime compatibility evidence.
