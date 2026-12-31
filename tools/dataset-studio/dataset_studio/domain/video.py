"""Private video metadata. Header support never implies frame decoding."""

MATRIX = {
    "mp4": ("h264", "hevc"),
    "mov": ("h264", "rgb24"),
    "mkv": ("h264", "hevc", "vp9"),
    "avi": ("mjpeg",),
}


def supported_size(width, height):
    return 0 < width <= 16384 and 0 < height <= 16384 and width * height <= 67108864


class VideoError(Exception):
    """A public diagnostic code, without file names or decoder output."""
