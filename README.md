# Champions Battle SDK

Champions Battle SDK is a planned offline C++20 library for extracting
structured battle data from Pokémon Champions footage. It is for developers
building live overlays, recording review tools, and local analysis workflows.
The goal is to let applications interpret the same battle consistently
whether they process it live or replay a recording.

## Current status

This repository contains architecture decisions, native build scaffolding
and an internal [frame descriptor](docs/010-frame.md) for Live and Batch.
There is no runnable SDK, extraction API, or release package yet.
OpenCV is not an SDK dependency. The proposed [OpenCV spike](docs/008-opencv-spike.md)
is a no-go for adoption until the recorded Windows MSVC and Android runtime evidence exists.
The [ONNX Runtime spike](docs/012-onnx-runtime.md) measures a synthetic model
on Windows x64 and emulated Android ARM64. The [OCR comparison](docs/013-ocr-models.md)
evaluates two PP-OCR recognizers on synthetic text. The standalone
[benchmark reader](docs/ocr-benchmark-inputs.md) verifies exported OCR datasets.
The SDK still has no inference engine.
Every release will require Windows x64 and Android ARM64. Native CI checks
compilation; runtime support is not verified. Other platforms are for evaluation only. See the
[platform matrix](PLATFORMS.md).
The [Milestone 1 audit](docs/m01-audit.md) maps each foundation requirement
to its evidence and lists the remaining validation and approval work.

Report suspected vulnerabilities privately. See the [security policy](SECURITY.md)
for reporting instructions, version support and safe input handling.
See the proposed [versioning and compatibility policy](docs/005-versioning.md)
for release numbers, compatibility checks and migration rules.
See the proposed [native memory conventions](docs/006-native-memory.md)
for buffer ownership, handle lifetimes and cleanup across language boundaries.

## Native build

See [ADR 011](docs/011-dependencies.md) for reproducible native dependency setup and updates.
See the [native compilation matrix](docs/native-compilation.md) for CI toolchain
selection, validation commands and retained compiler evidence.

Use CMake 3.23 or newer and a C++20 compiler with standard library support
for `std::span`. Configuration rejects missing C++20 compiler support.
Compilation checks the library in each module. Run the configure and build
commands for your chosen preset from the repository root. The presets are
defined in `CMakePresets.json`.

| Target | Development | Release | Runtime |
| --- | --- | --- | --- |
| Visual Studio 2022 with C++ tools, x64 | `windows-debug` | `windows-release` | Dynamic MSVC CRT (/MDd in Debug, /MD in Release) |
| Android NDK with Ninja, arm64-v8a, API 24 | `android-debug` | `android-release` | Static libc++ |

```sh
cmake --preset windows-debug
cmake --build --preset windows-debug
cmake --preset android-release
cmake --build --preset android-release
```

Use the same name for both steps. Each preset has its own single configuration
in `build/<preset>`. Unknown names and the explicit empty form `--preset=` fail;
`--preset ""` may instead configure without a preset. Android requires
`ANDROID_NDK_HOME` pointing to the NDK root. A missing toolchain or generator
fails configuration. These settings are build defaults, with distribution
requirements tracked in the [platform matrix](PLATFORMS.md).

In a clean checkout, run `python tests/check_presets.py windows` or
`python3 tests/check_presets.py android` to build both modes and check their
cached settings and invalid names. Android checks cross-compile only.

The existing manual Windows build and install workflow remains available.

```sh
cmake -S . -B build -A x64
cmake --build build --config Release
cmake --install build --config Release --prefix stage
python tests/check_build.py -A x64
```

Live is always included. Batch defaults to OFF. Configure with
`-DCHAMPIONS_BUILD_BATCH=ON` to add its empty target. Only uppercase ON
and OFF are accepted, including on reconfiguration. Empty values fail.
Neither configuration downloads dependencies or uses FFmpeg.

The check builds both variants in temporary directories, checks invalid
settings and compiles an [installed consumer](tests/consumer/CMakeLists.txt).
Pass the absolute stage path as CMAKE_PREFIX_PATH to a consuming project.
Use `find_package(ChampionsBattleSDK CONFIG REQUIRED)` and link
`Champions::sdk`. The only installed header, `<champions/build.hpp>`,
defines CHAMPIONS_BUILD_BATCH as 0 or 1. The static archive contains
module compile checks and the internal frame implementation. See
[native CI](.github/workflows/native.yml) for the Android ARM64 cross-build
command. API 24 is a test configuration.

## Native smoke tests

`CHAMPIONS_BUILD_TESTS` defaults to `OFF`. Use a separate native build
directory and set it to `ON` to enable GoogleTest. Empty values, other
spellings and enabling tests while cross-compiling fail configuration.
The Windows x64 CI setup uses the pinned [vcpkg checkout](docs/011-dependencies.md).
Run these commands in PowerShell from the repository root with a fresh
bootstrap destination. Dependency setup needs network access.

```powershell
New-Item -ItemType Directory -Force build
python tools/bootstrap.py build/vcpkg
$toolchain = "$PWD/build/vcpkg/scripts/buildsystems/vcpkg.cmake"
cmake -S . -B build/smoke -A x64 -DCHAMPIONS_BUILD_TESTS=ON "-DCMAKE_TOOLCHAIN_FILE=$toolchain" -DVCPKG_TARGET_TRIPLET=x64-windows
cmake --build build/smoke --config Release
ctest --test-dir build/smoke -C Release -N
ctest --test-dir build/smoke -C Release --output-on-failure --no-tests=error
```

For an offline build with GoogleTest 1.17.0 already installed, replace
the two toolchain arguments with `-DCMAKE_PREFIX_PATH=<install-prefix>`.
A missing or mismatched package fails configuration. The SDK never links
or installs GoogleTest. Leave tests off for Android cross-builds.

CTest discovers the cases at test time. Each runs in its own process with
a ten-second timeout and needs no devices, media or network. The cases
check that Live exists, the public Batch flag matches the compiled
targets and the core frame view preserves borrowed metadata. Use
`-R BatchMatchesTarget` for the Batch check or `-R '^Frame\.'` for frame cases.
An empty selection or failed assertion returns a nonzero exit status
with the run command above.

Run the full [Windows CI check](.github/workflows/native.yml) with
`python tests/check_build.py --smoke -A x64 "-DCMAKE_TOOLCHAIN_FILE=$toolchain" -DVCPKG_TARGET_TRIPLET=x64-windows`.
It checks both Batch configurations and their installed consumers, verifies
individual test filters and forces a flag mismatch in a temporary build
to confirm that an assertion failure reaches CTest.

## Offline extraction and planned outputs

- **Live** receives frames from the calling application and delivers battle
  events as play unfolds. A live-only build must work without FFmpeg.
- **Batch** decodes a local recording and processes its frames in order.

Both modes share the same recognition pipeline. Extractors read screen
regions and produce observations. The parser uses those observations to
reconstruct battle state and events. If a label cannot be interpreted,
the result keeps the raw text and confidence score and marks the value
as unknown. Callers can inspect the evidence behind a partial result.

The planned [SDK interface](modules/champions-sdk/README.md) exposes results
through C++ and a C ABI. [Exporters](modules/champions-exporters/README.md)
will write results to caller-selected local destinations. No export format
is available yet.

Normal extraction must work without internet access, an external account,
an API key, a database, a backend, or a cloud provider. The SDK must never
automatically upload media, recognized text, or player data.

## Repository scope and non-goals

This repository houses the SDK, bindings, samples, and tests. Consumer
applications and capture services belong in separate repositories.
Applications own device access, permissions, screen recording, and capture
lifetimes. The SDK will not provide a recording app, hosted storage,
authentication, payments, or other backend services.

The SDK describes observed play. Move recommendations, automated gameplay,
memory injection, and traffic interception are out of scope.

## Explore and verify the repository

See [Contributing](CONTRIBUTING.md) to report a bug, propose work or prepare a pull request.

See the [module boundaries and verification guide](docs/architecture.md)
for the recognition pipeline and dependency rules. To run the repository
checks with Git and Python 3.13 installed, use a fresh clone.

```sh
git clone https://github.com/FSeravat/champions-battle-sdk.git
cd champions-battle-sdk
python tests/check_structure.py
python -B -m unittest discover -s tests
```

These checks cover repository structure and its validator. See the
[initialization record](docs/initialization.md) for earlier access checks.

## C++ formatting and static analysis

Run the quality job from the repository root in a clean Python 3.13 virtual
environment with Git, CMake 3.23+, Ninja and a C++20 compiler on PATH.
CI uses Ubuntu 24.04 as an analysis host only. Release builds are unchanged.

```sh
python -m pip install -r tests/requirements-quality.txt
python tests/check_quality.py
python tests/check_build.py -G Ninja -DCMAKE_CXX_CLANG_TIDY=clang-tidy
```

The first check verifies both LLVM versions, accepts empty and clean temporary
files and requires specific errors for bad spacing and a null pointer written
as zero. It then checks tracked .cc, .cpp, .cxx, .h, .hh, .hpp and .hxx files
under modules, bindings, samples, tests and cmake against `.clang-format`.
It skips generated, third_party and vendor directories, templates, fixtures
and untracked files. An empty selection skips only the tracked file check.
Use `clang-format -i path/to/file.cpp` to apply fixes locally.

The last command runs clang-tidy on SDK and consumer translation units with
Batch off and on. It reports selected analyzer, bug, performance and nullptr
checks as errors. Included project headers are filtered by the directories
in `.clang-tidy`. Standalone headers and sources outside those builds get no
separate analysis. Compiler errors still fail the build. Missing tools,
version mismatches, unexpected probe results and violations fail the sequence.

## License and affiliation

Apache-2.0 is proposed and pending approval. This repository makes no
Apache-2.0 license grant. See the [license review](LICENSE-REVIEW.md).
Check the [third-party inventory](THIRD-PARTY.md) before adding dependencies
or distributing assets.

Champions Battle SDK is an independent, unofficial project. It is unaffiliated
with and has no endorsement from The Pokémon Company, Nintendo, Game Freak,
or Creatures. The project claims no ownership of Pokémon names, trademarks,
artwork, or game content and grants no rights to them.
