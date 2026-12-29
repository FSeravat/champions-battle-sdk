# ADR 003 - Pin native dependency resolution

## Approval status

Proposed for FCT-21. Owner, review date, feasibility and license approval pending.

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
The empty dependency array is intentional. No FFmpeg or other ports are
approved. Existing direct CMake builds remain available offline.

## Evidence

From a clean checkout with Git, Python 3 and the native prerequisites,
run the commands in [native CI](../.github/workflows/native.yml) from
the repository root using PowerShell on Windows or Bash on Linux for
Android. Use a clean environment without overlay ports or custom registries.
Bootstrap requires network access. Use a fresh destination each time.
The build check configures, builds, installs and compiles a consumer with
Batch off and on. On Windows, the 2025.06.13 checkout bootstrapped vcpkg-tool 2025-06-02
after retrying a blocked download. Running the resulting executable with
install --dry-run --triplet x64-windows and again with rm64-android
reported no pending packages. Native builds await CI confirmation.

Run `python -B -m unittest discover -s tests` for manifest validation.
Malformed JSON, missing or invalid pins and unexpected dependency inputs
fail before checkout. Existing directories are refused. Git or bootstrap
errors stop setup and may leave a partial directory for inspection.

## Consequences

To update, resolve a reviewed upstream release to a full commit, change
the baseline and inventory together, and repeat both clean jobs. Review
bootstrap changes and record results before merging. Before adding ports,
obtain feasibility and licensing approval, replace the empty-list guard
with reviewed exact versions and features, and compare resolved direct
and transitive versions on both targets. This pins dependency resolution
only. Host compilers, CMake and the Android NDK can still vary.
Runtime networking, ownership, callbacks and public ABI are unchanged.

## Licensing

The [inventory](../THIRD-PARTY.md) tracks the build tool. No tool files
ship in the SDK. Follow the [license review](../LICENSE-REVIEW.md) before
redistribution.

## Reversibility

If a revision breaks either target, restore the previous manifest and
inventory and rebuild from scratch. While the graph is empty, removing
bootstrap and restoring the direct native CI commands also works.
