# ADR 001 - Offline module boundaries

## Decision

See [proposed error handling and logging conventions](004-errors-and-logging.md).

Keep one native C++20 recognition pipeline for both release targets in the
[platform matrix](../PLATFORMS.md). Each directory below owns its private
implementation and lists its allowed direct dependencies. These are logical
boundaries enforced through target-scoped includes. Internal object libraries
share their include directories with direct dependents and keep src private.
Only champions-sdk exposes installed headers and packages the enabled objects.

| Directory | Responsibility |
| --- | --- |
| [champions-batch](../modules/champions-batch/README.md) | Decode local recordings and process frames in order. |
| [champions-core](../modules/champions-core/README.md) | Shared frame views, timestamps, errors and resource limits. |
| [champions-domain](../modules/champions-domain/README.md) | Battle entities, observations, unknown values and events. |
| [champions-exporters](../modules/champions-exporters/README.md) | Serialize results to caller-selected local outputs. |
| [champions-extractors](../modules/champions-extractors/README.md) | Read regions and emit raw observations. |
| [champions-layouts](../modules/champions-layouts/README.md) | Screen layouts and region coordinates. |
| [champions-live](../modules/champions-live/README.md) | Schedule caller-supplied frames and deliver events. |
| [champions-ocr](../modules/champions-ocr/README.md) | Local text recognition and confidence scores. |
| [champions-parser](../modules/champions-parser/README.md) | Interpret observations and reconstruct battle state. |
| [champions-sdk](../modules/champions-sdk/README.md) | Public C++ facade and C ABI, compose enabled modes. |
| [champions-vision](../modules/champions-vision/README.md) | Frame preprocessing and image operations. |

Live accepts frames from the caller. Applications own device access, permissions,
screen recording and capture lifetimes. Never open a camera, desktop or capture
card inside a module. Batch alone may adapt a local file decoder. A live-only
build must omit Batch and work without FFmpeg. No decoder or engine is selected
here. Review feasibility and [licenses](../THIRD-PARTY.md) before adoption.

Both modes feed frames through the same extractors and parser. Keep raw text,
confidence and explicit unknowns when interpretation fails. Neither mode may
require a network, credentials, database or backend, or upload observations.
Future APIs must specify frame ownership, bounded queues, callback threads,
errors and cancellation before asynchronous use. See the proposed
[public API conventions](002-public-api.md) and the proposed
[data layers and dependency choices](003-offline-pipeline.md).
The proposed [native memory conventions](006-native-memory.md) expand buffer
ownership, allocator boundaries, callback retention and disposal invariants.
The [core frame descriptor](010-frame.md) applies these rules to shared
image metadata and borrowed pixel storage.
The proposed [initial JSON event contract](007-json-events.md) separates raw
evidence, interpretation, state and optional local export. Its versioned schema
introduces no runtime API or serializer dependency.

## Supporting directories

- [Bindings](../bindings/README.md) and [samples](../samples/README.md) consume
  public interfaces. Native modules never depend on either.
- [Tests](../tests/check_structure.py) own automated checks and future contract
  tests. Use [fixtures](../fixtures/README.md) without physical devices.
- Keep architecture decisions and usage guides in docs.
- The accepted [Dataset Studio boundaries](014-dataset-studio.md) and
  [Windows provisioning policy](015-studio-packaging.md) keep dataset
  preparation and benchmark tooling outside the native dependency graph.
  The [approved dataset format](dataset-studio-format.md) describes editing
  snapshots and portable OCR packages.

## Recording a decision

Copy the [ADR template](adr-template.md) into this directory using the next
unused number in both the filename and title. Reserve 001 for this guide.
Replace the prompts,
explain inapplicable sections and submit the proposal for review. Keep the
status Proposed while required evidence or approvals are missing. Record
Accepted or Rejected with the review outcome. When replacing an accepted
decision, mark it Superseded and link the two records in both directions.

The structure check rejects reused numbers and mismatched titles, requires
nonempty template sections and resolves local file links. Reviewers verify
the evidence and approvals in each new record. Older links to the second
003 and 009 refer to [dependency resolution](011-dependencies.md) and
[ONNX Runtime](012-onnx-runtime.md) respectively.

## Verification

Run `python tests/check_structure.py` from the root with Python 3.9+.
CI runs the same command. Exit zero means the scaffold, dependency lists and
local guide links are consistent and no listed capture headers were included.
Missing or empty module descriptions, unexpected modules, unknown or cyclic
dependencies and detected capture includes fail with a diagnostic.
The header scan catches common direct includes only. Review indirect and
platform-specific capture access manually. The [native build](../README.md)
checks compilation and packaging separately. Neither check validates recognition.

Run `python -B -m unittest discover -s tests` for isolated regression cases.
