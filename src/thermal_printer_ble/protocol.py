"""The printer's Bluetooth LE protocol as bytes in and bytes out.

Nothing here does I/O, so all of it can be tested without a printer.
Sources: a capture of the official app (protocol/thermo-printer.btsnoop.log)
and github.com/pyrkoszzz/tronic-pocket-printer. Fields marked "unverified"
come only from the latter.

Host to printer, on WRITE_UUID (write without response):
    5A 01                      info request
    5A 0A nonce[10]            auth challenge
    5A 0B high[10]             auth answer
    5A 0C level                print density
    5A 03 n 00 00              feed paper by n mm
    5A 04 count16 00 00 dots   start job: number of data packets, max black dots per row
    5A 04 count16 01 00        end job
    55 index16 payload 00      image data
Control frames are zero-padded to 12 bytes, except density and feed.

Printer to host, on NOTIFY_UUID:
    5A 01 ?? ?? mac[6] ?? flag     info reply; flag A4 means 104 byte payloads
    5A 0A low[10]                  auth reply
    5A 0B ok                       auth result, 1 = accepted
    5A 02 battery paper ?? heat .. status, sent every 2 s
    5A 08                          pause sending
    5A 05 index16 ..               resume sending from index
    5A 06 count16 ..               job complete
The printer also echoes 5A 0C and 5A 04 frames.
"""

from dataclasses import dataclass

from .bitmap import Bitmap

DEVICE_NAME = "Thermo Printer"
WRITE_UUID = "0000ffe1-0000-1000-8000-00805f9b34fb"
NOTIFY_UUID = "0000ffe2-0000-1000-8000-00805f9b34fb"

PRINT_WIDTH = 384  # dots per row
DENSITY_LEVELS = range(7)
NONCE_LENGTH = 10
DEFAULT_PAYLOAD_SIZE = 96
LARGE_PAYLOAD_SIZE = 104


def _frame(*fields: int) -> bytes:
    return bytes(fields).ljust(12, b"\x00")


def _u16(value: int) -> tuple[int, int]:
    return value >> 8, value & 0xFF


def crc16_xmodem(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else crc << 1
            crc &= 0xFFFF
    return crc


def _auth_crcs(nonce: bytes, mac: bytes) -> list[int]:
    if len(nonce) != NONCE_LENGTH:
        raise ValueError(f"nonce must be {NONCE_LENGTH} bytes")
    return [crc16_xmodem(bytes([n]) + mac) for n in nonce]


def info_request() -> bytes:
    return _frame(0x5A, 0x01)


def auth_challenge(nonce: bytes) -> bytes:
    if len(nonce) != NONCE_LENGTH:
        raise ValueError(f"nonce must be {NONCE_LENGTH} bytes")
    return _frame(0x5A, 0x0A, *nonce)


def expected_auth_reply(nonce: bytes, mac: bytes) -> bytes:
    """The payload the printer should send back for our challenge."""
    return bytes(crc & 0xFF for crc in _auth_crcs(nonce, mac))


def auth_answer(nonce: bytes, mac: bytes) -> bytes:
    return _frame(0x5A, 0x0B, *(crc >> 8 for crc in _auth_crcs(nonce, mac)))


def set_density(level: int) -> bytes:
    if level not in DENSITY_LEVELS:
        raise ValueError(f"density must be {DENSITY_LEVELS.start}..{DENSITY_LEVELS.stop - 1}")
    return bytes([0x5A, 0x0C, level])


def feed(amount: int) -> bytes:
    if not 0 < amount < 256:
        raise ValueError("feed amount must be 1..255")
    return bytes([0x5A, 0x03, amount, 0, 0])


def start_job(packet_count: int, max_dots: int) -> bytes:
    return _frame(0x5A, 0x04, *_u16(packet_count), 0, 0, min(max_dots, 255))


def end_job(packet_count: int) -> bytes:
    return _frame(0x5A, 0x04, *_u16(packet_count), 1, 0)


def max_dots_per_row(bitmap: Bitmap) -> int:
    return max(int.from_bytes(row, "big").bit_count() for row in bitmap.rows())


def data_packets(bitmap: Bitmap, payload_size: int = DEFAULT_PAYLOAD_SIZE) -> list[bytes]:
    """Split a bitmap into data packets.

    The data is zero-padded to an even number of packets, as the official app does.
    """
    if bitmap.width != PRINT_WIDTH:
        raise ValueError(f"bitmap must be {PRINT_WIDTH} dots wide, not {bitmap.width}")
    count = -(-len(bitmap.data) // payload_size)
    count += count % 2
    data = bitmap.data.ljust(count * payload_size, b"\x00")
    return [
        bytes([0x55, *_u16(i)]) + data[i * payload_size : (i + 1) * payload_size] + b"\x00"
        for i in range(count)
    ]


@dataclass(frozen=True)
class DeviceInfo:
    mac: bytes
    payload_size: int


@dataclass(frozen=True)
class AuthReply:
    payload: bytes


@dataclass(frozen=True)
class AuthResult:
    accepted: bool


@dataclass(frozen=True)
class Status:
    battery_percent: int
    out_of_paper: bool  # seen only with the lid open; False with it closed, even without paper
    overheated: bool  # unverified


@dataclass(frozen=True)
class Pause:
    pass


@dataclass(frozen=True)
class Resume:
    index: int


@dataclass(frozen=True)
class JobComplete:
    packet_count: int


Notification = DeviceInfo | AuthReply | AuthResult | Status | Pause | Resume | JobComplete


def parse_notification(data: bytes) -> Notification | None:
    """Decode a notification; None for those we do not understand (or need)."""
    if len(data) < 2 or data[0] != 0x5A:
        return None
    command, n = data[1], len(data)
    if command == 0x01 and n >= 12:
        size = LARGE_PAYLOAD_SIZE if data[11] == 0xA4 else DEFAULT_PAYLOAD_SIZE
        return DeviceInfo(mac=bytes(data[4:10]), payload_size=size)
    if command == 0x0A and n >= 12:
        return AuthReply(bytes(data[2:12]))
    if command == 0x0B and n >= 3:
        return AuthResult(accepted=data[2] == 1)
    if command == 0x02 and n >= 6:
        return Status(battery_percent=data[2], out_of_paper=data[3] != 0, overheated=data[5] != 0)
    if command == 0x08:
        return Pause()
    if command == 0x05 and n >= 4:
        return Resume((data[2] << 8) | data[3])
    if command == 0x06 and n >= 4:
        return JobComplete((data[2] << 8) | data[3])
    return None
