# ADR 011 - Pin native dependency resolution

## Approval status

Proposed for FCT-21 and the FCT-32 test setup. Owner review, feasibility
and license approval remain pending.

## Context

Both targets share the offline modules in [ADR 001](architecture.md).
Neither Live nor Batch currently needs any external library.

## Options

Plain CMake keeps the empty build offline but provides no shared port
registry. A system vcpkg installation can vary across runners. A dedicated
checkout costs download time and disk space but fixes both the CMake
integration and registry for each build.

## Decision

Use the full builtin-baseline in [vcpkg.json](../vcpkg.json) as the Git
revision for CI. The checkout also specifies the bootstrap tool version.
The empty SDK dependency array is intentional. OpenCV stays out of this
manifest; the [spike](008-opencv-spike.md) is a no-go for adoption.
Existing direct CMake builds remain available offline without FFmpeg or test dependencies.

Only the optional `tests` feature selects GoogleTest 1.17.0 (port revision 1).
The native test build requests it before CMake loads the vcpkg toolchain.
The [smoke executable](../tests/CMakeLists.txt) consumes the SDK and links
GoogleTest privately. This keeps the install and cross-builds independent
of a host test runner. A local package of the same version also works.

## Evidence

From a clean checkout with Git, Python 3 and the native prerequisites,
run the commands in [native CI](../.github/workflows/native.yml) from
the repository root using PowerShell on Windows or Bash on Linux for
Android. Use a clean environment without overlay ports or custom registries.
Bootstrap requires network access. Use a fresh destination each time.
The build check configures, builds, installs and compiles a consumer with
Batch off and on. On Windows, the 2025.06.13 checkout bootstrapped vcpkg-tool 2025-06-02
after retrying a blocked download. Running the resulting executable with
`install --dry-run --triplet x64-windows` and again with `arm64-android`
reported no pending packages with the test feature off. See the
[native smoke test guide](../README.md#native-smoke-tests) for the
discovery, isolation and failure checks.

On Windows x64 with Visual Studio 2026, the pinned vcpkg tool could
resolve the default graph but could not select this newer compiler for
GoogleTest. A local build of the port's checksum-verified upstream source
passed both Release variants, including the deliberate failure check, and
parallel Debug tests with Batch enabled. CI uses Visual Studio 2022.

Run `python -B -m unittest discover -s tests` for manifest validation.
Malformed JSON, missing or invalid pins and unexpected dependency inputs
fail before checkout. Existing directories are refused. Git or bootstrap
errors stop setup and may leave a partial directory for inspection.

## Consequences

To update, resolve a reviewed upstream release to a full commit, change
the baseline and inventory together, and repeat both clean jobs. Review
bootstrap changes and record results before merging. Keep the manifest,
[bootstrap guard](../tools/bootstrap.py) and test package version in sync.
Obtain feasibility and licensing approval before adopting new ports and
compare resolved direct and transitive versions on both targets. This pins
dependency resolution only. Host compilers, CMake and the Android NDK can
still vary.
Runtime networking, ownership, callbacks and public ABI are unchanged.

## Licensing

The [inventory](../THIRD-PARTY.md) tracks the build and test tools. No tool files
ship in the SDK. Follow the [license review](../LICENSE-REVIEW.md) before
redistribution.

## Reversibility

If a revision breaks either target, restore the previous manifest,
guard and inventory and rebuild from scratch. Omit `--smoke` from the
Windows build check to run the SDK and consumer checks alone.
