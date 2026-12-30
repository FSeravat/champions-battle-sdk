"""Bounded presentation timeline for the self-contained MP4 import subset."""

import heapq

from dataset_studio.adapters.headers import HeaderProbe, Reader, Region, box, check, iso_track, one, rows
from dataset_studio.domain.extraction import Picture


def composition_offsets(table, check_cancel):
    version = table.number(0, 1)
    check(version in (0, 1), "unsupported")
    for count, offset in rows(table, ">Ii" if version else ">II", check_cancel, version):
        check(count > 0)
        for _ in range(count):
            yield offset


class Mp4Timeline:
    def __init__(self, stream, video):
        check(video["container"] == "mp4" and video["codec"] in ("h264", "hevc"), "unsupported")
        check(HeaderProbe().probe(stream, "mp4") == video, "changed")
        file = Region(Reader(stream), 0, stream.seek(0, 2))
        _, _, _, self.duration, self.scale, table, _ = iso_track(file, "mp4")
        tables = list(table.children(box))
        self.timing = one(tables, b"stts")
        self.composition = (one(tables, b"ctts") if any(k == b"ctts" for k, _ in tables)
                            else None)
        sizes = one(tables, b"stsz")
        self.count = sizes.number(8, 4)
        check(self.count and sizes.size == 12 + (0 if sizes.number(4, 4) else 4 * self.count))

    def _timestamps(self, check_cancel):
        offsets = (composition_offsets(self.composition, check_cancel)
                   if self.composition is not None else None)
        index = dts = 0
        pending = []
        for count, delta in rows(self.timing, ">II", check_cancel):
            check(count and index + count <= self.count)
            check(delta or (count == 1 and index + 1 == self.count))
            for _ in range(count):
                if index % 1024 == 0:
                    check_cancel()
                offset = next(offsets, None) if offsets is not None else 0
                check(offset is not None)
                # B pictures can precede a reference picture in presentation order.
                # Reject deeper reordering in _pictures instead of growing this heap.
                heapq.heappush(pending, dts + offset)
                if len(pending) > 32:
                    yield heapq.heappop(pending)
                index += 1
                dts += delta
        check(index == self.count and dts == self.duration)
        check(offsets is None or next(offsets, None) is None)
        while pending:
            yield heapq.heappop(pending)

    def _pictures(self, check_cancel):
        previous = None
        for index, pts in enumerate(self._timestamps(check_cancel)):
            if index == 0:
                self.origin = pts
            check(previous is None or previous < pts, "unsupported")
            check(abs(pts) < 2**53 and pts - self.origin <= self.duration, "unsupported")
            yield Picture(index, pts - self.origin)
            previous = pts

    def pictures(self, check_cancel):
        # Confirm timing before publishing any frames, without retaining an index.
        for _ in self._pictures(check_cancel):
            pass
        yield from self._pictures(check_cancel)
