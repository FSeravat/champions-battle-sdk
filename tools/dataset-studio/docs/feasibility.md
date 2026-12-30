# Dataset Studio on Windows x64 · feasibility and licensing

[FCT-277 / DST-002](https://linear.app/felipe-tavares-consulting/issue/FCT-277) · 30 December 2026 · SDK base `d1a907d` · no issue comments at review

**Recommendation for owner review.** Continue with an isolated CPython 3.13
environment, Qt Widgets, SQLite and local JSON Schema validation. Use pytest
for Studio tests. Evaluate a separately installed, verified FFmpeg executable
for frame extraction. Defer OpenCV. **No decoder qualifies for adoption yet.**
Both paths lost a requested timestamp in two fixtures. All components remain
on hold for adoption and redistribution.

## Decision matrix

Alternatives are design comparisons. Measurements below cover only the listed
builds. The [inventory](../../../THIRD-PARTY.md#dataset-studio-candidates-fct-277)
records obligations by artifact, including transitive dependencies.

| Candidate and disposition | Evidence and trade-off | Alternative and remaining gate |
| --- | --- | --- |
| CPython 3.13.9 AMD64 · prefer external 3.13 | Matches the [contributor baseline](../../../CONTRIBUTING.md) and [CI](../../../.github/workflows/structure.yml). All 16 wheels installed without compilation. | 3.12 would split the baseline. This PySide6 build requires Python >=3.9 and <3.14. Retest an approved, maintained patch and installer on clean x64 Windows. |
| PySide6-Essentials 6.9.3 · prefer Widgets conditionally | Native Windows event loop and image widget worked. Essentials avoids pulling the complete PySide6 Addons set but still includes unused plugins. | Tkinter with Canvas can reduce third-party setup on Python installations with Tcl/Tk. Compare zoom, large-image interaction and DPI. Resolve Qt module and license scope first. |
| OpenCV 4.11.0 headless wheel · defer | Conversion worked. Its bundled decoder yielded unusable MKV timestamps. NumPy and a second FFmpeg build increase review scope. | Try Qt image operations for display and cropping. Reopen for specific vision operations only after pixel parity and wheel review. |
| FFmpeg 7.1 CLI · external evaluation only | Raw frames and presentation timestamps make gaps observable. Reject the measured GPL bundle for delivery. | Windows Media Foundation avoids shipping FFmpeg but requires OS-specific codec, timing and pixel checks. Compare on a clean host with and without optional codecs. |
| SQLite 3.50.4 via `sqlite3` · prefer local workspace | Commit, rollback and reopen worked without a server. | JSON files are inspectable but require separate atomic multi-record updates and indexing. Test migration, locking, interrupted writes and recovery. |
| jsonschema 4.25.1 · prefer local Draft 2020-12 | Validated an in-memory resource and rejected an unknown reference. | Handwritten checks avoid wheels but risk drift from portable schemas. Verify the eventual dialect, offline resource set, formats and separate cross-record invariants. |
| pytest 8.4.2 · Studio tests only | Parameterized clips and explicit expected failures worked. | Standard-library unittest avoids six wheels and already runs SDK tests. Keep it for the SDK and as fallback if test dependencies fail review. |

## Windows observations

Windows 11 build 26300, x64 CPython 3.13.9 (MSC 1944), pip 25.2.
The [build record](candidate-builds.json) gives archive sources, hashes,
selected binary fingerprints, notice filenames, SQLite source ID and both
FFmpeg configurations. The Python executable's Authenticode signature
validated as Python Software Foundation. The NuGet digest was measured
locally. All 16 wheel digests matched the filenames and SHA-256 values
in PyPI release JSON. No wheel was rebuilt.

The [optional probe](../probe_candidates.py) ran with **11 passes and
3 expected failures**. The timing failures below remain open. Only original
synthetic inputs were used. The probe creates clips in temporary storage
and removes them on fixture teardown.

- **GUI** — Qt 6.9.3 selected `windows`. A hidden 64 × 64 red image
  rendered through a label, its center pixel matched and the event loop
  exited with code 0. No interactive review, DPI or packaged plugin test.
- **Persistence** — a duplicate primary key rolled back the second
  transaction. Reopening the file returned only the first row with its
  spaces intact. `integrity_check` returned `ok`. No crash simulation.
- **Validation** — a local URN reference accepted integer zero. Missing,
  negative and string values failed. An empty registry failed to resolve
  the URN. This is a toy schema, independent of SDK events.
- **Invalid media** — a seven-byte invalid MP4 failed to open in OpenCV.
  FFmpeg returned nonzero with no frame bytes.

### Synthetic streaming comparison

The Gyan executable generated three 64 × 64 `testsrc2` frames at 25 Hz
with `setpts=N*(N+1)/2` and passthrough timing. It also decoded each file
to a pipe read in 12,288-byte BGR frames. Times below are `showinfo`
presentation times relative to the first frame. OpenCV used `CAP_FFMPEG`,
sequential reads, grayscale conversion and `CAP_PROP_POS_MSEC` after each
read. Each row reports milliseconds in output order. No pixel equivalence
or independent encoder conformance was measured.

| Container and video | Fixture muxing | FFmpeg CLI | OpenCV | Outcome |
| --- | --- | --- | --- | --- |
| MP4 H.264 and HEVC, MOV H.264 | `-use_editlist 0` | 0, 40, 120 | 0, 40, 120 | 3 passes |
| MP4 H.264, MOV H.264 | Default | 0, 40 | 0, 40 | 2 expected failures |
| MKV H.264 | Default | 0, 40, 120 | 0, −2⁶³, −2⁶³ | 1 expected failure |
| MKV HEVC and VP9, AVI MJPEG, WebM VP8 | Default | 0, 40, 120 | 0, 40, 120 | 4 passes |

The negative values cannot identify samples. Reject missing timestamps.
The MP4 and MOV results do not isolate the cause between fixture generation,
container edits and decoding. Compare against an independent timeline and
inspect packet discard flags before setting a policy. Do not ignore edit
lists globally. [ADR 009](../../../docs/009-ffmpeg.md) flags the MP4 risk.

For [import](https://linear.app/felipe-tavares-consulting/issue/FCT-282)
and [extraction](https://linear.app/felipe-tavares-consulting/issue/FCT-283),
still test metadata and track selection, profiles, rotation, HDR, damaged
streams, seek, cancellation, restart and recordings over 1 GB with memory
and disk measurements. A file protocol whitelist on generated inputs
provides no isolation from nested file references. Verify local-only I/O,
limits and frame-to-timestamp pairing before accepting user media.

## Reproduce the evaluation

Use an empty temporary directory outside the checkout. Stage the NuGet
archive as `python.zip` and the 16 exact wheel filenames under `wheels/`,
using the sources in the build record. Acquisition required network access.
From the repository root in PowerShell, point `$root` at that directory.
Use a fresh destination per run.

```powershell
$builds = Get-Content -Raw tools/dataset-studio/docs/candidate-builds.json | ConvertFrom-Json
$archive = Join-Path $root 'python.zip'
if ((Get-FileHash $archive).Hash -ne $builds.python_sha256) { throw 'Python hash mismatch' }
Expand-Archive $archive "$root\python"
$py = "$root\python\tools\python.exe"
if ((Get-AuthenticodeSignature $py).Status -ne 'Valid') { throw 'Check Python signature' }
$files = foreach ($wheel in $builds.wheels) {
    $path = Join-Path "$root\wheels" $wheel.file
    if ((Get-FileHash $path).Hash -ne $wheel.sha256) { throw $wheel.file }
    $path
}
& $py -m venv "$root\env"
$probe = "$root\env\Scripts\python.exe"
& $probe -m pip --isolated install --no-index --no-cache-dir @files
& $probe -m pip check
& $probe -B -m pytest -p no:cacheprovider -qs -rxX tools/dataset-studio/probe_candidates.py
```

Inspect the wheel ZIP entries against the notice paths. Check the executable
in `imageio_ffmpeg/binaries` with `-version` and `-hide_banner -L`.
Compare `cv2.getBuildInformation()` and printable configuration and license
strings in the OpenCV video I/O DLL. The flags for this DLL are embedded
strings, not a verified source build.

## Installation and approval scope

Local wheel installation with indexes and cache disabled succeeded and
`pip check` found no broken requirements. This host already had system
components and network access. A disconnected clean machine, absent CRT,
restricted user, installer, updates and network monitoring remain untested.

Prefer separately provisioned Python and a local environment. Require an
explicit decoder path, verify its build, flags and codec capabilities, and
report unavailable formats without downloading anything. A custom CLI
would need local input and pipe output, raw video conversion and timing
support beyond ADR 009's proposed library-only profile. Evaluate a minimal
non-GPL build without version3 or nonfree options. No such build was run.
External installation increases version and support variability. Bundling
makes versions predictable but transfers source, notice, replacement and
update duties to the distributor. Treat sharing an offline cache as a
separate distribution review.

**Architecture accepted on 2026-12-30** in [FCT-278](https://linear.app/felipe-tavares-consulting/issue/FCT-278).
[ADR 014](../../../docs/014-dataset-studio.md) defines Studio boundaries.
[ADR 015](../../../docs/015-studio-packaging.md) sets the external provisioning
direction. Each runtime and test dependency still needs a build-specific
decision for Windows x64 Studio development. Record approver,
reviewers, date, exact artifacts, permitted uses, exclusions and evidence.
Require separate feasibility and license sign-off for any cache, executable
or installer. Reopen review on version, flags, plugin or packaging changes.
The [SDK license proposal](../../../LICENSE-REVIEW.md) remains pending.

Keep the [survey boundary](discovery-report.md), [OpenCV hold](../../../docs/008-opencv-spike.md)
and [native dependency policy](../../../docs/011-dependencies.md). This
experiment changes no SDK manifest, build, package or CI job. Dataset
permissions and distribution approval remain separate.
