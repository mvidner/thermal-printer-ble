"""Check the protocol against a capture of the official app printing protocol/font_samples.png."""

from pathlib import Path

import pytest

from thermal_printer_ble import Bitmap, protocol

from .btsnoop import NOTIFICATION, WRITE_COMMAND, att_pdus

PROTOCOL_DIR = Path(__file__).parent.parent / "protocol"
CAPTURE = PROTOCOL_DIR / "thermo-printer.btsnoop.log"

# From the capture
MAC = bytes.fromhex("260813008cb3")
NONCE = bytes.fromhex("1fab781525fba7222070")


@pytest.fixture(scope="module")
def capture():
    pdus = att_pdus(CAPTURE)
    writes = [p.value for p in pdus if not p.received and p.opcode == WRITE_COMMAND]
    notifications = [p.value for p in pdus if p.received and p.opcode == NOTIFICATION]
    return writes, notifications


def test_handshake(capture):
    writes, notifications = capture
    assert protocol.info_request() in writes
    assert protocol.auth_challenge(NONCE) in writes
    assert protocol.auth_answer(NONCE, MAC) in writes
    assert protocol.AuthReply(protocol.expected_auth_reply(NONCE, MAC)) in map(
        protocol.parse_notification, notifications
    )


def test_notifications(capture):
    _, notifications = capture
    parsed = [protocol.parse_notification(n) for n in notifications]
    assert protocol.DeviceInfo(MAC, payload_size=96) in parsed
    assert protocol.AuthResult(accepted=True) in parsed
    assert protocol.Pause() in parsed
    assert protocol.Resume(0x5F) in parsed
    assert protocol.JobComplete(296) in parsed
    statuses = [n for n in parsed if isinstance(n, protocol.Status)]
    assert statuses[0].battery_percent == 94
    assert not any(s.out_of_paper or s.overheated for s in statuses)


def test_density(capture):
    writes, _ = capture
    assert protocol.set_density(6) in writes


def test_print_job_matches_official_app(capture):
    imaging = pytest.importorskip("thermal_printer_ble.imaging")
    writes, _ = capture
    image = imaging.load(PROTOCOL_DIR / "font_samples.png", imaging.Dither.TEXT)
    assert (image.width, image.height) == (384, 546)

    # The app adds 16 blank rows on top and some at the bottom
    row = image.row_bytes
    top, total_rows = 16, 592
    sent = Bitmap(
        384,
        total_rows,
        bytes(top * row) + image.data + bytes((total_rows - top - image.height) * row),
    )

    packets = protocol.data_packets(sent)
    captured = {(w[1] << 8) | w[2]: w for w in writes if w[0] == 0x55}
    assert packets == [captured[i] for i in range(len(captured))]
    assert protocol.start_job(len(packets), protocol.max_dots_per_row(sent)) in writes
    assert protocol.end_job(len(packets)) in writes


def test_data_packets_pad_to_even_count():
    bitmap = Bitmap(384, 3, bytes(3 * 48))  # 144 bytes: 2 packets of 96
    assert len(protocol.data_packets(bitmap)) == 2
    bitmap = Bitmap(384, 1, b"\xff" * 48)  # 48 bytes: 1 packet, padded to 2
    packets = protocol.data_packets(bitmap)
    assert [p[:3] for p in packets] == [b"\x55\x00\x00", b"\x55\x00\x01"]
    assert all(len(p) == 100 and p[-1] == 0 for p in packets)


def test_data_packets_need_full_width():
    with pytest.raises(ValueError, match="must be 384 dots wide"):
        protocol.data_packets(Bitmap(8, 1, b"\x00"))


def test_density_range():
    with pytest.raises(ValueError, match="density must be"):
        protocol.set_density(7)
