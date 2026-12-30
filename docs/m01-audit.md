# Milestone 1 audit • Project Foundation & Architecture

**2026-12-30 · [FCT-269](https://linear.app/felipe-tavares-consulting/issue/FCT-269) · [audited tree](https://github.com/FSeravat/champions-battle-sdk/tree/a4e6cb0df98dc337d643adbfcb6786857ec9ff40)**

**Keep the milestone open.** Both required targets compile and the baseline CI
tests pass. The OCR comparison is missing. OpenCV and ONNX Runtime have
incomplete target evidence. The SDK license and candidate redistribution
decisions still need approval. No engine, decoder or new API ships with this audit.

## Exit criteria

| [Milestone requirement](https://linear.app/felipe-tavares-consulting/project/champions-battle-sdk-3e1747426491/overview#milestone-84a2bf48-ae02-43a5-8eb6-696afcb83b66) | Result and evidence at `a4e6cb0` |
| --- | --- |
| Reproducible builds | **Complete for clean build reproduction.** The [presets](../CMakePresets.json), [manifest](../vcpkg.json) and [bootstrap](../tools/bootstrap.py) worked on fresh runners. The [previous native run](https://github.com/FSeravat/champions-battle-sdk/actions/runs/52776160202) also passed at `e27e497`. Runner images, MSVC servicing, CMake and Ninja can change. Bit-for-bit reproducibility is unverified. |
| Passing CI tests | **Complete on the baseline.** [Structure and Python](https://github.com/FSeravat/champions-battle-sdk/actions/runs/52779580451) and [native jobs](https://github.com/FSeravat/champions-battle-sdk/actions/runs/52779580472) passed, including [Ubuntu quality](https://github.com/FSeravat/champions-battle-sdk/actions/runs/52779580472/job/163364736511). These runs predate the corrections below. |
| Windows x64 | **Complete for compilation.** [Windows job](https://github.com/FSeravat/champions-battle-sdk/actions/runs/52779580472/job/163364736112) used CMake 3.31.6 and MSVC 19.44.35230.0. Debug and Release passed. Six CTest cases passed in each Release variant. |
| Android ARM64 | **Complete for cross-compilation.** [Android job](https://github.com/FSeravat/champions-battle-sdk/actions/runs/52779580472/job/163364736866) used CMake 3.31.6, NDK r27c, Clang 18.0.3, arm64-v8a, API 24 and static libc++. Both presets passed. Both native jobs uploaded toolchain reports and compiled installed consumers with Batch off and on. Android runtime and [release gates](../PLATFORMS.md) remain unverified. |
| Critical dependency and licensing risks | **Documented.** [Inventory](../THIRD-PARTY.md), [license review](../LICENSE-REVIEW.md) and the three candidate ADRs below document holds. No final packages exist for notice and transitive dependency inspection. |
| Recorded ADRs | **Complete for foundation decisions.** [Module boundaries](architecture.md) and the linked proposals below cover shared processing, contracts, tooling and candidates. Proposals remain proposals. Number collisions were corrected without accepting any decision. |

## How to read the findings

The 28 linked issues each have four criteria. Each row assesses the specific
deliverable and applicable input, failure and contract checks. The following
shared findings apply to every row.

* **Complete** means the requested deliverable has evidence at its stated
  scope. **Partial** means evidence covers only part of it. **Missing** means
  the deliverable is absent. **Unverified** identifies a claim without a
  confirming observation. A documented policy can be complete while its
  future runtime behavior is unverified.
* For documentation, [structure checks](../tests/check_structure.py) and
  [regressions](../tests/test_structure.py) cover sections, local paths,
  examples and malformed inputs where indicated. For builds, use the same
  revision results above and the local checks below. Tool tests use synthetic
  data. The installed consumer compiles a static library. No application
  execution, binding, extraction, callback race, cancellation latency, resource
  budget or binary compatibility guarantee follows from those builds.
* **Review evidence is unverified across the baseline.** The merged PR query
  below returned empty review lists for the 30 merged PRs through #41.
  Merge history establishes integration only. The audit changes documentation,
  CI and check tooling. No installed header, build option, runtime dependency,
  public symbol or schema changed.

## Requirement findings

| Issue | Deliverable | Evidence, corrections and limits |
| --- | --- | --- |
| [M01-001](https://linear.app/felipe-tavares-consulting/issue/FCT-2) | Complete | [Anonymous clone](initialization.md) returned the audited SHA and empty status. Tracked files contain no consumer application. [Tests](../tests/consumer/CMakeLists.txt) use a compile-only consumer. This closes the previously unverified clone. |
| [M01-002](https://linear.app/felipe-tavares-consulting/issue/FCT-3) | Complete | [License review](../LICENSE-REVIEW.md) records the Apache-2.0 proposal, contributor authority, naming and game IP questions. [Disclaimer](../README.md#license-and-affiliation) claims no rights. The criterion allows documented blockers. Only an authorized decision-maker can approve distribution. |
| [M01-003](https://linear.app/felipe-tavares-consulting/issue/FCT-4) | Partial | [Inventory](../THIRD-PARTY.md) covers vcpkg, test ports, LLVM pins, candidate archives, notices and holds. Updated the historic snapshot, synthetic event and model provenance and NumPy version. Exact transitive notices, generator wheel terms and final package contents remain unverified. No third-party templates or game datasets were found. |
| [M01-004](https://linear.app/felipe-tavares-consulting/issue/FCT-1) | Complete | [Matrix](../PLATFORMS.md) maps native, C ABI and binding packages to the two required targets. Tests reject missing or promoted gates. Packaging remains planned. |
| [M01-005](https://linear.app/felipe-tavares-consulting/issue/FCT-6) | Complete | [Guide](architecture.md) and [targets](../CMakeLists.txt) agree on eleven modules and separate bindings, samples, fixtures, tests and docs. Cycle, empty description and direct capture tests pass. Fixed a missed `.hh` capture include. Indirect access still needs review. |
| [M01-006](https://linear.app/felipe-tavares-consulting/issue/FCT-7) | Complete | [README](../README.md) identifies users, planned outputs, offline Live/Batch, app boundaries and exclusions. Corrected the archive description to include the internal frame implementation. |
| [M01-007](https://linear.app/felipe-tavares-consulting/issue/FCT-5) | Complete | [Fixture strategy](../fixtures/README.md) covers rights, provenance, consent, withdrawal, redaction, restricted storage, language/layout/battle sampling and annotations. Tests check interval, region, whitespace and unknowns. No authorized corpus is implied. |
| [M01-008](https://linear.app/felipe-tavares-consulting/issue/FCT-9) | Complete | [Template](adr-template.md) includes context, options, decision, evidence, consequences, licensing, reversibility and approval. Tests reject empty sections, missing links and now duplicate or inconsistent ADR numbers. |
| [M01-009](https://linear.app/felipe-tavares-consulting/issue/FCT-11) | Complete | [CMake](../CMakeLists.txt) checks C++20, scopes includes, exports `Champions::sdk` and installs the public header. [Build check](../tests/check_build.py) rejects empty/invalid flags and checks both installs. A compiler lacking C++20 was not run. |
| [M01-010](https://linear.app/felipe-tavares-consulting/issue/FCT-10) | Complete | [API conventions](002-public-api.md) specify facade, binding parity, defaults, bounded admission, callbacks, cancellation, errors and ordered milliseconds. Tests cover equal, decreasing and negative times, empty input, corruption and cancellation examples. |
| [M01-011](https://linear.app/felipe-tavares-consulting/issue/FCT-13) | Complete for policy | [Security policy](../SECURITY.md) covers private disclosure, supported versions, hostile media/config, offline operation and no uploads. GitHub private reporting returned `enabled: false`. The fallback commit resolves to an author address. Delivery is unverified. Maintainers should confirm a monitored channel before receiving sensitive details. |
| [M01-012](https://linear.app/felipe-tavares-consulting/issue/FCT-24) | Complete | [Shared pipeline](003-offline-pipeline.md) retains raw and unknown readings, defines layers and keeps FFmpeg Batch-only. [Module boundaries](architecture.md) assign capture to applications. Candidate adoption and Live/Batch replay parity remain unverified. |
| [M01-013](https://linear.app/felipe-tavares-consulting/issue/FCT-21) | Complete for dependency resolution | [ADR 011](011-dependencies.md) documents alternatives, clean checkout, updates and rollback. [Tests](../tests/test_dependencies.py) reject bad pins, unexpected ports and existing destinations. SDK graph empty, GoogleTest 1.17.0#1 test-only. Renumbered the duplicate dependency ADR 003. |
| [M01-014](https://linear.app/felipe-tavares-consulting/issue/FCT-20) | Complete | [Preset check](../tests/check_presets.py) builds four configurations and checks invalid names, CRT, ABI, API and STL. Paths derive from the source and NDK environment. Windows uses dynamic CRT. See local VS limitation below. |
| [M01-015](https://linear.app/felipe-tavares-consulting/issue/FCT-22) | Complete on CI | [Quality probes](../tests/check_quality.py) verify LLVM 18.1.8 pins, empty and clean files, intentional format and nullptr failures. [Scope and exclusions](../README.md#c-formatting-and-static-analysis) distinguish tracked formatting from built translation units. See the local analysis results below. |
| [M01-016](https://linear.app/felipe-tavares-consulting/issue/FCT-23) | Complete | [Memory policy](006-native-memory.md) defines borrows, copies, retained context, handle disposal and allocator boundaries. Tests validate example statuses and retention columns including allocation failure and cancellation. |
| [M01-017](https://linear.app/felipe-tavares-consulting/issue/FCT-26) | Complete | [Error policy](004-errors-and-logging.md) separates rejection and fatal outcomes, isolates callbacks and limits diagnostics. Tests compare API codes and reject extra private fields in the JSON example. |
| [M01-018](https://linear.app/felipe-tavares-consulting/issue/FCT-27) | Complete | [Compatibility policy](005-versioning.md) covers API, ABI, schemas, profiles, models, deprecation and migration. Tests check patch, minor, major and pre-1.0 breaking examples. No released binary pair exists to compare. |
| [M01-019](https://linear.app/felipe-tavares-consulting/issue/FCT-28) | Complete | [Contributor guide](../CONTRIBUTING.md) links conduct, setup, checks, PR scope and [three templates](../.github/ISSUE_TEMPLATE). Structure checks verify template metadata and body and reject an empty template. |
| [M01-020](https://linear.app/felipe-tavares-consulting/issue/FCT-32) | Complete on Windows | [CTest](../tests/CMakeLists.txt) discovers isolated cases with ten-second timeouts. [Build check](../tests/check_build.py) verifies individual filters, runs hardware-free tests and deliberately breaks a disposable Batch flag to require assertion failure. Cross-builds disable smoke tests. |
| [M01-021](https://linear.app/felipe-tavares-consulting/issue/FCT-33) | Complete | [Compilation matrix](native-compilation.md) and the two job logs above record clean compiler, configuration and architecture evidence. Android was cross-built only. |
| [M01-022](https://linear.app/felipe-tavares-consulting/issue/FCT-35) | Complete | [Feasibility assessment](../PLATFORMS.md#feasibility-assessment-m01-022) compares Linux and Apple CPUs, compilers, runtimes, models, decoders and packaging including device/simulator differences. All remain non-gating. No additional platform runtime was validated. |
| [M01-023](https://linear.app/felipe-tavares-consulting/issue/FCT-37) | Complete | [ADR 007](007-json-events.md), [schema](../schemas/events-0.1.0.schema.json) and [tests](../tests/test_event_schema.py) separate observations, OCR, normalization, events, state and export. Fixtures exercise IDs, provenance, time/confidence limits, unknowns, version, empty and failed operations. Added ADR section and link checks. Semantic validation of arbitrary imports remains future work. |
| [M01-024](https://linear.app/felipe-tavares-consulting/issue/FCT-43) | Partial | [Native](../.github/workflows/native.yml) and [structure](../.github/workflows/structure.yml) jobs use SHA-pinned actions and read-only contents. A failing structure check produced no file at the old upload paths. Temporary native logs disappeared on cleanup and quality lacked an uploader. All four now retain command output outside builds. [Tests](../tests/test_workflows.py) check wiring. Actual hosted failure upload remains unverified. |
| [M01-025](https://linear.app/felipe-tavares-consulting/issue/FCT-45) | Partial | [OpenCV ADR](008-opencv-spike.md) and [measurements](opencv-spike-evidence.json) cover Linux operations, Android static/shared sizes and ABI, and Windows world package notices. [Analyzer regressions](../tests/test_opencv_spike.py) now reject absent imgproc and incomplete ABI/module evidence and recognize MSVC 4.11.0 names. Decision remains no-go. |
| [M01-026](https://linear.app/felipe-tavares-consulting/issue/FCT-41) | Partial | [ADR 012](012-onnx-runtime.md), [raw observations](onnx-spike-evidence.json) and [tests](../tests/test_onnx_spike.py) cover seven operators, initialization, peak memory, first/warm latency, sizes, bad inputs and pre-cancellation on a synthetic strip. Windows and an unstable ARM64 emulator matched. This does not establish representative OCR or phone performance. Renumbered the duplicate ONNX ADR 009. |
| [M01-027](https://linear.app/felipe-tavares-consulting/issue/FCT-42) | Complete for evaluation | [FFmpeg proposal](009-ffmpeg.md) compares decoder options, MP4/MKV/WebM codecs, LGPL/GPL profiles, linkage and distribution. [Probe](../tests/check_ffmpeg.py) records synthetic Windows reference cases in the ADR, including empty, invalid and missing files. Android inspection was static. The restricted build, edit-list timing, replacement and licensing remain open. Live and Batch both build without FFmpeg. |
| [M01-028](https://linear.app/felipe-tavares-consulting/issue/FCT-57) | Missing | No PP-OCR/PaddleOCR-compatible candidate comparison, authorized labeled text set, accuracy report or resource measurements were found. [Fixture policy](../fixtures/README.md) and the [synthetic ONNX probe](012-onnx-runtime.md) provide prerequisites only. No model was selected. |

## What still blocks completion

1. **Obtain evidence before selecting OCR.** For M01-028 obtain permission
   and provenance for representative labeled crops and candidate weights,
   dictionaries and preprocessing. Compare the same held-out samples by
   language and layout on both targets. Report counts, exclusions, accuracy,
   latency, peak memory and package cost. Until then recognition quality and
   hardware budgets are unknown. Repeat M01-026 on a fully booted physical
   ARM64 device with the intended graph. The emulator was restarting framework
   processes. Neither the SDK nor CI contains an approved OCR corpus.
2. **Keep dependencies private and unapproved.** M01-025 needs minimal static
   and shared dynamic-CRT VS 2022 probes and an r27c ARM64 device run.
   Resolve 4 KiB shared alignment and missing notices before distribution.
   For M01-027 build and test the proposed profile and timeline behavior
   before promising codec support. The recorded spike experiments were
   reviewed, not rerun. No release toolchain/device pair or cleared inputs
   for the missing trials were available. Do not replace them with a host run.
3. **Close review and verification gaps.** The owner must resolve license
   authority, naming, asset rights and target-specific notices before release.
   Confirm a private reporting route, obtain review, and inspect a failed
   hosted run for the retained diagnostics. The audit did not alter repository
   settings, trigger an intentionally broken remote build or approve an ADR.

## Validation record

The [anonymous clone record](initialization.md) gives the exact commands.
The first sandboxed clone failed during Windows TLS setup. The credential-free
host retry succeeded. The baseline structure check and 40 Python tests passed.
The following GitHub queries supplied the baseline job, review and reporting
observations. See the [audited workflow](https://github.com/FSeravat/champions-battle-sdk/blob/a4e6cb0df98dc337d643adbfcb6786857ec9ff40/.github/workflows/native.yml)
for the exact hosted commands including vcpkg and Windows smoke tests.

```powershell
gh repo view --json visibility,defaultBranchRef
gh run list --branch main -L 8 --json databaseId,name,conclusion,headSha
gh run view 52779580472 --json status,conclusion,jobs --jq '.jobs[] | [.name,.status,.conclusion,.url]'
gh run view 52779580472 --log
gh pr list --state merged --limit 45 --json number,reviews --jq '.[] | [.number, (.reviews | map(.state))]'
gh api repos/FSeravat/champions-battle-sdk/private-vulnerability-reporting
git show -s --format=%ae 5f721fa
```

Local checks used Windows x64, Python 3.14.4, CMake 4.3.1-msvc1, Ninja 1.13.2,
LLVM 18.1.8 and ANDROID_NDK_HOME set to r27c. CI uses Python 3.13.
Commands below omit console redirection to local build logs.

| Command | Observed result |
| --- | --- |
| `py tests/check_structure.py` | Passed after corrections. |
| `py -B -m unittest discover -s tests` | 43 passed after corrections. |
| `py tests/check_quality.py` | Passed version, violation and tracked formatting checks. |
| `py tests/check_presets.py android` | Passed Debug, Release and Android API probes. |
| `py tests/check_presets.py windows` | Failed at Debug configuration with MSB8020. Local VS 2026 lacks v143. Release did not run locally. |
| `py tests/check_build.py -G "Visual Studio 18 2026" -A x64` | Passed both installs and consumers with MSVC 19.52. MSB8029 warned about temporary build paths. No local GoogleTest run. |
| `py tests/check_build.py -G Ninja -DCMAKE_CXX_CLANG_TIDY=clang-tidy` | Failed locally in VS 2026 `type_traits` at `__is_layout_compatible`. The Ubuntu CI job above passed on the baseline. |
| `py tools/measure_opencv.py decide docs/opencv-spike-evidence.json` | Expected `no-go` and exit 1. |
| `git diff --cached --check` | Passed. |

Both Android install and consumer checks passed for Batch off and on,
including the second run with pinned clang-tidy.

```powershell
py tests/check_build.py -G Ninja "-DCMAKE_TOOLCHAIN_FILE=$env:ANDROID_NDK_HOME/build/cmake/android.toolchain.cmake" -DANDROID_ABI=arm64-v8a -DANDROID_PLATFORM=android-24
py tests/check_build.py -G Ninja "-DCMAKE_TOOLCHAIN_FILE=$env:ANDROID_NDK_HOME/build/cmake/android.toolchain.cmake" -DANDROID_ABI=arm64-v8a -DANDROID_PLATFORM=android-24 -DCMAKE_CXX_CLANG_TIDY=clang-tidy
```

Both local logging probes returned 2 and retained `invalid choice` in the
respective files. They validate console capture and exit status only.

```powershell
$env:RUNNER_TEMP = "$PWD/build"
py tests/check_presets.py invalid 2>&1 | Tee-Object -FilePath "$env:RUNNER_TEMP/checks.log" -Append
& "C:\Program Files\Git\bin\bash.exe" -eo pipefail -c 'py tests/check_presets.py invalid 2>&1 | tee -a build/bash.log'
```
