"""Black-and-white bitmaps, the only image type the printer understands."""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Self

_WHITESPACE = b" \t\n\v\f\r"
# Pillow's mode "1" uses 1 = white; we use 1 = black.
INVERT = bytes(255 - i for i in range(256))


@dataclass(frozen=True)
class Bitmap:
    """A 1-bit image.

    `data` holds the rows from top to bottom. Each row is padded to whole
    bytes; the most significant bit is the leftmost pixel; 1 is black.
    This is the raster layout of PBM P4 and of the printer's data packets.
    """

    width: int
    height: int
    data: bytes

    def __post_init__(self) -> None:
        if self.width < 1 or self.height < 1:
            raise ValueError(f"invalid bitmap size {self.width}x{self.height}")
        expected = self.row_bytes * self.height
        if len(self.data) != expected:
            raise ValueError(
                f"a {self.width}x{self.height} bitmap needs {expected} bytes, got {len(self.data)}"
            )
        # Normalize the padding bits so that equal images compare equal
        object.__setattr__(self, "data", _clear_padding(bytes(self.data), self.width))

    @property
    def row_bytes(self) -> int:
        return (self.width + 7) // 8

    def rows(self) -> Iterator[bytes]:
        n = self.row_bytes
        for y in range(self.height):
            yield self.data[y * n : (y + 1) * n]

    def pixel(self, x: int, y: int) -> bool:
        """True if the pixel is black."""
        if not (0 <= x < self.width and 0 <= y < self.height):
            raise IndexError(f"pixel ({x}, {y}) outside {self.width}x{self.height}")
        byte = self.data[y * self.row_bytes + x // 8]
        return bool(byte & (0x80 >> (x % 8)))

    def padded(self, width: int) -> Self:
        """Widen to `width` by adding white columns on the right."""
        if width < self.width:
            raise ValueError(f"cannot pad a {self.width} wide bitmap to {width}")
        if width == self.width:
            return self
        extra = bytes((width + 7) // 8 - self.row_bytes)
        return type(self)(width, self.height, b"".join(row + extra for row in self.rows()))

    @classmethod
    def from_pbm(cls, data: bytes) -> Self:
        """Parse a PBM image, plain (P1) or raw (P4).

        Only the first image of a multi-image file is read.
        """
        magic = data[:2]
        if magic not in (b"P1", b"P4"):
            raise ValueError("not a PBM image (P1 or P4)")
        (width_token, height_token), pos = _header_tokens(data, 2, 2)
        width, height = int(width_token), int(height_token)
        row_bytes = (width + 7) // 8

        if magic == b"P4":
            pos += 1  # exactly one whitespace byte separates header and raster
            raster = data[pos : pos + row_bytes * height]
            if len(raster) < row_bytes * height:
                raise ValueError("truncated PBM raster")
            return cls(width, height, raster)

        digits = re.sub(rb"#[^\n]*|\s+", b"", data[pos:])[: width * height]
        if len(digits) < width * height:
            raise ValueError("truncated PBM raster")
        if digits.translate(None, b"01"):
            raise ValueError("plain PBM raster may only contain 0 and 1")
        shift = row_bytes * 8 - width
        raster = b"".join(
            (int(digits[y * width : (y + 1) * width], 2) << shift).to_bytes(row_bytes, "big")
            for y in range(height)
        )
        return cls(width, height, raster)

    def to_pbm(self) -> bytes:
        """Encode as raw PBM (P4)."""
        return b"P4\n%d %d\n" % (self.width, self.height) + self.data

    @classmethod
    def from_pil(cls, image: Any) -> Self:
        """Convert a Pillow image (without importing Pillow here).

        Images not in mode "1" are converted by Pillow, which dithers
        with Floyd-Steinberg. Use `thermal_printer_ble.imaging` for more control.
        """
        if image.mode != "1":
            image = image.convert("1")
        width, height = image.size
        return cls(width, height, image.tobytes().translate(INVERT))


def _header_tokens(data: bytes, pos: int, count: int) -> tuple[list[bytes], int]:
    """Read `count` PBM header tokens from `pos`, skipping whitespace and comments.

    Return the tokens and the position just after the last one.
    """
    tokens: list[bytes] = []
    while len(tokens) < count:
        while pos < len(data):
            if data[pos] in _WHITESPACE:
                pos += 1
            elif data[pos] == ord("#"):
                end = data.find(b"\n", pos)
                pos = len(data) if end < 0 else end + 1
            else:
                break
        start = pos
        while pos < len(data) and data[pos] not in _WHITESPACE and data[pos] != ord("#"):
            pos += 1
        token = data[start:pos]
        if not token.isdigit():
            raise ValueError(f"bad PBM header field {token!r}")
        tokens.append(token)
    return tokens, pos


def _clear_padding(data: bytes, width: int) -> bytes:
    if width % 8 == 0:
        return data
    mask = (0xFF << (8 - width % 8)) & 0xFF
    row_bytes = (width + 7) // 8
    buf = bytearray(data)
    for last in range(row_bytes - 1, len(buf), row_bytes):
        buf[last] &= mask
    return bytes(buf)
