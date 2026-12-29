# Contributing to Champions Battle SDK

Follow the [Code of Conduct](CODE_OF_CONDUCT.md). Search existing issues
before opening one. For suspected vulnerabilities, follow [SECURITY.md](SECURITY.md)
and keep details private.

Choose a [bug report](.github/ISSUE_TEMPLATE/bug.md) for unexpected behavior,
a [feature request](.github/ISSUE_TEMPLATE/feature.md) for a new capability,
or a [contribution proposal](.github/ISSUE_TEMPLATE/contribution.md) to coordinate
work you intend to implement. Use English and mark missing evidence as unknown.

## Local setup

Clone the repository with Git and install Python 3.13. From the repository
root, run the same checks as the [structure workflow](.github/workflows/structure.yml)
before editing and again before submitting.

```sh
python tests/check_structure.py
python -B -m unittest discover -s tests
```

For native work install CMake 3.23+ and a C++20 toolchain. Follow the
[native build guide](README.md#native-build) for Visual Studio 2022 on Windows
x64 or Ninja and the Android NDK on ARM64 Android targets. Set
`ANDROID_NDK_HOME` to the NDK root for Android. Check both build modes
with `python tests/check_presets.py windows` on Windows or
`python3 tests/check_presets.py android` on the Android build host.

## Continuous integration

Pushes and pull requests run four jobs. The workflows grant only
`contents: read`, disable checkout credential persistence and pin actions
to full commits. Verify the corresponding upstream release tag when updating
a pin. Runner images and Python 3.13 patch versions may change.

| Job | Checks | Time limit |
| --- | --- | --- |
| structure | Repository checks and Python tests above | 10 minutes |
| quality | [Formatting and static analysis](README.md#c-formatting-and-static-analysis) for the SDK and consumer | 15 minutes |
| windows | Debug and Release presets, installed consumers and [GoogleTest smoke tests](README.md#native-smoke-tests) | 30 minutes |
| android | Debug and Release presets and installed consumers, cross-compiled for ARM64 | 30 minutes |

For a failed job, open the workflow run and download
`diagnostics-<job>-<attempt>` within seven days. The
[step shell](tools/ci-shell.sh) appends standard output and errors from
`run` steps to `checks.log` while streaming them to the console. A failing
command or pipeline stops the step. The upload selects only that file.
Keep secrets and private data out of check output. Artifact files do not
receive console masking.

Use the Actions console for checkout, Python setup and upload errors.
Failures before the first command, cancellations and timeouts can leave
no diagnostic artifact. A missing log produces a warning on upload.
[Native build records](docs/native-compilation.md) are collected separately,
including on successful builds. Android binaries are compiled only.
The logging regression test runs during Python discovery when Bash is
available (Git Bash on Windows). It checks empty output, appending and
failure propagation.

## Test expectations

- For documentation, check links, examples and required sections against the
  current implementation. Preview Markdown and read each prompt as a contributor.
- For behavior changes, add a regression case and cover valid, empty, invalid
  and boundary inputs. Exercise failure, cancellation and cleanup where relevant.
  Use deterministic fakes and synthetic or authorized fixtures. Remove private data.
- For C++ changes, run the [quality checks](README.md#c-formatting-and-static-analysis)
  and check affected targets against [native CI](.github/workflows/native.yml),
  including the installed consumer for packaging or public interface changes.

## Pull request scope

Keep each PR focused on one outcome. Link the issue, summarize the change
and list exact commands, platforms, results and any skipped checks with reasons.
Update examples and configuration references alongside behavior changes.

Respect the [module boundaries](docs/architecture.md). Live and Batch share
recognition. Keep FFmpeg optional for live-only builds. Normal extraction
must work offline without accounts, keys or automatic uploads. Preserve raw
observations and explicit unknowns. Keep capture and hosted services outside the SDK.

Explain changes to ownership, callback threads, resource limits and
[API/ABI compatibility](docs/005-versioning.md). Discuss new architectural
decisions using the [ADR template](docs/adr-template.md). Obtain feasibility
and [license approval](LICENSE-REVIEW.md) before committing to a new dependency.
