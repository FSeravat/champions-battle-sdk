# Dataset Studio format · 0.1.0

## Approval status

Felipe Costa Tavares (owner) approved all five version 0.1.0 contracts on
2026-12-30 in the [FCT-279](https://linear.app/felipe-tavares-consulting/issue/FCT-279)
discussion. The [reviewed revision](https://github.com/FSeravat/champions-battle-sdk/commit/a598790d9633bed55cb7ff82c2605d7e04011fa1)
in [PR #47](https://github.com/FSeravat/champions-battle-sdk/pull/47) covers
the schemas, package layout, compatibility and migration rules under
[ADR 014](014-dataset-studio.md).

See [local projects](dataset-studio-workspace.md) for private storage and
recovery. Use the [export service](dataset-studio-export.md) to publish
a reviewed snapshot. Use the [standalone benchmark reader](ocr-benchmark-inputs.md)
to verify a pinned export and select a split.
The synthetic packages below test interchange only. They provide no
accuracy or permission evidence.

## Source schemas

Register these JSON Schema Draft 2020-12 resources by their exact `$id`
in a local registry. Enable date format assertions. Reject unresolved
references offline. Validate against the requested root, then apply the
cross-record checks below. Object fields are closed except opaque payloads
and explicitly keyed maps.

| File | Scope |
| --- | --- |
| [Records](../tools/dataset-studio/schemas/records-0.1.0.schema.json) | Shared definitions only. Includes IDs, frame geometry and redacted sources. |
| [Workspace](../tools/dataset-studio/schemas/workspace-0.1.0.schema.json) | Logical snapshot of a project, including pending and excluded work. Empty arrays allow a new project. |
| [Annotation](../tools/dataset-studio/schemas/annotation-0.1.0.schema.json) | One region revision with a typed payload and a review decision. |
| [Sample](../tools/dataset-studio/schemas/sample-0.1.0.schema.json) | One portable JSONL row. Constrains the annotation to verified OCR and adds crop, digest and split. |
| [Manifest](../tools/dataset-studio/schemas/manifest-0.1.0.schema.json) | One nonempty package. Pins row format, lineage, split policy, checksums and reports. |

### Identity and geometry

Assign opaque IDs once. Use lowercase ASCII starting with a letter, then
letters, digits, underscore or hyphen, at most 64 characters. Never encode
paths, identities or label text in IDs. Enforce uniqueness per entity kind
within a snapshot. Preserve IDs across relocation, review and re-export.
A project copy gets a new project ID. Use positive, increasing revisions
for edits and never reuse a retired identity for different content.

- `source_id` binds immutable source bytes by SHA-256. Changing permission
  updates the source revision. Replacing media requires a new identity.
- `sequence_id` groups a continuous sequence, including related excerpts
  spanning sources. Reuse the same ID for every frame in the group.
- `frame_id` resolves exactly one source, zero-based stream and zero-based
  presentation index. Record integer elapsed `time_ms` from clip start.
  Repeated timestamps need distinct indices. Never infer missing timing.
- `sample_id` identifies a region on one frame. Moving the box or editing
  text increments the annotation revision and resets review to pending.
  Keep one current revision per ID. History, private reviewer references,
  evidence, decoder configuration and job checkpoints stay in local storage.
- Resolve each reference. In original decoded pixels from the top left,
  require `0 <= left < right <= width` and `0 <= top < bottom <= height`.
  Exclude right and bottom. Never store preview or scaled coordinates.

### Annotated example

In the [editing snapshot](../tools/dataset-studio/examples/workspace.json),
`source-a` is the eight grayscale bytes 0 through 7 in row order.
`frame-a` is the first 4 × 2 frame of `sequence-a`.

| Sample | Interpretation |
| --- | --- |
| `label-a` | Full frame. Two leading spaces, quoted Japanese text, comma, decomposed and composed accents, LF, emoji and a trailing space all matter. |
| `label-b` | Last pixel at [3, 1, 4, 2). Verified empty text is the string `""`. |
| `label-c` | Unreadable. OCR `text: null` requires a reason. Exclusions always require a reason code. |
| `label-d` | Unknown type. Keep its entire payload read-only and prevent export or scoring of that row. |

Use the pair `type` and `type_version` to select a payload schema. Only
`ocr` at `0.1.0` is understood. Treat a future version of OCR as opaque too.
Register new type validators explicitly before editing or exporting them.
Unsupported envelope versions fail even when the payload looks familiar.
The [extension review](dataset-studio-extensions.md) shows how a test-only
validator reuses this envelope without widening the portable OCR contract.

For OCR, store the exact Unicode transcription in `payload.text`.
Never trim, normalize, case-fold, guess unreadable text or turn a machine
suggestion into a verified label. Keep model observations and confidence
separately in private workspace records. Missing confidence stays unknown.
Only a human may mark a resolved string verified, with null reason.
An uncertain sample stays pending with a reason or is explicitly excluded.
Normalize a separate copy only under a pinned scoring configuration.

Use project-defined stable `category_id` and `layout_id` values. Preserve
retired IDs and pin their meanings with the dataset revision. Language
uses a restricted tag syntax (two or three lowercase letters, optional
title-case script, optional uppercase two-letter or three-digit region),
for example `ja`, `pt-BR`, `zh-Hant` or `mul`. Check configured values
separately. Use `unknown` for unavailable metadata.

## Package layout and checks

Each package contains exactly `manifest.json`, `README.md`, `samples.jsonl`,
`samples.csv` and one `images/crop-<sample_id>.png` per sample. All paths
are package-relative with forward slashes. Reject absolute paths, links,
traversal, aliases, collisions and access outside the package root.
Require a lossless, non-interlaced 8-bit grayscale or RGB PNG, no alpha,
animation, rotation, identifying metadata or resampling. Decoded dimensions
must equal right minus left by bottom minus top. Reject other encodings,
missing or corrupt files and mismatched crops.

Use lowercase SHA-256 over exact bytes including line endings. The manifest
hashes both tables and usage README. Each row hashes the encoded image.
Store the manifest digest externally to avoid self-reference. For
[FCT-19](https://linear.app/felipe-tavares-consulting/issue/FCT-19),
retrieve by dataset ID, immutable revision and manifest digest. Pin split,
model ID, model version, model digest and scoring configuration alongside
benchmark results. Verify compatibility before use. Never substitute a
different revision, model or split.

### Tables

Use UTF-8 without BOM. Reject malformed Unicode, duplicate JSON keys and
non-finite numbers. Write rows in ascending ASCII sample ID order, one
per verified region. Require the same rows and values in both tables.

- [JSONL](../tools/dataset-studio/examples/samples.jsonl) is authoritative.
  Write one sample object per LF-terminated line, escape control characters
  inside strings and forbid blank lines.
- [CSV](../tools/dataset-studio/examples/samples.csv) uses this fixed header
  order. Quote every field including headers, double embedded quotes,
  separate with commas and end records with LF. Preserve embedded CR and LF
  inside quotes. Disable newline translation and spreadsheet type inference.
  Treat values as data even when they resemble formulas.

```text
schema_version,sample_id,revision,frame_id,left,top,right,bottom,category_id,language,layout_id,review,type,type_version,text,image,sha256,split
```

The first fifteen fields come from `annotation`. Expand `box` in order,
flatten `payload.text` to `text`, and restore the invariant `reason: null`
on reconstruction. Use unsigned decimal integers without leading zeros
for revision and coordinates. All other cells are strings. The last three
fields come directly from the sample. Reject missing or extra cells.

### Authorization and reports

Compare the [local manifest](../tools/dataset-studio/examples/local.manifest.json)
with the [redistributable revision](../tools/dataset-studio/examples/redistributable.manifest.json).
Revision 2 retains sample IDs and checksums but records a new source decision
and revalidation of snapshot 8. A distribution flag alone cannot grant rights.

- Include only referenced frames and sources. Record origin, creation date,
  source digest, ordered transformation codes and a redacted decision ID.
  Follow the [fixture policy](../fixtures/README.md). Keep personal data,
  original paths, video and consent evidence outside the package.
- Require documented grants covering capture, retention, annotation, export
  and evaluation. Require separate redistribution permission for publication.
  Dates use UTC calendar days. Expiry is the first prohibited day. Only
  explicit `never` has no end date. Check at validation, publication and
  use. Block missing, unknown, expired, disputed or withdrawn rights.
  A historical report alone cannot establish current consent.
- Record split rule, version, seed and nonempty split names in `splitting`.
  Each row selects one declared split. A source, sequence or non-null
  duplicate group must never cross splits, including transitive connections.
  Null means no duplicate group assigned. A split name confers no usage rights.
  See [grouped splitting](dataset-studio-splitting.md) for private policy
  settings, checks and regeneration.
- Inline `validation` binds the policy, version, check date, warning codes
  and zero errors to the exact snapshot revision. Invalidate on changes to
  data, rights, assignment or policy. Reconcile `statistics` totals by split
  against actual rows. Reject stale reports or undeclared splits.

Report the record kind, field or row, safe ID if available, and corrective
action. For example, `label-b: check box against original dimensions` or
`snapshot_revision: repeat validation`. Never log private values.
Stop before publication or scoring on any failure.

## Compatibility and migration

Version workspace, annotation, sample and manifest schemas independently
of each other, dataset revisions, SDK events and ABI. This version pins
exactly 0.1.0 throughout. Reject missing, malformed or unsupported versions
before editing or consuming data. Never silently upgrade or download a schema.

Follow [ADR 005](005-versioning.md). Before 1.0, reserve patches for
compatible fixes and announce breaks in minor releases. Within a stable
major, new readers must accept older records. Optional additions require
a minor release and proven old-reader tolerance with unchanged defaults.
Closed schemas and the fixed CSV header require a new compatible reader
before adding fields. Breaking changes to required fields, types, units,
closed enums or unknown semantics require a new stable major.

There is no released predecessor. For an approved migration, validate the
old version, back it up, transform a separate copy and validate the target.
Compare IDs, literal text, opaque payloads, geometry, decisions, hashes
and split membership before committing atomically. On failure retain the
original. Never rewrite a published package. Issue a new revision and
retain its predecessor for rollback. The test-only 0.0.1 rename illustrates
this process without establishing support for that version.

## Reproduce the examples

Use the isolated [feasibility environment](../tools/dataset-studio/docs/feasibility.md)
with Python 3.13 and the jsonschema 4.25.1 probe dependencies. These remain
evaluation-only under [ADR 015](015-studio-packaging.md). From the repository
root run the following in PowerShell.

```powershell
Push-Location tools/dataset-studio
python -B -m unittest discover -s tests -v
Pop-Location
python -B tools/dataset-studio/tests/example_packages.py (Join-Path $env:TEMP ([guid]::NewGuid()))
```

The final command creates local and redistributable example directories
under a fresh temporary path. The tests generate the same files in temporary
storage, check schemas, [negative cases](../tools/dataset-studio/tests/invalid.json),
table fidelity, hashes and selected cross-record invariants. Synthetic pixels
stand in for crops. See [validation](dataset-studio-validation.md) and the
[export example](dataset-studio-export.md#synthetic-example) for checks
using the current Studio services.
