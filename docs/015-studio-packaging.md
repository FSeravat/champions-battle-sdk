# ADR 015 - Dataset Studio dependencies and Windows packaging

## Approval status

Accepted on 2026-12-30 by Felipe Costa Tavares (owner and reviewer) in the
[FCT-278](https://linear.app/felipe-tavares-consulting/issue/FCT-278) discussion.
The [decision recorded in PR #46](https://github.com/FSeravat/champions-battle-sdk/pull/46)
covers dependency isolation, candidate evaluation priorities and external
provisioning for Windows x64. Installer format, redistribution and builds
outside the limited approval below remain open.

On 2026-12-30 Felipe Costa Tavares approved metadata-only registration
and relocation for [FCT-282](https://linear.app/felipe-tavares-consulting/issue/FCT-282).
This amendment covers the internal Python standard-library adapter only.

On 2026-12-30 Felipe Costa Tavares approved the external Gyan FFmpeg 7.1
essentials Windows x64 executable for local offline development in
[FCT-283](https://linear.app/felipe-tavares-consulting/issue/FCT-283).
The [inventory](../THIRD-PARTY.md#studio-decoder-binaries) identifies the
exact build and scope. The [MP4 checks](dataset-studio-extraction.md)
verify independent presentation times and pixel equivalence for H.264
and HEVC. No redistribution, installer or SDK use is approved.

On 2026-12-30 Felipe Costa Tavares approved native Windows controls via
the CPython standard library's `ctypes` for the
[FCT-286](https://linear.app/felipe-tavares-consulting/issue/FCT-286)
desktop shell. Use the Windows x64 system libraries for the dialog and
message loop. Keep these bindings inside the desktop package. The lock
stays empty. Qt adoption and redistribution remain separate decisions.

## Context

[ADR 014](014-dataset-studio.md) defines an offline development tool.
[ADR 001](architecture.md) and proposed [ADR 011](011-dependencies.md)
keep native dependencies private and the SDK graph small. A Studio install
must add zero files, dependencies or attributable bytes to either SDK build.

## Options

| Windows route | Reproducibility and offline use | Distribution cost |
| --- | --- | --- |
| Use system defaults | Variable interpreter, plugins and codecs | Low setup effort, hard to reproduce failures |
| Bundle everything | Predictable clean install if verified | Distributor owns updates, notices, source and replacement obligations |
| Verify external prerequisites and install from a local lock | Repeatable after provisioning, extra user setup | Can review individual builds and defer bundling |

## Decision

Use verified external prerequisites and version Studio independently.
[FCT-280](https://linear.app/felipe-tavares-consulting/issue/FCT-280)
owns a Studio-only lock with exact versions and hashes, separate development
dependencies and an isolated environment outside the checkout. Add builds
to the lock only after feasibility and license approval. Provision
from verified local artifacts with indexes disabled. Fail with local setup
instructions for missing or mismatched prerequisites. Never fetch on launch.

| Candidate from [FCT-277](https://linear.app/felipe-tavares-consulting/issue/FCT-277) | Proposed scope and remaining decision |
| --- | --- |
| CPython 3.13.9 x64 and SQLite 3.50.4 | Prefer separately installed 3.13 and standard-library storage. Verify maintained patch, installer, locking and crash recovery |
| PySide6-Essentials and shiboken6 6.9.3 | Desktop Widgets only. Verify DPI, image interaction and exact Qt plugin set |
| jsonschema 4.25.1 | Local validation only. Verify offline schema registry and cross-record checks |
| pytest 8.4.2 | Studio development tests only. Keep SDK checks on unittest |
| FFmpeg 7.1 CLI | Allow only the locked Gyan executable supplied separately for local MP4 extraction on Windows x64. Reject delivery of the executable or its wheel. |
| opencv-python-headless 4.11.0.86 | Defer, including NumPy and the bundled decoder. Revisit only for measured image-processing needs |

Allow the [local video service](dataset-studio-video.md) to probe headers,
register sources and verify relocation by digest without a decoder.
Record `metadata_only` capability. Registration provides no assurance of
payload integrity, playback or frame timing.

For frame extraction, require an explicit executable path and verify
decoder identity, flags and codec support before starting a restricted
worker. Deny network and secondary file access. An unavailable decoder
blocks frame extraction.
Keep frame editing, validation and export usable offline.

[FCT-303](https://linear.app/felipe-tavares-consulting/issue/FCT-303)
owns clean disconnected install, launch, upgrade and removal tests and
selection of a separately approved distribution with notices. Keep Studio
and the benchmark reader out of CMake targets, vcpkg features, runtime
loading, public headers and SDK install rules. Native CI and consumers
must work with the entire Studio directory and environment absent.

## Evidence

[PR #45](https://github.com/FSeravat/champions-battle-sdk/pull/45) records
the [Windows probe and commands](../tools/dataset-studio/docs/feasibility.md).
Eleven checks passed and three expected failures remain. Both decoders
lost a requested timestamp on synthetic MP4 and MOV inputs. OpenCV also
reported invalid MKV times. The cause of the missing frames remains open.
Local wheel installation on a connected host leaves offline setup unverified.

At SDK base `30f30ba`, reviewed [targets and installs](../CMakeLists.txt),
[manifest](../vcpkg.json) and [native CI](../.github/workflows/native.yml).
On Windows x64 with CPython 3.13.9, CMake 4.3.1-msvc1 and MSVC 19.52,
`python -B tests/check_build.py -A x64` built and installed Release with
Batch off and on and compiled both installed consumers. Each install listed
the SDK archive, build header and two CMake package files. No Studio input
was required. No native build files changed.

For scaffolding and release, repeat the [build check](../tests/check_build.py)
with Studio absent and provisioned, holding revision, toolchain and settings
fixed. Use the Android ARM64 job in native CI as well as Windows x64.
Compare resolved dependencies, link inputs, installed relative paths and
binary sizes per mode. Investigate every delta and fail on any Studio
dependency, file or attributable growth. The script alone checks headers
and consumer compilation. The [Android ARM64 build](https://github.com/FSeravat/champions-battle-sdk/actions/runs/52844986705/job/163587868364)
passed at `8c11e37`. Paired size measurements on both platforms require a
Studio distribution and remain outstanding.

## Consequences

The local environment costs setup time and disk space. Users can replace
prerequisites, so check versions on each launch. Keep decoder buffers,
cancellation and worker notifications inside Studio per ADR 014. Live
requires no FFmpeg and shares offline recognition with Batch. SDK API,
ABI, callbacks, observations and unknown handling remain unchanged.

## Licensing

No software or media added. The [build record](../tools/dataset-studio/docs/candidate-builds.json)
and [license inventory](../THIRD-PARTY.md#dataset-studio-candidates-fct-277)
identify tested artifacts, terms and transitive gaps. Resolve Python notices,
SQLite provenance, Qt licensing and replacement rights, validator and test
wheel notices, and decoder source, build flags and codec rights separately.
External installation grants no redistribution rights.

Before adoption, link feasibility and [license decisions](../LICENSE-REVIEW.md)
for each exact digest, use, target, reviewer and date. Require separate
review for any shared cache, bundle or installer. Reopen on version, plugin,
flag or packaging changes. No SDK dependency proposal is superseded.

## Reversibility

Before distributing artifacts, drop a failing adapter or restore the last
verified lock and recreate the environment. Retest offline launch, workspace
reopen, export compatibility and both SDK modes. After distribution, a
withdrawn build also requires replacement instructions, notice review and
support for existing workspace revisions.
