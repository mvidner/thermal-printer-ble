"""Read ATT traffic from a btsnoop capture (H4 datalink), such as Android's HCI snoop log."""

import struct
from dataclasses import dataclass
from pathlib import Path

ATT_CID = 0x0004
WRITE_COMMAND = 0x52
NOTIFICATION = 0x1B


@dataclass(frozen=True)
class AttPdu:
    received: bool  # True: printer -> phone
    opcode: int
    handle: int
    value: bytes


def att_pdus(path: Path) -> list[AttPdu]:
    data = path.read_bytes()
    if data[:8] != b"btsnoop\0":
        raise ValueError(f"{path} is not a btsnoop file")
    _version, datalink = struct.unpack(">II", data[8:16])
    if datalink != 1002:
        raise ValueError(f"unsupported btsnoop datalink {datalink}")

    pdus = []
    partial: dict[tuple[bool, int], bytearray] = {}  # L2CAP reassembly per direction and connection
    pos = 16
    while pos + 24 <= len(data):
        _orig_len, incl_len, flags, _drops, _time = struct.unpack(">IIIIq", data[pos : pos + 24])
        record = data[pos + 24 : pos + 24 + incl_len]
        pos += 24 + incl_len
        if not record or record[0] != 0x02:  # H4 ACL data
            continue
        received = bool(flags & 1)
        handle_flags, length = struct.unpack("<HH", record[1:5])
        conn, boundary = handle_flags & 0x0FFF, (handle_flags >> 12) & 0b11
        fragment = record[5 : 5 + length]
        key = (received, conn)
        if boundary == 0b01:  # continuation
            if key in partial:
                partial[key] += fragment
        else:
            partial[key] = bytearray(fragment)
        buf = partial.get(key)
        if buf is None or len(buf) < 4:
            continue
        l2cap_length, cid = struct.unpack("<HH", buf[:4])
        if len(buf) < 4 + l2cap_length:
            continue
        del partial[key]
        if cid != ATT_CID or l2cap_length < 3:
            continue
        att = bytes(buf[4 : 4 + l2cap_length])
        pdus.append(AttPdu(received, att[0], struct.unpack("<H", att[1:3])[0], att[3:]))
    return pdus
