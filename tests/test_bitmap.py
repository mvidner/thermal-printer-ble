import pytest

from thermal_printer_ble import Bitmap

# An 10x3 "L" shape: the left column and the bottom row are black
L_SHAPE_ROWS = ["1000000000", "1000000000", "1111111111"]
L_SHAPE_DATA = bytes([0x80, 0x00, 0x80, 0x00, 0xFF, 0xC0])


def test_plain_pbm():
    pbm = b"P1\n# a comment\n10 3\n" + "\n".join(" ".join(r) for r in L_SHAPE_ROWS).encode()
    assert Bitmap.from_pbm(pbm) == Bitmap(10, 3, L_SHAPE_DATA)


def test_plain_pbm_digits_need_no_spaces():
    pbm = b"P1 10 3 " + "".join(L_SHAPE_ROWS).encode()
    assert Bitmap.from_pbm(pbm) == Bitmap(10, 3, L_SHAPE_DATA)


@pytest.mark.parametrize(
    "pbm",
    [
        b"P1\n8 1 # comment\n10000000\n",  # after the header
        b"P1\n8 1\n1000 # comment 1\n0000\n",  # within the raster
        b"P1\n8 1\n10000000 # no newline",
    ],
)
def test_plain_pbm_comments_in_raster(pbm):
    assert Bitmap.from_pbm(pbm) == Bitmap(8, 1, b"\x80")


def test_raw_pbm():
    assert Bitmap.from_pbm(b"P4\n#c\n10 3\n" + L_SHAPE_DATA) == Bitmap(10, 3, L_SHAPE_DATA)


def test_raw_pbm_raster_may_start_with_whitespace_byte():
    data = bytes([0x20, 0x0A])  # 8x2, raster bytes that look like whitespace
    assert Bitmap.from_pbm(b"P4 8 2\n" + data).data == data


def test_pbm_round_trip():
    bitmap = Bitmap(10, 3, L_SHAPE_DATA)
    assert Bitmap.from_pbm(bitmap.to_pbm()) == bitmap


@pytest.mark.parametrize(
    ("pbm", "message"),
    [
        (b"P2\n1 1\n0\n", "not a PBM image"),  # PGM
        (b"P4\n10 3\n\x80", "truncated"),
        (b"P1\n2 1\n1", "truncated"),
        (b"P1\n2 1\n12", "only contain 0 and 1"),
        (b"P1\nx 1\n1", "bad PBM header"),
        (b"P4\n0 1\n", "invalid bitmap size"),
    ],
)
def test_invalid_pbm(pbm, message):
    with pytest.raises(ValueError, match=message):
        Bitmap.from_pbm(pbm)


def test_padding_bits_are_cleared():
    assert Bitmap(10, 1, b"\x00\xff").data == b"\x00\xc0"


def test_wrong_data_length():
    with pytest.raises(ValueError, match="needs 6 bytes, got 1"):
        Bitmap(10, 3, b"\x00")


def test_pixel():
    bitmap = Bitmap(10, 3, L_SHAPE_DATA)
    assert bitmap.pixel(0, 0)
    assert not bitmap.pixel(1, 0)
    assert bitmap.pixel(9, 2)
    with pytest.raises(IndexError):
        bitmap.pixel(10, 0)


def test_padded():
    padded = Bitmap(10, 3, L_SHAPE_DATA).padded(20)
    assert (padded.width, padded.height) == (20, 3)
    assert padded.data == bytes([0x80, 0, 0, 0x80, 0, 0, 0xFF, 0xC0, 0])


def test_from_pil_round_trip():
    imaging = pytest.importorskip("thermal_printer_ble.imaging")
    bitmap = Bitmap(10, 3, L_SHAPE_DATA)
    assert Bitmap.from_pil(imaging.to_pil(bitmap)) == bitmap
