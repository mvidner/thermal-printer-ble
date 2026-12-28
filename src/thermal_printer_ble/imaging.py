"""Converting ordinary images to bitmaps. Needs Pillow, an optional dependency."""

import enum
from typing import IO

from PIL import Image, ImageOps

from .bitmap import INVERT, Bitmap
from .protocol import PRINT_WIDTH

TEXT_THRESHOLD = 128


class Dither(enum.Enum):
    PHOTO = "photo"  # Floyd-Steinberg error diffusion
    TEXT = "text"  # plain threshold, for sharp edges


def to_bitmap(
    image: Image.Image, dither: Dither = Dither.PHOTO, width: int = PRINT_WIDTH
) -> Bitmap:
    """Scale an image to `width` (up or down), then reduce it to black and white."""
    gray = _flatten(ImageOps.exif_transpose(image))
    if gray.width != width:
        height = max(1, round(gray.height * width / gray.width))
        gray = gray.resize((width, height), Image.Resampling.LANCZOS)
    if dither is Dither.PHOTO:
        mono = gray.convert("1", dither=Image.Dither.FLOYDSTEINBERG)
    else:
        mono = gray.point(lambda v: 255 if v >= TEXT_THRESHOLD else 0).convert(
            "1", dither=Image.Dither.NONE
        )
    return Bitmap.from_pil(mono)


def load(file: str | IO[bytes], dither: Dither = Dither.PHOTO, width: int = PRINT_WIDTH) -> Bitmap:
    """Read any image format Pillow knows. Animated images give their first frame."""
    with Image.open(file) as image:
        return to_bitmap(image, dither, width)


def to_pil(bitmap: Bitmap) -> Image.Image:
    return Image.frombytes("1", (bitmap.width, bitmap.height), bitmap.data.translate(INVERT))


def _flatten(image: Image.Image) -> Image.Image:
    """Grayscale, with any transparency put on white paper."""
    if image.mode.startswith("I"):
        # 16-bit gray. Pillow's convert("L") would clip the values, not scale them
        image = image.convert("I").point(lambda v: v / 257).convert("L")
        if "transparency" in image.info:
            image.info["transparency"] //= 257
    if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
        rgba = image.convert("RGBA")
        image = Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba)
    return image.convert("L")
