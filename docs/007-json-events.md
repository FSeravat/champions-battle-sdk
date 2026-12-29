# ADR 007 - Initial JSON event schema

## Approval status

Proposed for FCT-37. This is an experimental 0.1.0 interchange contract;
no runtime serializer, importer or battle-event taxonomy ships here.

## Context

[ADR 003](003-offline-pipeline.md) separates recognition evidence from
interpretation. Live and Batch need the same offline JSON representation,
following [API conventions](002-public-api.md) and
[memory ownership](006-native-memory.md).

## Options

A flattened event loses evidence when parsing fails. Separate collections
retain raw readings independently of successful interpretation. Use JSON
Schema draft 2020-12 as a local, language-neutral contract without selecting
a runtime JSON library.

## Decision

The normative [schema](../schemas/events-0.1.0.schema.json) defines one
operation document. Every collection and metadata field is required; empty
collections are valid. UTF-8 JSON uses unique object keys and finite numbers.
Readers must reject duplicate keys before schema validation.

### Layers and provenance

`observations` records frame regions in pixels (top-left origin, positive
width/height). `raw_ocr` retains exact text, including empty text and whitespace;
null means no reading. `normalized_text` stores a separate derived string and
references its OCR record. It never replaces raw text. `events` describes
interpreted changes; `state` holds derived snapshots, never raw evidence.
Their `data` objects remain extension points for FCT-177's battle taxonomy.
An unresolved event type is null; do not invent a battle event requiring a
confirmed identity. Unknown data values use null, never guessed values.

All records carry operation-local, globally unique within the document IDs,
elapsed `timestamp_ms`, confidence and provenance. IDs are opaque strings,
not player identifiers. Provenance identifies the producing component and
version; source IDs refer only to earlier layers: observation -> OCR ->
normalized text -> event -> state. Events may also reference observations,
OCR or normalized text directly. State may reference those layers or events.
Observations have no source IDs. References must resolve in this document;
the schema checks structure, while consumers must check these relationships.
Provenance does not embed media, paths or external URLs. Unavailable producer
versions are null. An empty source list means no supporting evidence was
available and must not be interpreted as confirmation.

### Time, unknowns and ordering

Times are nonnegative signed 64-bit integer milliseconds from media start,
following ADR 002; no wall-clock substitution. Each collection is ordered by
nondecreasing time with stable insertion order on ties. IDs and reference
ordering do not determine chronology. Consumers must preserve exact 64-bit
integers (including in bindings), not round through floating point.
Confidence is a finite number in [0, 1] or null, never defaulted to zero.
Each record's `unknowns` lists field paths relative to that record and a
reason: `unavailable`, `unrecognized`, `ambiguous`, `redacted` or `failed`.
Every null semantic field must have a corresponding entry; empty text is
known and needs none. Paths use dot-separated property names; producers
must avoid dots in extension field names. Consumers check path resolution.

### Export, failures and compatibility

`export` is null by default. When explicitly enabled by the host, it records
`format: json` and `destination: local`; it does not configure uploads or
embed a destination path. Export is a representation step, never evidence.
Normal extraction needs no network, account or key. Schema resolution is
local; its URN does not require fetching anything.

`completion` is null while processing, or a status from ADR 004. A finished
empty operation has status `ok` and empty collections. A failed or cancelled
operation retains already delivered records and reports its terminal status;
failure creates no fabricated OCR, event or state record. Runtime callback
views remain borrowed until return; hosts copy retained JSON as in ADR 006.

Malformed JSON, missing fields, invalid numbers, unresolved references,
duplicate IDs, inconsistent unknowns or decreasing times are
`invalid_argument` on a future import boundary, with no partial mutation.
A well-formed unsupported schema version is `unsupported`; inspect the
version before validating against this exact-version schema. No importer
exists yet. Resource limits must be checked before allocation by future
implementations; this schema does not authorize unbounded retention.

`schema_version` is independent of SDK/component versions per
[ADR 005](005-versioning.md). Writers emit 0.1.0 exactly. Readers preserve
unknown fields; additional properties are allowed for forward compatibility.
Incompatible pre-1.0 revisions increment the minor version and require a
migration preserving raw text and unknowns. This changes no native ABI.

## Evidence

Synthetic [fixtures](../fixtures/events/valid.json) cover all layers,
including ambiguous OCR; [empty](../fixtures/events/empty.json) and
[failure](../fixtures/events/failure.json) documents cover terminal outcomes.
Run `python tests/check_structure.py` and
`python -B -m unittest discover -s tests`. Contract tests exercise the schema's
supported keywords locally without adding a runtime dependency. Relationship,
ordering and unknown-path rules above require additional semantic checks
when a reader is implemented. Native Windows/Android runtime behavior is
unverified; no native target changes here.

## Consequences

Evidence consumes space. Hosts control local retention and export. Initial
events deliberately lack battle-specific payload semantics until FCT-177.

## Licensing

Only original synthetic text and repository-owned definitions are added.
No third-party library, model or media is adopted.

## Reversibility

Revise this experimental contract before publication. Keep original records
and versioned schemas when migrating; never overwrite evidence in place.
