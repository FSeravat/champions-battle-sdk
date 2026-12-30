# ADR 003 - Shared offline pipeline and data layers

## Approval status

Proposed for FCT-24. Owner review, feasibility results and license approvals
are pending. No engine or decoder has been selected.

## Context

An overlay and a recording review tool should interpret the same ordered
frames consistently. A reviewer also needs to see what the SDK read when
it cannot identify a battle entity. [ADR 001](architecture.md) defines the
C++20 module boundaries. This proposal describes what crosses them.

## Options

Separate Live and Batch parsers could optimize for latency and throughput
independently, but fixes to one could change the interpretation of a replay.
A shared parser returning only resolved events would reduce result size but
lose the evidence needed to diagnose an ambiguous label. Sharing recognition
and retaining observations costs memory but makes both paths comparable.

## Decision

Applications own capture. Live schedules caller frames. Batch decodes local
recordings in presentation order. Both feed the same layers in order.

| Layer | Producer and output |
| --- | --- |
| Frame | Live or Batch supplies a core frame view with elapsed media time in milliseconds. |
| Observation | Extractors use layouts, vision and local OCR to record the region, time, raw text and available confidence. |
| Interpretation | The parser maps observations to domain values, retaining the source observations and marking unresolved values unknown. |
| Battle state and events | The parser applies supported changes in order. The SDK exposes results to callers and optional local exporters. |

For example, if OCR reads `A?B` with confidence 0.42 and no unique match,
keep both values and report an unknown identity. Empty text stays empty.
Missing confidence stays unknown. Neither case justifies guessing an entity
or emitting an event that requires a confirmed identity.

Keep candidate libraries private to their adapters. Evaluate OpenCV for
image operations in vision, as recorded by the proposed
[OpenCV spike](008-opencv-spike.md), and Tesseract for local text recognition in OCR
against smaller task-specific implementations. The proposed
[ONNX Runtime spike](009-onnx-runtime.md) evaluates local neural inference
for a possible private OCR adapter. Compare accuracy, latency,
peak memory and package size on the same authorized inputs. Compare
[FFmpeg](009-ffmpeg.md) with platform decoders for timestamp consistency
and format coverage in Batch alone. Live must build without FFmpeg.
Today `CHAMPIONS_BUILD_BATCH`
defaults to OFF and ON adds only a scaffold, with no decoder dependency.

## Evidence

At revision `6d3c279`, the [build guide](../README.md) describes both
configurations. Run `python tests/check_structure.py` for document structure
and local links. This does not establish runtime feasibility.

Before adoption, replay an authorized lossless clip through Batch and submit
the equivalent frames and times through Live on Windows x64 and Android ARM64.
Compare observations, unknowns and ordered events with identical settings.
Record commands, revisions, fixture IDs, measurements and differences for
both [release targets](../PLATFORMS.md). These trials remain unrun.

## Consequences

Follow the proposed [API conventions](002-public-api.md). Live copies accepted
frames and returns `would_block` at capacity. Batch pauses. Reject malformed
frames before admission. A decoder failure stops processing and preserves
delivered results. Serialize callbacks on the operation worker. Callers must
copy retained views before returning. If cancellation wins, discard pending
work and finish with one cancelled completion. Bound retained observations
to avoid accumulating an entire recording in memory.

Extraction requires no network, account, API key, database or backend.
Never automatically upload media, text or player data. Export is off by
default. This proposal changes no public API, ABI or build setting.

## Licensing

No versions, assets or binaries are added. Before committing to a candidate,
obtain feasibility and [license approval](../LICENSE-REVIEW.md) and record
the exact build, transitive dependencies, licenses and redistribution duties
in the [inventory](../THIRD-PARTY.md). Review OCR language data separately
and include FFmpeg flags and linkage for each target.

## Reversibility

Reject candidates that miss resource limits, change interpretation or fail
review before packaging or exposing any dependency types. Remove the private
adapter and its build inputs, then repeat the comparison and installed
consumer checks. Replacing OCR may require recalibrating confidence. Keep
the original observations available for comparison.
