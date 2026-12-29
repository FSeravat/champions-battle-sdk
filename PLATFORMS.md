# SDK platform and architecture matrix

## Decision (M01-004)

Every SDK release requires **Windows x64 and Android ARM64**. Both must pass
independently. A Windows host cross-compiling Android binaries can verify
compilation, but only an Android ARM64 run can verify the Android runtime.

The matrix describes release requirements. No builds or packages are available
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

## Documentation checks

For policy changes, compare the targets in the [README](README.md) with the
required rows above, resolve each local link and run `git diff --cached --check`
after staging. These checks provide no runtime compatibility evidence.
