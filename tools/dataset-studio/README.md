# Dataset Studio development

Studio is an independent, offline development tool. Use the
[headless workflow](../../docs/dataset-studio-cli.md) for an offline
PowerShell sequence from reviewed workspace to approved package. Use the
[Windows desktop](../../docs/dataset-studio-workspace.md#desktop-session)
to manage local projects and resume progress. Use the headless
[project commands](../../docs/dataset-studio-workspace.md) to create, open,
save progress, duplicate and migrate local workspaces. Configure
[OCR categories, languages and layouts](../../docs/dataset-studio-workspace.md#ocr-taxonomy)
with `project taxonomy`. Use the
[video commands](../../docs/dataset-studio-video.md) to inspect headers,
register local videos and update their locations after a move.
Use [source reviews](../../docs/dataset-studio-provenance.md) to record
permissions, group related clips and check export rights for selected labels.
Use [project extract](../../docs/dataset-studio-extraction.md) for local
MP4 H.264 and HEVC with the approved external executable. Use the
[Windows measurements](../../docs/dataset-studio-performance.md) to plan
cache space and retry interrupted jobs. Use the
[frame catalog](../../docs/dataset-studio-catalog.md) to page through
frames, inspect their extraction settings and find missing images.
Use [frame review](../../docs/dataset-studio-selection.md) to compare
duplicates, inspect quality signals and record reversible exclusions.
Use [project stats](../../docs/dataset-studio-statistics.md) to find
blocked samples and gaps in reviewed OCR coverage before export.
Use [project split](../../docs/dataset-studio-splitting.md) to partition
verified samples by source and recheck saved holdout boundaries.
Run [project validate](../../docs/dataset-studio-validation.md) to check
export eligibility, inspect blocking errors and review coverage warnings.
Use [project export](../../docs/dataset-studio-export.md) to publish
a versioned OCR package or generate a synthetic holdout example.
Open the [desktop browser](../../docs/dataset-studio-browser.md) with
Alt+B to inspect cached frames, change inclusion and resume a review.
Press B in the browser to [edit boxes and preview crops](../../docs/dataset-studio-browser.md#edit-text-regions).
Select a crop and press T to [transcribe exact text](../../docs/dataset-studio-browser.md#transcribe-a-crop).
Use **Verify saved text** for human review and Ctrl+Z or Ctrl+Y in
**Boxes** to [undo or redo saved edits](../../docs/dataset-studio-browser.md#verify-and-revise).
The [OCR assistance evaluation](../../docs/dataset-studio-ocr-assistance.md)
uses a separate synthetic replay. Studio remains manual.
There is no installer yet.
See [ADR 014](../../docs/014-dataset-studio.md) for service boundaries and
[ADR 015](../../docs/015-studio-packaging.md) for provisioning decisions.
See [annotation extensions](../../docs/dataset-studio-extensions.md) for a
test-only object detection example and the limits of the OCR format.

## Windows x64 quick start

Use a clean checkout, Git for Windows, PowerShell and the repository's
external **CPython 3.13 x64** with the standard library and `venv`. Use a
trusted, separately verified local installation. Verify its publisher and
installer digest against your approved source before setup. Studio does
not distribute or select a Python installer. No admin rights, SDK build,
package index, wheel cache, network connection or activation is needed.

From the repository root, point `$python` at that base interpreter. Choose a
**new** local directory outside the checkout. The example uses LocalAppData.

```powershell
$python = 'C:\Python313\python.exe'
$studio = 'tools\dataset-studio\studio.py'
$environment = Join-Path $env:LOCALAPPDATA 'DatasetStudio\dev'
& $python -I -B $studio setup $environment
$dev = Join-Path $environment 'Scripts\python.exe'
& $dev -I -B $studio launch --smoke
& $dev -I -B $studio launch
& $dev -I -B $studio test
```

Use a Windows desktop session. The smoke command creates a hidden native
window, pumps messages until the storage settings load, then prints
`Dataset Studio desktop ready (offline).` and exits. Normal launch opens
**Projects**. Close the window before running the tests. Expect a passing
`unittest` summary. Check `$LASTEXITCODE` after each command.
Reuse the last two commands for daily development. `-I` isolates Python
from user packages, Python environment variables and the working directory.
`-B` keeps bytecode out of the tree. The test command discovers only
`tools/dataset-studio/tests/`. It exercises a fresh setup and launch with
Python socket and process creation blocked, checks failures and verifies
ignore rules in a temporary Git repository. Hidden Win32 controls exercise
project operations, focus, settings, restart and worker failure during
navigation. The isolated run reports one skipped contract probe module.
Run the [contract checks](../../docs/dataset-studio-format.md#reproduce-the-examples)
separately in the evaluation environment.

Setup creates a virtual environment without pip or system packages.
Its local `studio-environment.json` records the exact Python build and
SHA-256 fingerprints of the base executable, runtime DLL, virtual
environment configuration and lock. Launch and tests check for drift and
require an empty site-packages directory. These checks assume trusted local
files. They cannot establish the origin of the initial installation.

If Python is missing or incompatible, supply the correct local executable.
If setup is interrupted, the destination already exists, or a check fails
after an update, verify the prerequisite and lock again, then repeat setup
with a fresh directory. Setup never clears an existing directory. Retire
the old environment after verifying the replacement. Keep data separate.

## Dependency lock and refresh

[dependencies.lock.json](dependencies.lock.json) locks runtime and
development packages separately. Both package sets are empty. The external
section pins one optional FFmpeg executable by digest. Only MP4 extraction
requires its explicit path. Setup, launch and ordinary tests never locate,
download or install it. Changes to any lock section invalidate an existing
environment. Repeat setup in a fresh directory after updating the checkout.

For a refresh, record feasibility and [license approval](../../LICENSE-REVIEW.md)
for each exact Windows build and transitive artifact, including scope,
reviewer, date and evidence in the [inventory](../../THIRD-PARTY.md).
Compute SHA-256 with `Get-FileHash -Algorithm SHA256` on verified local
artifacts. Review exact names, versions, filenames and hashes in the
appropriate lock sections together with the required provisioner change.
Require local-only, hash-checked installation with indexes disabled and
tests for missing and mismatched artifacts. Recreate the environment and
repeat offline and SDK checks. Never freeze an ambient environment or
copy the probe inventory into the lock.

## Local files and SDK isolation

Keep workspaces, source media, assets, private evidence, caches, reports
and exports in access-controlled storage outside Git. The tool's
[ignore rules](.gitignore) are a fallback. Use synthetic inputs for tests.
Inspect `git status --short --ignored tools/dataset-studio` and the staged
diff before committing. Never force-add recordings or unauthorized data.

Run the repository checks separately from the root with the base Python.

```powershell
& $python tests/check_structure.py
& $python -B -m unittest discover -s tests
```

For SDK isolation follow [ADR 015's comparison](../../docs/015-studio-packaging.md#evidence).
Use disposable copies of the same revision, first omitting this tool and
then restoring it and provisioning externally. Keep the source and build
paths and toolchain fixed across clean Release builds. Run
`python -B tests/check_build.py -A x64` with MSVC and repeat with the
[Android ARM64 toolchain settings](../../.github/workflows/native.yml).
For each Batch setting compare the vcpkg manifest, CMake target dependencies
and archive inputs, installed relative paths and sizes. Expect identical
inputs and zero additional files or bytes. Studio has no SDK build or
runtime dependency.
