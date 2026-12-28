import io

import pytest

pytest.importorskip("PIL")

from PIL import Image  # noqa: E402

from thermal_printer_ble import Bitmap  # noqa: E402
from thermal_printer_ble.imaging import Dither, load, to_bitmap  # noqa: E402

BLACK, DARK, LIGHT, WHITE = 0, 20000, 45000, 65535


def gray16(*values: int) -> Image.Image:
    """A row of 16-bit gray pixels."""
    image = Image.new("I;16", (len(values), 1))
    for x, value in enumerate(values):
        image.putpixel((x, 0), value)
    return image


def black_pixels(bitmap: Bitmap) -> list[bool]:
    return [bitmap.pixel(x, 0) for x in range(bitmap.width)]


@pytest.mark.parametrize("file_format", ["PNG", "TIFF"])
def test_16_bit_gray(file_format):
    file = io.BytesIO()
    gray16(BLACK, DARK, LIGHT, WHITE).save(file, file_format)
    file.seek(0)
    assert black_pixels(load(file, Dither.TEXT, width=4)) == [True, True, False, False]


@pytest.mark.parametrize("transparent", [BLACK, DARK])
def test_16_bit_gray_transparency_is_white(transparent):
    image = gray16(BLACK, DARK)
    image.info["transparency"] = transparent
    expected = [transparent != BLACK, transparent != DARK]
    assert black_pixels(to_bitmap(image, Dither.TEXT, width=2)) == expected
