"""Presentation-order sampling on the exact source clock."""

from bisect import bisect_right
from dataclasses import dataclass

from dataset_studio.domain.project import require


@dataclass(frozen=True)
class Picture:
    index: int
    ticks: int
    offset: int | None = None


def sampling(interval_ms, timestamps_ms):
    require((interval_ms is None) != (timestamps_ms is None),
            "Choose either an interval or explicit timestamps.")
    if interval_ms is not None:
        require(type(interval_ms) is int and 0 < interval_ms < 2**63,
                "Use a positive interval in milliseconds.")
        return {"interval_ms": interval_ms}
    require(isinstance(timestamps_ms, (list, tuple)) and 0 < len(timestamps_ms) <= 4096 and
            all(type(t) is int and 0 <= t < 2**63 for t in timestamps_ms),
            "Supply 1 to 4096 nonnegative integer timestamps in milliseconds.")
    return {"timestamps_ms": sorted(set(timestamps_ms))}


def select(pictures, scale, duration, *, interval_ms=None, timestamps_ms=None):
    """Assign (previous midpoint, next midpoint] to each presentation index."""
    if timestamps_ms:
        require(timestamps_ms[-1] * scale <= duration * 1000,
                "Choose timestamps within the clip.")
    previous = next(pictures, None)
    require(previous is not None, "No timed pictures. Check the source and decoder.")
    target = 0
    for current in pictures:
        # Compare twice the timestamp in ticks, without rounding either PTS.
        boundary = (previous.ticks + current.ticks) * 1000
        if interval_ms:
            following = boundary // (2 * scale * interval_ms) + 1
        else:
            following = bisect_right(timestamps_ms, boundary // (2 * scale))
        if following > target:
            yield previous
        target = following
        previous = current
    if interval_ms:
        pending = target * interval_ms * scale < duration * 1000
    else:
        require(timestamps_ms[-1] * scale < duration * 1000 or previous.ticks == duration,
                "No frame at clip end. Choose an earlier timestamp.")
        pending = target < len(timestamps_ms)
    if pending:
        yield previous
