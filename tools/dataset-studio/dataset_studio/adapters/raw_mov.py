"""Restricted QuickTime raw RGB reader. Only seeks within the supplied handle."""

from fractions import Fraction
import struct

from dataset_studio.adapters.headers import Reader, Region, box, check, iso_track, metadata, one
from dataset_studio.domain.extraction import Picture


def track(stream):
    file = Region(Reader(stream), 0, stream.seek(0, 2))
    index, tag, entry, duration, scale, table, top = iso_track(file, "mov")
    check(tag == b"raw " and entry.number(74, 2) == 24 and entry.number(40, 2) == 1,
          "unsupported")
    video = metadata("mov", "rgb24", index, entry.number(24, 2), entry.number(26, 2),
                     duration, Fraction(1, scale))
    check(video["width"] % 4 == 0, "unsupported")
    video["decoder"] = RawMov.identity
    return video, duration, scale, list(table.children(box)), one(top, b"mdat")


def rows(table, layout, check_cancel):
    """Read sample tables in fixed batches, independently of the header budget."""
    row = struct.Struct(layout)
    count = table.number(4, 4)
    check(table.number(0, 4) == 0 and count and table.size == 8 + count * row.size)
    stream = table.reader.stream
    for start in range(0, count, 4096):
        check_cancel()
        size = min(4096, count - start) * row.size
        stream.seek(table.start + 8 + start * row.size)
        data = stream.read(size)
        check(len(data) == size)
        yield from row.iter_unpack(data)


class RawMov:
    identity = "mov-rgb24-v1"

    def probe(self, stream, container):
        check(container == "mov", "unsupported")
        return track(stream)[0]

    def prepare(self, stream, video):
        check(video["decoder"] == self.identity, "unsupported")
        actual, self.duration, self.scale, tables, self.media = track(stream)
        check(actual == video, "changed")
        check(all(name not in (b"ctts", b"cslg", b"stz2") for name, _ in tables),
              "unsupported")
        self.stride = video["width"] * video["height"] * 3
        sizes = one(tables, b"stsz")
        check(sizes.size == 12 and sizes.number(0, 4) == 0 and
              sizes.number(4, 4) == self.stride, "unsupported")
        self.count = sizes.number(8, 4)
        check(0 < self.count <= self.media.size // self.stride)
        chunks = one(tables, b"stsc")
        # Constant samples per chunk, one sample description, no partial final chunk.
        check(chunks.size == 20 and chunks.number(0, 8) == 1 and
              chunks.number(8, 4) == 1 and chunks.number(16, 4) == 1, "unsupported")
        self.per_chunk = chunks.number(12, 4)
        offsets = [(name, part) for name, part in tables if name in (b"stco", b"co64")]
        check(len(offsets) == 1)
        name, self.offsets = offsets[0]
        self.layout = ">I" if name == b"stco" else ">Q"
        check(self.offsets.number(4, 4) * self.per_chunk == self.count)
        self.timing = one(tables, b"stts")
        self.stream = stream

    def _times(self, check_cancel):
        index = ticks = 0
        for count, delta in rows(self.timing, ">II", check_cancel):
            check(delta or (index == self.count - 1 and count == 1))
            check(count and index + count <= self.count and
                  ticks + count * delta <= self.duration)
            for _ in range(count):
                yield ticks
                ticks += delta
            index += count
        check(index == self.count and ticks == self.duration)

    def pictures(self, check_cancel):
        # Validate the complete timeline and byte ranges before publishing a prefix.
        for _ in self._positions(check_cancel):
            pass
        yield from self._positions(check_cancel)

    def _positions(self, check_cancel):
        times = self._times(check_cancel)
        end = self.media.start
        index = 0
        for offset, in rows(self.offsets, self.layout, check_cancel):
            check(offset >= end)
            end = offset + self.per_chunk * self.stride
            check(end <= self.media.start + self.media.size)
            for sample in range(self.per_chunk):
                if index % 1024 == 0:
                    check_cancel()
                ticks = next(times, None)
                check(ticks is not None)
                yield Picture(index, ticks, offset + sample * self.stride)
                index += 1
        check(next(times, None) is None)

    def rgb(self, picture):
        self.stream.seek(picture.offset)
        remaining = self.stride
        while remaining:
            data = self.stream.read(min(remaining, 1024 * 1024))
            check(data)
            yield data
            remaining -= len(data)
