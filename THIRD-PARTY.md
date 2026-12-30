# Third-party dependency and asset inventory

The [Milestone 1 audit](docs/m01-audit.md) reviewed tracked inputs at
`a4e6cb0`, including the [manifest](vcpkg.json), native build, test fixtures
and standalone probes. No Windows x64 or Android ARM64 release package was
available for a binary or transitive notice review.

## Current contents

| Category | Source and version | License | Redistribution obligations | Approval |
| --- | --- | --- | --- | --- |
| SDK libraries (direct and transitive) | None declared | N/A | Nothing bundled | None requested |
| CI dependency manager | [vcpkg](https://github.com/microsoft/vcpkg/tree/ef7dbf94b9198bc58f45951adcf1f041fcbc5ea0), upstream bootstrap, both targets | [MIT](https://github.com/microsoft/vcpkg/blob/ef7dbf94b9198bc58f45951adcf1f041fcbc5ea0/LICENSE.txt) | Nothing bundled, binary redistribution unreviewed | Proposed |
| Optional native tests | [GoogleTest 1.17.0#1](https://github.com/microsoft/vcpkg/blob/ef7dbf94b9198bc58f45951adcf1f041fcbc5ea0/ports/gtest/portfile.cmake), source digest and patches in the pinned port | [BSD-3-Clause](https://github.com/google/googletest/blob/v1.17.0/LICENSE) | No SDK redistribution. Retain notices, conditions and disclaimer if redistributed. No endorsement without permission. | Test evaluation only, approval pending |
| GoogleTest build helpers | [vcpkg-cmake 2024-04-23](https://github.com/microsoft/vcpkg/blob/ef7dbf94b9198bc58f45951adcf1f041fcbc5ea0/ports/vcpkg-cmake/vcpkg.json) and [vcpkg-cmake-config 2024-05-23](https://github.com/microsoft/vcpkg/blob/ef7dbf94b9198bc58f45951adcf1f041fcbc5ea0/ports/vcpkg-cmake-config/vcpkg.json) | MIT | Host tools only, nothing bundled | Approval pending |
| Development checks only | PyPI clang-format and clang-tidy 18.1.8 ([pins](tests/requirements-quality.txt)) | Wheel metadata reports Apache 2.0 | Nothing bundled, redistribution review pending | No distribution approval claimed |
| Third-party models and weights | None present. The ONNX probe generates synthetic weights locally. | N/A | Nothing bundled | None requested |
| Recognition templates and reference images | None present | N/A | Nothing bundled | None requested |
| Datasets and test media | No third-party data or gameplay media. [Event examples](fixtures/events/README.md) revision 1 are original synthetic JSON. | SDK review pending | Repository tests and documentation only | No gameplay clearance inferred |

N/A means the category is empty. For an identified item with missing
evidence, record **unknown** and keep redistribution on hold. The
[SDK license review](LICENSE-REVIEW.md) tracks the pending Apache-2.0
proposal and unresolved naming questions separately. Keep game captures,
artwork and derived data out of examples, tests and packages until cleared.

## Candidate dependency: FFmpeg

**[FFmpeg](https://ffmpeg.org/) — unapproved.** [ADR 009](docs/009-ffmpeg.md)
records the evaluation inputs, SHA-256 digests and redistribution checks.
No binaries, generated clips or build dependencies ship. Live stays independent.

| Evaluation input | Observed license of FFmpeg | Scope and decision |
| --- | --- | --- |
| Bytedeco 7.1-1.5.11 windows-x86_64 | LGPL-3.0-or-later | Shared decoder reference only. Hold distribution. |
| Bytedeco 7.1-1.5.11 android-arm64 | LGPL-3.0-or-later | Shared library inspection only. Hold distribution. |
| Gyan 7.1 from imageio-ffmpeg 0.6.0 win_amd64 | GPL-3.0-or-later | Static test clip generator only. Exclude from packages. |

All three inputs were used unmodified. Transitive terms remain unverified.
The proposed shared LGPL-2.1-or-later profile requires a separate build,
notices, corresponding source, replacement tests and approval for each target.

## Candidate dependency: OpenCV

**[OpenCV 4.11.0](https://github.com/opencv/opencv/releases/tag/4.11.0) — unapproved, no-go for adoption.**
No OpenCV port, binary, or public header is part of the SDK. The proposed
[spike](docs/008-opencv-spike.md) and its
[evidence](docs/opencv-spike-evidence.json) record a minimal `core` and
`imgproc` evaluation. Do not add it to `vcpkg.json` or redistribute a
package until the Windows MSVC gap, the Android device run, and license
approval are closed.

The hashed source tarball is Apache-2.0. SoftFloat and Carotene are
BSD-3-Clause. cpufeatures is Apache-2.0. The official Windows package is a
vc16 world build with import libraries, not an SDK static build. Extracted
notices include FFmpeg LGPL text, ittnotify GPL text, and `ippicv-EULA.rtf`.
Other notice files in that archive were listed and not classified. That
package must not be redistributed. The Android install did not include the
Carotene notice beside `libtegra_hal.a`.

## Candidate dependency: ONNX Runtime

**ONNX Runtime 1.22.0, evaluation only, redistribution on hold.**
The [spike](docs/012-onnx-runtime.md) uses unmodified CPU binaries from
[NuGet](https://www.nuget.org/packages/Microsoft.ML.OnnxRuntime/1.22.0)
on Windows x64 and [Maven Central](https://repo.maven.apache.org/maven2/com/microsoft/onnxruntime/onnxruntime-android/1.22.0/)
on Android ARM64. See the [archive and library digests](docs/onnx-spike-evidence.json).
The Windows package contains the [MIT license](https://github.com/microsoft/onnxruntime/blob/v1.22.0/LICENSE)
and ThirdPartyNotices.txt. The Android AAR contains neither at its root.
Retain copyright and permission notices. Verify the transitive notices,
compiler runtime terms and exact package contents per target before approval.

The local generator uses [ONNX 1.20.1](https://pypi.org/project/onnx/1.20.1/)
(wheel metadata reports Apache-2.0) and [NumPy 2.6.0](https://pypi.org/project/numpy/2.6.0/)
for synthetic inputs and weights. NumPy wheel terms and bundled notices
remain unverified. No redistribution is approved.
No training data, third-party model, generated header, tool or runtime ships.

## Candidate OCR models

[ADR 013](docs/013-ocr-models.md) evaluates two unmodified recognition
graphs with embedded character dictionaries from SWHL/RapidOCR revision
`1cfba2e90fc938db55889873735088de210cc173` on both CPU targets.

| Local evaluation input | License evidence | Scope |
| --- | --- | --- |
| [ch_PP-OCRv3_rec_infer.onnx](https://huggingface.co/SWHL/RapidOCR/blob/1cfba2e90fc938db55889873735088de210cc173/PP-OCRv3/ch_PP-OCRv3_rec_infer.onnx) | Repository tag Apache-2.0 | Unapproved |
| [ch_PP-OCRv4_rec_infer.onnx](https://huggingface.co/SWHL/RapidOCR/blob/1cfba2e90fc938db55889873735088de210cc173/PP-OCRv4/ch_PP-OCRv4_rec_infer.onnx) | Repository tag Apache-2.0 | Unapproved |

See the [measured digests](docs/ocr-spike-evidence.json). Weight, dictionary,
conversion and training-data provenance and terms remain unverified. Hold
redistribution pending separate review, including upstream notices and
license copies. The previous ONNX Runtime restrictions still apply.

The local generator uses unmodified [Pillow 12.2.0](https://pypi.org/project/pillow/12.2.0/)
(wheel metadata reports MIT-CMU) and installed Windows fonts Arial Bold
and Yu Gothic Bold (digests in ADR 013).
Font redistribution rights and renderer dependency notices remain unreviewed.
Only original synthetic strings, code and measurements are tracked. No fonts,
rendered pixels, model files or libraries are distributed.

## Updating and verifying the inventory

1. Run `git ls-files` and compare the table with tracked files, manifests,
   resolved dependencies, build downloads and actual package contents for
   each target. Record any inputs or packages unavailable for review.
2. Replace empty rows as items appear. Record one entry per distinct version
   or configuration with its name, use, targets, upstream URL, immutable
   revision or digest, license evidence, modifications and distribution scope.
   Trace derived assets to their sources and review weights and training data
   separately from model code.
3. Record required notices, license files, source delivery and restrictions,
   plus the approval decision, reviewer, date, scope and evidence link.
   Reopen review when inputs, terms or packaging change. If evidence conflicts,
   a source cannot be verified or a package contains an unlisted item, hold
   the affected distribution and document the discrepancy.
4. Check local links and run `git diff --cached --check` after staging.
   A clean diff checks whitespace only. Verify the recorded obligations
   against the files delivered with each release.
