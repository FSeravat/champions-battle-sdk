# ADR 006 - Native memory ownership conventions

## Approval status

Proposed for FCT-23. Owner review and acceptance are pending. No runtime
interface, frame layout, allocator hook or release function ships here.

## Context

[ADR 002](002-public-api.md) defines synchronous admission, asynchronous
delivery and cancellation for the shared offline pipeline in
[ADR 001](architecture.md). Callers on Windows x64 and Android ARM64 need
explicit storage lifetimes across those boundaries. This proposal expands
those conventions without replacing them or implementing future interfaces.

## Options

Transferring caller buffers to the SDK requires compatible allocators and
binding-specific release callbacks. Retaining borrowed frames asynchronously
requires callers to coordinate reuse with workers. Keep the existing Live
copy at admission, use scoped owners internally and borrow callback views
only during delivery. This costs a copy but gives every language the same
lifetime rules without adopting a new allocator or dependency.

## Decision

### Buffers

An owner releases storage; a borrowed view grants temporary access without
transferring ownership. Pointer and length travel together. Read-only views
do not make the underlying storage owned or extend its lifetime.

| Storage | Owner | Borrow ends |
| --- | --- | --- |
| Live frame and its descriptor supplied by the caller | Caller | Submission returns |
| Options, strings and arrays supplied to start | Caller | Start returns; required asynchronous data is copied on success |
| Accepted Live frame copy | SDK operation | Processing or discard finishes |
| Batch decoder frame and recognition scratch storage | SDK operation through private scoped owners | Dependent processing finishes |
| Event, diagnostic and terminal callback views, including nested text and arrays | SDK operation | That callback returns |
| Callback context supplied by the caller | Caller | Completion is observed through wait or release |
| Result copied by the caller during a callback | Caller | Caller disposes it |

Keep input storage valid and unchanged for the entire call. Live submission
copies the full validated frame before returning success, including any
data required after return. The caller may immediately reuse or free its
buffer on return, including on rejection. No submission transfers ownership.
Private Batch adapters keep decoder storage alive until recognition finishes
or copy it before reuse. Never leak vendor frame objects through the facade.

For an optional empty view, length zero permits a null pointer; do not
dereference it. A required frame with zero dimensions or no pixel data is
invalid, even with a non-null pointer. Reject null with positive length,
malformed dimensions or stride, insufficient storage and size arithmetic
overflow with `invalid_argument` before allocation or copying. Valid sizes
above published finite limits give `resource_limit`. A non-null pointer must
refer to accessible storage for its declared extent; the SDK cannot validate
arbitrary addresses. Exact formats and limits belong to future frame APIs.

### Handle lifetimes

Start either returns one owned opaque operation handle or fails with no
handle and no callbacks. Copy necessary options and a Batch path before
success; keep callback context borrowed. On failure roll back partial
initialization and close any SDK-opened resources before returning.

One caller owns each successful handle. Other callers may borrow it only
while that owner keeps it alive. Copying the handle value does not create
another owner. C++ wrappers are movable scoped owners, release on destruction
and leave moved-from wrappers empty. Bindings offer deterministic close or
dispose and keep a single native owner. Finalizers are a fallback, since
release can block and must run outside SDK callbacks.

Finish closes input; cancellation requests termination; wait observes the
terminal callback's return. None releases the handle. Even a completed or
failed operation must be released. Coordinate concurrent users before
release: stop new calls and wait for in-flight host calls, including
cancellation, to return. No caller may use the handle once release begins.
Each operation documents its permitted concurrent calls; Live submissions
remain serialized by the caller as in ADR 002.

### Allocator boundaries

The allocating component supplies the matching destruction path. Caller
storage is freed by the caller; SDK storage is released inside the SDK;
vendor storage is destroyed by its private adapter. Use RAII for native
files, workers, buffers and partial initialization. Prefer unique ownership;
any internal shared owner needs a bounded lifetime and no reference cycles.

Never free SDK memory with host free/delete or return STL containers, C++
exceptions, vendor objects or allocator state across the C ABI. Do not let
the SDK free caller storage. Opaque handles have matching SDK release
functions. If a future API returns an owned buffer, it must specify its
extent and matching SDK release function before publication. Current
callback results remain borrowed; no owned-result API is introduced here.

Keep all SDK allocation/deallocation in the same library/runtime, including
with the dynamic MSVC CRT and Android static libc++ in the
[build presets](../CMakePresets.json). No custom allocator hook is proposed.
Adapters catch failures before C or worker boundaries. Map allocation
exhaustion to `resource_limit`, release partial allocations and apply the
same synchronous rejection or fatal worker cleanup rules as other failures.
Never commit admission or advance ordering until copying succeeds.

### Callback retention

Serialize all callbacks for an operation on its SDK worker outside SDK
locks. Operations may overlap. Every callback argument view, including
nested pointers, expires when that callback returns. Deep-copy retained
results during the callback into caller-owned storage, preserving raw text,
confidence and explicit unknowns. A shallow descriptor copy does not retain
its payload. Keep copies in a caller-bounded queue if forwarding to another
thread; their disposal belongs to the caller.

Keep context, callback functions and binding runtime roots alive before
calling start and through terminal callback return on success. Do not assume
callbacks wait for start to return. Use wait or release on the owning thread
to observe completion before freeing them. Failed start creates no retention
obligation after it returns. Callbacks must return
promptly and must not throw across C or worker boundaries. Bindings catch
language exceptions inside the adapter. Only cancellation is callback-safe;
never wait, release or dispose the owner inside any callback.

### Disposal invariants

1. Reject invalid input before admission. A rejected start schedules no
   callbacks. A rejected frame keeps caller ownership, queue occupancy and
   timestamp ordering unchanged. Roll back temporary copies on rejection.
2. Keep owned storage alive for all dependent views. Bound queued copies and
   scratch storage by published resource limits; no hidden unbounded backlog.
3. Normal drain, fatal failure and cancellation each produce exactly one
   terminal callback under [ADR 004](004-errors-and-logging.md). The first
   committed terminal outcome wins. On cancellation or failure discard
   pending work and allow an active callback to return. Deliver no further
   results; an enabled fatal diagnostic may precede the terminal callback
   per ADR 004. Cancellation emits no diagnostics. Release discarded storage
   once no worker uses it.
4. Release cancels unfinished work, joins the worker and frees all SDK-owned
   resources even after failure. No callback runs after release returns.
   Wait observes completion but the handle still needs release.
5. Release a non-null handle exactly once; it becomes invalid. Passing a
   null handle to release is a no-op. Releasing a stale non-null value twice
   or using it afterward violates the caller contract; do not promise stale
   pointer detection. Wrappers clear their local handle on release so repeated
   close and destruction of an empty wrapper are harmless. Cancellation,
   unlike release of a non-null handle, is idempotent while the handle is live.

### Examples

Each row describes a fresh operation with valid defaults and available
capacity unless stated otherwise. Outcomes are synchronous statuses except
for the explicitly terminal cases. These illustrate the proposed contract,
not executed runtime behavior. All successful starts need eventual release.

| Case | Outcome | Retained memory after call |
| --- | --- | --- |
| Start succeeds with options and a Batch path | `ok` | SDK copies required inputs; caller keeps callback context alive |
| Live submission with a valid frame | `ok` | SDK owns its copy; caller may reuse or free the original |
| Finish empty Live input, then wait | `ok` | Handle remains owned until release; no frame storage retained |
| Optional empty view with null pointer and zero length | `ok` | No payload retained or dereferenced |
| Start missing a required callback | `invalid_argument` | No handle, callbacks or partial SDK resources retained |
| Live submission with null pointer and positive length | `invalid_argument` | No SDK copy retained; caller storage and ordering unchanged |
| Live submission with an empty required frame | `invalid_argument` | No SDK copy retained; caller storage and ordering unchanged |
| Live submission whose size calculation overflows | `invalid_argument` | No SDK copy retained; caller storage and ordering unchanged |
| Live submission at the published maximum size | `ok` | SDK owns its copy; caller retains the original |
| Live submission above the published maximum size | `resource_limit` | No SDK copy retained; caller storage and ordering unchanged |
| Live submission to a full queue | `would_block` | Existing queued copies retained; rejected frame stays with caller |
| Live submission after finish | `closed` | No additional SDK copy retained; caller retains the original |
| Allocation fails during Live copy | `resource_limit` | Partial copy freed; caller storage and ordering unchanged |
| Allocation fails during start | `resource_limit` | No handle, callbacks or partial SDK resources retained |
| Batch terminal input file failure | `io_error` | SDK-opened resources closed during cleanup; handle retained until release |
| Batch terminal decode failure | `decode_error` | Pending frames freed when unused; handle retained until release |
| Recognition terminal allocation failure | `resource_limit` | Pending frames freed when unused; handle retained until release |
| Cancellation wins before first frame, then wait | `cancelled` | No frames retained; handle retained until release |

After a callback returns, discard every borrowed view even if the operation
is still live. A deep copy made during it remains valid until the caller
disposes that copy. After release returns, dispose callback context and clear
the handle; another close on that empty wrapper does nothing.

## Evidence

Run `python tests/check_structure.py` and
`python -B -m unittest discover -s tests` from the repository root. They
validate ADR sections, ownership topics, local links and example status
consistency with ADR 002, including malformed-document regression cases.
They do not execute memory management. Native lifetime, allocation failure,
callback retention, cancellation races and leak checks remain unverified
until runtime APIs exist. Future contract tests must exercise these cases
through C++, C and bindings on [both release targets](../PLATFORMS.md),
including failed start, empty input, partial initialization and repeated close.

## Consequences

Copying costs memory bandwidth; slow callbacks hold operation resources and
apply backpressure. Scoped ownership and matching release functions avoid
cross-runtime deallocation. [ADR 005](005-versioning.md) treats published
ownership, callback lifetimes and release semantics as compatibility
contracts; this proposal changes no existing symbol or ABI layout.

Live and Batch share offline recognition and preserve raw observations and
explicit unknowns. Applications keep capture ownership. Live remains usable
without FFmpeg. Normal extraction requires no network, accounts or keys and
never automatically uploads media, text or player data.

## Licensing

No dependencies or assets are introduced. Future decoder, engine or allocator
choices require feasibility and [license review](../LICENSE-REVIEW.md).

## Reversibility

Revise this proposal before publishing interfaces if supported-platform
measurements expose unacceptable copy costs or lifetime constraints. After
publication, preserve old ownership and release paths while introducing
versioned alternatives under ADR 005. Verify old and migrated consumers
against the same lifetime and cleanup cases before removing an old path.
