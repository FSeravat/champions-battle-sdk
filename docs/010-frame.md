# ADR 010 - Borrowed frame descriptors

## Approval status

Proposed for FCT-34. Owner review is pending.

## Context

Live and Batch need to pass image metadata to vision through the same
[core module](architecture.md). Before validation, a producer may have
missing timestamps, padded rows, subsampled planes or inconsistent lengths.
The descriptor must preserve this information without reading pixels.

## Options

Owning pixels would force a copy or an allocator contract at this boundary.
Borrowing an external list of planes adds a second lifetime to manage.
Storing four plane descriptors inline covers up to four separate components
with a fixed copy cost. Only the pixel storage needs an external owner.

## Decision

Use [champions::core::Frame](../modules/champions-core/include/champions/core/frame.hpp)
as an internal C++20 value. A default frame has zero dimensions, zero
planes, no timestamp and unknown orientation. Each unused plane starts
with a null pointer and zero sizes and strides.

- Width and height describe stored pixels before rotation. Orientation
  gives the clockwise turn to upright in quarter turns. Unknown is distinct
  from upright. Mirroring is outside this contract.
- `timestamp_ms` holds signed 64-bit elapsed media milliseconds as in
  [ADR 002](002-public-api.md). Zero means media start. Absence and
  negative inputs remain distinguishable. No clock is consulted.
- Plane order follows the producer. Each plane starts at its first sample.
  Its byte extent counts accessible bytes from that pointer. Width and
  height count samples in that plane. Row and pixel strides measure bytes
  between adjacent row starts and adjacent sample starts within a row.
  No final row padding is assumed. Strides are unsigned.
- `plane(i)` returns a pointer into the descriptor for an active zero-based
  index. It returns null for an inactive index or any count above four.
  Keep the original count when reporting excess planes. Never write past
  the array or treat a truncated list as complete.

For example, two rows of four one-byte samples with two padding bytes
between rows occupy ten bytes. The view borrows the array.

```cpp
#include <champions/core/frame.hpp>

using namespace champions::core;
std::array<std::byte, 10> storage{};
Frame frame{.width_pixels = 4, .height_pixels = 2, .timestamp_ms = 0,
            .orientation = Orientation::upright, .plane_count = 1};
frame.planes[0] = {storage.data(), storage.size(), 4, 2, 6, 1};
```

Construction and lookup allocate nothing and perform no pixel access or
size arithmetic. A returned descriptor can still contain null data with
positive length, a short extent or an overflowing layout. Never dereference
data until validated. Format and color metadata (M02-002), timeline handling
(M02-003) and frame validation (M02-007) are separate work. Empty or malformed
inputs will require rejection before admission under
[ADR 006](006-native-memory.md). This type performs no admission.

## Evidence

The [native tests](../tests/frame.cpp) exercise synthetic padded and
subsampled planes, shallow pixel copies, empty and malformed metadata,
maximum values and lookup failures. Run the [Windows smoke checks](../README.md#native-smoke-tests)
with both Batch settings. Android presets compile the core type and
its static assertions. They do not run device tests.

## Consequences

Keep storage valid and unchanged for the entire borrow. Copying a frame
copies metadata only. Destroying it never releases pixels. Live must copy
validated pixels before successful submission returns. Batch must retain
decoder storage through use or copy it before reuse. These obligations
also apply when processing fails or is cancelled.

No installed header, C ABI, worker or callback changes. Both paths stay
offline, with capture in the application and no FFmpeg requirement for Live.

## Licensing

Only C++20 standard library types and synthetic test data are used.
No new dependency or asset requires redistribution.

## Reversibility

If future formats need more planes or signed strides, update the internal
descriptor, rebuild dependent modules and rerun the boundary tests before
exposing any layout through the SDK facade.
