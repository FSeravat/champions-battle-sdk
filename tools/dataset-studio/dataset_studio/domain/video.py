"""Private video metadata. Header support never implies frame decoding."""

MATRIX = {
    "mp4": ("h264", "hevc"),
    "mov": ("h264", "rgb24"),
    "mkv": ("h264", "hevc", "vp9"),
    "avi": ("mjpeg",),
}


class VideoError(Exception):
    """A public diagnostic code, without file names or decoder output."""
