"""Bounded, seek-only container inspection. No codec invocation or reference resolution."""

from dataclasses import dataclass
from fractions import Fraction
import math
import struct
from typing import BinaryIO

from dataset_studio.domain.video import MATRIX, VideoError


def check(condition, code="corrupt"):
    if not condition:
        raise VideoError(code)


@dataclass
class Reader:
    stream: BinaryIO
    remaining: int = 128 * 1024


@dataclass
class Region:
    reader: Reader
    start: int
    size: int

    def sub(self, offset, size=None):
        if size is None:
            size = self.size - offset
        check(0 <= offset <= self.size and 0 <= size <= self.size - offset)
        return Region(self.reader, self.start + offset, size)

    def read(self, offset, size):
        part = self.sub(offset, size)
        check(size <= self.reader.remaining, "limit")
        self.reader.remaining -= size
        stream = self.reader.stream
        stream.seek(part.start)
        data = stream.read(size)
        check(len(data) == size)
        return data

    def number(self, offset, size):
        return int.from_bytes(self.read(offset, size), "big")

    def children(self, header):
        offset = 0
        while offset < self.size:
            name, prefix, length, padding = header(self.sub(offset))
            yield name, self.sub(offset + prefix, length)
            offset += prefix + length + padding
        check(offset == self.size)


def one(children, key):
    matches = [part for name, part in children if name == key]
    check(len(matches) == 1)
    return matches[0]


def metadata(container, codec, stream, width, height, ticks, base):
    check(codec in MATRIX[container], "unsupported")
    check(width and height and ticks > 0 and base > 0)
    check(max(width, height) <= 16384 and width * height <= 67108864, "limit")
    duration = round(ticks * base * 1000)
    check(0 < duration < 2**63)
    return dict(container=container, codec=codec, stream=stream, width=width, height=height,
                duration_ms=duration, time_base=[base.numerator, base.denominator],
                decoder="metadata_only")


def box(part):
    size, name = struct.unpack(">I4s", part.read(0, 8))
    if size == 1:
        return name, 16, part.number(8, 8) - 16, 0
    return name, 8, (size or part.size) - 8, 0


def rows(table, layout, check_cancel, version=0):
    """Read sample tables in fixed batches, independently of the header budget."""
    row = struct.Struct(layout)
    count = table.number(4, 4)
    check(table.number(0, 4) == (version << 24) and count and table.size == 8 + count * row.size)
    stream = table.reader.stream
    for start in range(0, count, 4096):
        check_cancel()
        size = min(4096, count - start) * row.size
        stream.seek(table.start + 8 + start * row.size)
        data = stream.read(size)
        check(len(data) == size)
        yield from row.iter_unpack(data)


def iso_track(file, container):
    top = list(file.children(box))
    brand = one(top, b"ftyp").read(0, 4)
    if container == "mov":
        check(brand == b"qt  ", "unsupported")
    else:
        check(brand in (b"isom", b"iso2", b"mp41", b"mp42", b"avc1"), "unsupported")
    check(any(key == b"mdat" and part.size for key, part in top))
    movie = list(one(top, b"moov").children(box))
    check(all(key != b"moof" for key, _ in top) and
          all(key != b"mvex" for key, _ in movie), "unsupported")
    tracks = [part for key, part in movie if key == b"trak"]
    for stream, track in enumerate(tracks):
        parts = list(track.children(box))
        media = list(one(parts, b"mdia").children(box))
        if one(media, b"hdlr").read(8, 4) != b"vide":
            continue
        # Edit-list timing was inconclusive in the feasibility trial.
        check(all(key != b"edts" for key, _ in parts), "unsupported")
        header = one(media, b"mdhd")
        version = header.number(0, 1)
        check(version in (0, 1), "unsupported")
        offset = 12 if version == 0 else 20
        scale = header.number(offset, 4)
        length = 4 if version == 0 else 8
        ticks = header.number(offset + 4, length)
        check(scale and ticks != (1 << (length * 8)) - 1)
        info = list(one(media, b"minf").children(box))
        refs = one(one(info, b"dinf").children(box), b"dref")
        check(refs.number(4, 4) == 1 and
              one(refs.sub(8).children(box), b"url ").read(0, 4) == b"\0\0\0\1", "unsupported")
        table = one(info, b"stbl")
        descriptions = one(table.children(box), b"stsd")
        check(descriptions.number(4, 4) == 1, "unsupported")
        entries = list(descriptions.sub(8).children(box))
        check(len(entries) == 1)
        tag, entry = entries[0]
        check(entry.number(6, 2) == 1, "unsupported")
        return stream, tag, entry, ticks, scale, table, top
    raise VideoError("unsupported")


def iso(file, container):
    stream, tag, entry, ticks, scale, _, _ = iso_track(file, container)
    codec = {b"avc1": "h264", b"hvc1": "hevc", b"hev1": "hevc"}.get(tag)
    return metadata(container, codec, stream, entry.number(24, 2), entry.number(26, 2),
                    ticks, Fraction(1, scale))


def chunk(part):
    name, size = struct.unpack("<4sI", part.read(0, 8))
    if name == b"LIST":
        return part.read(8, 4), 12, size - 4, size % 2
    return name, 8, size, size % 2


def avi(file):
    top = list(file.children(chunk))
    check(len(top) == 1, "unsupported")
    riff = one(top, b"RIFF")
    check(riff.read(0, 4) == b"AVI ", "unsupported")
    parts = list(riff.sub(4).children(chunk))
    check(one(parts, b"movi").size)
    header = one(parts, b"hdrl")
    streams = [part for name, part in header.children(chunk) if name == b"strl"]
    for stream, track in enumerate(streams):
        parts = list(track.children(chunk))
        info = one(parts, b"strh")
        if info.read(0, 4) != b"vids":
            continue
        fmt = one(parts, b"strf")
        check(fmt.read(16, 4) == b"MJPG", "unsupported")
        width, height = struct.unpack("<II", fmt.read(4, 8))
        scale, rate, _, ticks = struct.unpack("<IIII", info.read(20, 16))
        check(rate)
        return metadata("avi", "mjpeg", stream, width, height, ticks, Fraction(scale, rate))
    raise VideoError("unsupported")


def element(part):
    # EBML IDs keep the marker bit. Sizes drop it and reserve all ones for unknown.
    id_size = 9 - part.number(0, 1).bit_length()
    check(id_size <= 4)
    key = part.number(0, id_size)
    length = 9 - part.number(id_size, 1).bit_length()
    check(length <= 8)
    mask = (1 << (7 * length)) - 1
    size = part.number(id_size, length) & mask
    check(size != mask, "unsupported")
    return key, id_size + length, size, 0


def unsigned(part):
    check(1 <= part.size <= 8)
    return part.number(0, part.size)


def matroska(file):
    top = list(file.children(element))
    doc = one(one(top, 0x1A45DFA3).children(element), 0x4282)
    check(doc.size == 8 and doc.read(0, 8) == b"matroska", "unsupported")
    segment = one(top, 0x18538067)
    # Stop at the first Cluster. A long recording may have millions of clusters.
    parts = []
    for key, part in segment.children(element):
        if key == 0x1F43B675:
            check(part.size)
            break
        parts.append((key, part))
    else:
        raise VideoError("corrupt")
    info = list(one(parts, 0x1549A966).children(element))
    scale = 1000000
    if any(key == 0x2AD7B1 for key, _ in info):
        scale = unsigned(one(info, 0x2AD7B1))
    duration = one(info, 0x4489)
    check(duration.size in (4, 8))
    ticks, = struct.unpack(">f" if duration.size == 4 else ">d", duration.read(0, duration.size))
    check(math.isfinite(ticks))
    tracks = one(parts, 0x1654AE6B)
    entries = [part for key, part in tracks.children(element) if key == 0xAE]
    for stream, track in enumerate(entries):
        fields = list(track.children(element))
        if unsigned(one(fields, 0x83)) != 1:
            continue
        name = one(fields, 0x86)
        check(name.size <= 64, "unsupported")
        codec = {b"V_MPEG4/ISO/AVC": "h264", b"V_MPEGH/ISO/HEVC": "hevc",
                 b"V_VP9": "vp9"}.get(name.read(0, name.size))
        video = list(one(fields, 0xE0).children(element))
        return metadata("mkv", codec, stream, unsigned(one(video, 0xB0)),
                        unsigned(one(video, 0xBA)), Fraction(ticks), Fraction(scale, 10**9))
    raise VideoError("unsupported")


class HeaderProbe:
    def probe(self, stream, container):
        check(container in MATRIX, "unsupported")
        file = Region(Reader(stream), 0, stream.seek(0, 2))
        if container == "mkv":
            return matroska(file)
        if container == "avi":
            return avi(file)
        return iso(file, container)
