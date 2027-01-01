# Extending Dataset Studio annotations

The [0.1.0 format](dataset-studio-format.md) can store another kind of
label on a rectangular region of one decoded frame. The reader needs to
understand the common fields to preserve that record. Editing or interpreting
the label also requires an exact match on `(type, type_version)`. Studio
currently understands only `(ocr, 0.1.0)`.

## Worked example

The [object detection fixture](../tools/dataset-studio/tests/object-detection-0.1.0.schema.json)
contains a Draft 2020-12 schema and one synthetic example. It lives under
`tests/` and makes no change to the five approved contracts.

1. Give the object its own `sample_id`, even if an OCR label covers the
   same pixels. On the 4 × 2 example frame, `object-a` covers the right
   half with the half-open box `[2, 0, 4, 2]`. Use `unknown` for unavailable
   metadata. Keep the object class separate from the OCR taxonomy.
2. Validate the shared annotation through the local schema reference.
   The fixture additionally pins `object-detection` at `0.1.0` and accepts
   exactly one payload field, `class_id`, using the existing ID syntax.
   A real writer would also check membership in a versioned class list.
   The workspace checks unique sample IDs, frame references and box bounds.
3. Append the validated example to `snapshot.annotations` and use
   [Workspace.save](../tools/dataset-studio/dataset_studio/services/workspace.py)
   with the current project ID and revision. Reopen to verify the record.
   No separate store, media copy or change to OCR text is needed.
4. A future editor must check source permissions, increment the annotation
   revision and reset review after a class or geometry edit. Preserve the
   sample's frame, type and type version. Changing any of those requires
   a new ID. Keep model suggestions separate from human ground truth.

## What the OCR reader does

An unsupported type or version, including a newer `ocr`, must still have
a valid envelope and an object payload. The workspace preserves the whole
record read-only. It cannot judge whether the payload makes sense. The OCR
editor omits these regions and rejects edits by ID. A direct save that
changes a stored opaque record fails before replacing the project.
Unsupported envelope versions, malformed boxes and missing frames fail
validation even for unknown types.

The [split service](dataset-studio-splitting.md) counts these records as
`unsupported`, including verified ones. A successful [permissions check](dataset-studio-provenance.md)
only establishes rights. The [portable sample schema](../tools/dataset-studio/schemas/sample-0.1.0.schema.json)
rejects unsupported pairs. Never coerce them into CSV text or score them
as OCR. Supporting a new task in a package requires an agreed row format,
compatible reader and scoring policy first.

## Fit of future tasks

| Task | Reusable evidence | Decision still needed |
| --- | --- | --- |
| Object detection | One region and class ID per instance, including overlapping boxes | Define class vocabulary and how a reviewer confirms that no objects are present. |
| Image classification | A full-frame box can label all visible pixels today. | Define a frame target if the label must be independent of a crop. |
| Region recognition | A box on one frame with a typed label | Define allowed labels and whether several may apply to one region. |
| UI element recognition | A box with a layout reference and an element ID in the payload | Define stable element identities across layouts and distinguish hidden from absent. |
| Numeric recognition | Keep displayed text such as `007` in OCR. A separate region label can carry a numeric value. | Specify units, range, precision and unreadable cases before parsing or scoring. |
| Temporal annotations | Existing sequence IDs group frames. Stream and presentation index distinguish repeated timestamps. | Define a versioned interval target with ordered endpoints, inclusion rules and checks for gaps or cross-source spans. A sequence ID alone has no bounds. |
| Battle-state classification | A visible state can use a full-frame label. A state inferred over time needs evidence from multiple frames. | Define evidence links, uncertainty and temporal scope separately from SDK events. |

Defer new target shapes, editors, plugin loading and general validator
registration until a concrete task needs them. Keep the current closed
envelope and follow the [migration rules](dataset-studio-format.md#compatibility-and-migration)
when a target cannot be represented faithfully.

## Reproduce the proof

Run the [Studio tests](../tools/dataset-studio/README.md#windows-x64-quick-start)
for the legacy storage migration, mixed edits and split checks. Run the
[contract checks](dataset-studio-format.md#reproduce-the-examples) separately
for the fixture, invalid payloads, frame bounds and portable row rejection.
The schema validator remains an evaluation dependency only.
