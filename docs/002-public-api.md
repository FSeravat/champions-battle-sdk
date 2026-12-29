# ADR 002 - Public API conventions

## Approval status

Proposed for FCT-10. Owner review and acceptance are pending.

## Context

[ADR 001](architecture.md) gives Live and Batch one offline recognition
pipeline. Callers need the same interpretation of a frame, event and failure
whether they submit frames themselves or process a recording.

## Options

Blocking calls alone simplify lifetimes but occupy the caller during long
recordings. Independent binding schedulers would duplicate buffering and
ordering rules. Use synchronous admission and a common asynchronous delivery
contract, with blocking completion available to synchronous callers.

## Decision

These conventions guide future interfaces. No symbols or layouts ship yet.
See the proposed [native memory conventions](006-native-memory.md) for
buffer ownership, allocator boundaries, retention and disposal details.

### Facade and languages

Only [champions-sdk](../modules/champions-sdk/README.md) installs headers.
Expose C++20 value types and scoped owners over the same operations as the C
ABI. Keep engine, decoder, scheduler and parser types private. Use opaque C
handles with matching SDK release functions, fixed-width status codes and
length-delimited UTF-8 strings. Never pass STL objects or exceptions across C.
[Bindings](../bindings/README.md) use only that ABI. Preserve numeric codes,
64-bit times, defaults, unknowns and delivery order even when adapting names
or mapping a failure to a language exception.

### Defaults and limits

Select Live or Batch explicitly. Omitted options and the SDK default
initializer both select one pending frame per operation, no frame dropping,
no export and no automatic retry. Validate before starting. Zero capacity,
unknown options and malformed inputs give `invalid_argument`. Publish finite
frame size and queue limits with each implementation. Reject requests above
them with `resource_limit`. A disabled mode gives `unsupported`.

### Synchronous calls and asynchronous delivery

Start validates options and required callbacks synchronously. Failure creates
no handle and schedules no callbacks. Success returns an operation handle.
Live submission copies the frame before returning success. The caller may
reuse its buffer on return. A full queue returns `would_block` without
consuming the frame. Batch pauses decoding at capacity. Finish closes Live
input and drains accepted frames. Batch closes input at end of file.
Submissions after closure return `closed`.

Serialize callbacks on one SDK worker thread per operation, outside SDK
locks. Different operations may overlap. Callback views expire on return.
Copy retained data and keep callback context alive through completion.
Wait blocks until the single terminal callback returns and reports its status.
For synchronous use, start, supply and finish Live input if applicable, then
wait. Release cancels unfinished work, joins the worker and frees SDK resources.
Never wait or release from a callback. Only cancellation is callback-safe.

### Timestamps and ordering

Use signed 64-bit integer milliseconds (`_ms`) from media start, matching
the [fixture conventions](../fixtures/README.md). Live supplies elapsed time.
Batch subtracts the first presentation timestamp and rounds down to whole
milliseconds. Never substitute wall time. Reject missing, negative, overflowing
or decreasing times before admission. A rejected frame leaves ordering state
unchanged. Serialize Live submissions at the caller. Deliver events in accepted
frame order, breaking timestamp ties by admission order and then parser
emission order within a frame. Restart the timeline for each operation.

### Cancellation and errors

Cancellation is thread-safe, nonblocking and idempotent. The first cancellation
or terminal outcome committed wins. If cancellation wins, discard pending work,
allow an active callback to return and deliver only the `cancelled` terminal
callback thereafter. Release or wait for completion before freeing context.
Failures stop processing and preserve delivered results. Only a successful
drain gives `ok`. Use stable codes for control flow and optional diagnostics
for people. Live admission errors are recoverable. Batch timeline errors
terminate with `invalid_argument`. Unreadable files give `io_error`, corrupt
streams give `decode_error` and engine failures give `engine_error`.
An unrecognized label is a successful observation. Preserve raw text and
confidence, marking unavailable confidence and interpretation as unknown.

### Examples

Each row starts a fresh operation with defaults and available capacity.
Frame letters identify input order. Successful Live examples end with finish.

| Input | Accepted frames in delivery order | Terminal status |
| --- | --- | --- |
| Live A@0 B@40 C@40 | A B C | ok |
| Live A@40 B@39 C@40 | A C | ok |
| Live A@-1 B@0 | B | ok |
| Live empty | none | ok |
| Batch valid recording with zero frames | none | ok |
| Batch corrupt header | none | decode_error |
| Live cancelled before first submission | none | cancelled |

In both invalid Live examples the rejected submission returns
`invalid_argument`. An empty file without a valid container is corrupt.

## Evidence

Run `python tests/check_structure.py` and
`python -B -m unittest discover -s tests` from the repository root.
These check document structure, links and example consistency. Runtime
ownership, concurrency and [platform builds](../PLATFORMS.md) remain
unverified until native targets exist.

## Consequences

Copying costs bandwidth and slow callbacks apply backpressure. Applications
own capture. Live must work without FFmpeg. Neither mode requires internet,
accounts, keys, databases or backends. Never automatically upload media,
text or player data. Preserve published defaults and status values. Document
incompatible changes and provide a versioned migration before release.

## Licensing

No dependencies or assets are introduced. Future stack choices require
feasibility and [license review](../LICENSE-REVIEW.md) before adoption.

## Reversibility

If platform tests expose unacceptable copy costs or callback constraints,
revise this proposal and examples before publishing headers. After release,
retain existing entry points while migrating callers and run equivalent
contract tests through C++, C and bindings.
