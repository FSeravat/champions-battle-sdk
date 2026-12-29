# ADR 004 - Error handling and logging

## Approval status

Proposed for FCT-26, pending owner approval.

## Context

Live and Batch share the [offline pipeline](003-offline-pipeline.md).
Recovery must work with logging disabled.

## Options

Vendor messages vary by platform and can contain private input. Use typed
statuses for control flow and optional structured records for diagnosis.

## Decision

### Status and recovery

Core classifies failures. The SDK facade and bindings preserve the
[API conventions](002-public-api.md) with a typed C++ status and stable
fixed-width C codes. Never reuse published values.

| Status | Example | Outcome |
| --- | --- | --- |
| ok | Finish empty Live input or drain a valid zero-frame recording | Successful completion |
| invalid_argument | Zero capacity or missing required callback | Reject start |
| unsupported | Batch disabled | Reject start |
| resource_limit | Requested capacity exceeds limit | Reject start |
| invalid_argument | Live timestamp decreases from 40 to 39 ms | Reject frame |
| resource_limit | Oversized Live frame | Reject frame |
| would_block | Live queue full | Reject frame |
| closed | Submit after finish | Input stays closed |
| invalid_argument | Decreasing Batch timestamp | Fatal |
| io_error | Unreadable recording | Fatal |
| decode_error | Empty file or corrupt stream | Fatal |
| engine_error | Recognition engine fails | Fatal |
| cancelled | Cancellation wins before first frame | Stop |

Rejected starts return synchronously without handles or callbacks.
Rejected frames leave ownership and ordering unchanged. Correct the input
or retry after capacity returns. Batch pauses at capacity. No automatic
retry. Unknown labels are successful observations. Preserve raw text and
confidence in results and mark missing values explicitly unknown.

Fatal errors stop only this operation. First committed terminal outcome
wins. Cancellation is idempotent and nonblocking. On failure or cancellation
discard pending work, preserve delivered results, let active callbacks
return and deliver only the terminal callback next, exactly once. Wait
reports its status after return. Release cancels unfinished work, joins
the worker and frees resources even after failure.

### Structured diagnostics

Logging defaults to off, including console, files and platform logs.
With a host sink enabled, report a fatal worker failure once before terminal
delivery. Synchronous rejections return status directly. Success and
cancellation produce no logs. Example for a corrupt Batch header

```json
{"mode":"batch","stage":"decode","severity":"error","status":"decode_error","timestamp_ms":null}
```

Use live or batch, stage input, decode or recognition, severity error and
the terminal code. Use signed 64-bit media milliseconds or null if unknown.

### Privacy

Allow only the example fields with controlled values even in debug builds.
Exclude media, OCR text, labels, player identifiers, paths, pointers,
credentials, exception messages and vendor output. Never upload automatically.
Hosts control retention under the [security policy](../SECURITY.md).

### Callback isolation

Serialize diagnostics and results on the same operation worker outside SDK
locks. Operations may overlap. Copy borrowed views before returning and
retain context through completion. Only cancellation is callback-safe.
Never wait or release there. Callbacks must return promptly and must not
throw. Catch language exceptions in adapters before crossing C or worker
boundaries. Drop failed diagnostics without recursive logging, retries or
changes to results or status. Keep no backlog. A slow sink delays its worker.

## Evidence

Run `python tests/check_structure.py` and
`python -B -m unittest discover -s tests` for sections, links, statuses
and example validation. Future runtime tests must cover cancellation races,
throwing sinks, redaction and cleanup on both release platforms.

## Consequences

Hosts must inspect status even if no record arrives. Restricted fields
limit troubleshooting detail. No runtime interface ships with this proposal.

## Licensing

No new dependency is required.

## Reversibility

Revise before publication. Version incompatible changes after release
and retain existing status mappings during migration.
