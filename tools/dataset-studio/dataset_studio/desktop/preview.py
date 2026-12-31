"""Top-down Windows DIB pixels and a non-destructive decoded-pixel viewport."""

from dataclasses import dataclass
import struct

from dataset_studio.domain.project import validate_box


@dataclass
class Bitmap:
    width: int
    height: int
    header: bytes
    pixels: bytearray

    @classmethod
    def empty(cls, width, height):
        stride = (width * 3 + 3) & ~3
        pixels = bytearray(stride * height)
        # BI_RGB uses BGR triples, DWORD aligned. Negative height keeps row zero on top.
        header = struct.pack("<IiiHHIIiiII", 40, width, -height, 1, 24, 0, len(pixels), 0, 0, 0, 0)
        return cls(width, height, header, pixels)

    @property
    def stride(self):
        return (self.width * 3 + 3) & ~3

    @classmethod
    def from_rgb(cls, width, height, rgb):
        bitmap = cls.empty(width, height)
        view = memoryview(rgb)
        for y in range(height):
            start = y * width * 3
            row = view[start:start + width * 3]
            dest = y * bitmap.stride
            for channel in range(3):
                bitmap.pixels[dest + channel:dest + width * 3:3] = row[2 - channel::3]
        return bitmap

    def crop(self, box):
        """Copy the original BGR triples. Never include source padding or overlays."""
        validate_box(box, self.width, self.height)
        left, top, right, bottom = box
        result = Bitmap.empty(right - left, bottom - top)
        size = result.width * 3
        for row in range(result.height):
            src = (row + top) * self.stride + left * 3
            dst = row * result.stride
            result.pixels[dst:dst + size] = self.pixels[src:src + size]
        return result


class Viewport:
    def __init__(self, width, height, client_width, client_height):
        self.width, self.height = width, height
        self.client_width, self.client_height = client_width, client_height
        self.fit = min(client_width / width, client_height / height)
        self.scale = self.fit
        self.x = self.y = 0
        self.pan(0, 0)

    @property
    def size(self):
        return max(1, round(self.width * self.scale)), max(1, round(self.height * self.scale))

    def original(self, x, y):
        """Map client coordinates back to decoded pixel boundaries, including letterboxing."""
        w, h = self.size
        return (x - self.x) * self.width / w, (y - self.y) * self.height / h

    def display(self, x, y):
        w, h = self.size
        return self.x + round(x * w / self.width), self.y + round(y * h / self.height)

    def boundary(self, x, y):
        px, py = self.original(x, y)
        return max(0, min(self.width, round(px))), max(0, min(self.height, round(py)))

    def zoom(self, scale):
        cx, cy = self.client_width / 2, self.client_height / 2
        x, y = self.original(cx, cy)
        self.scale = max(min(1, self.fit), min(scale, max(16, self.fit * 4)))
        w, h = self.size
        self.x, self.y = round(cx - x * w / self.width), round(cy - y * h / self.height)
        self.pan(0, 0)

    def pan(self, dx, dy):
        def clamp(position, client, image):
            return (client - image) // 2 if client >= image else max(client - image, min(0, position))

        w, h = self.size
        self.x = clamp(self.x - dx, self.client_width, w)
        self.y = clamp(self.y - dy, self.client_height, h)
