"""Run Printer against a fake that plays the printer's side, as seen in the capture."""

import asyncio
from collections.abc import Callable
from typing import Any

import pytest
from bleak.exc import BleakDBusError, BleakError

from thermal_printer_ble import Bitmap, Printer, PrinterError, Status, connect, protocol

MAC = bytes.fromhex("260813008cb3")


class FakePrinterClient:
    """Stands in for a BleakClient connected to the printer."""

    def __init__(
        self,
        *,
        pause_after: int | None = None,
        resume_from: int = 0,
        accept_auth: bool = True,
        complete: bool = True,
        silent: bool = False,
        out_of_paper: bool = False,
        overheated: bool = False,
        connect_error: Exception | None = None,
        lost_at_packet: int | None = None,
    ):
        self.pause_after = pause_after
        self.resume_from = resume_from
        self.accept_auth = accept_auth
        self.complete = complete
        self.silent = silent
        self.status = frame(0x5A, 0x02, 80, out_of_paper, 0, overheated, 0, 3, 3, 0x25)
        self.connect_error = connect_error
        self.lost_at_packet = lost_at_packet
        self.connected = False
        self.writes: list[bytes] = []
        self.data_indices: list[int] = []
        self._callback: Callable[[Any, bytearray], None] | None = None
        self._packet_count = 0
        self._received: set[int] = set()

    async def connect(self):
        if self.connect_error:
            raise self.connect_error
        self.connected = True

    async def disconnect(self):
        self.connected = False

    async def start_notify(self, uuid, callback):
        assert uuid == protocol.NOTIFY_UUID
        self._callback = callback
        if not self.silent:
            callback(None, bytearray(self.status))

    async def write_gatt_char(self, uuid, data, response=False):
        assert uuid == protocol.WRITE_UUID
        assert not response
        assert self._callback, "start_notify must come first"
        data = bytes(data)
        self.writes.append(data)
        for reply in self._respond(data):
            self._callback(None, bytearray(reply))

    def _respond(self, data: bytes) -> list[bytes]:
        if self.silent:
            return []
        if data[0] == 0x55:
            index = (data[1] << 8) | data[2]
            if index == self.lost_at_packet:
                raise BleakError("Not connected")
            self.data_indices.append(index)
            self._received.add(index)
            if index == self.pause_after:
                self.pause_after = None
                return [frame(0x5A, 0x08), frame(0x5A, 0x05, 0, self.resume_from, 1)]
            if self.complete and len(self._received) == self._packet_count:
                return [frame(0x5A, 0x06, self._packet_count >> 8, self._packet_count & 0xFF, 1)]
            return []
        match data[1]:
            case 0x01:
                return [frame(0x5A, 0x01, 0, 3, *MAC, 1, 0)]
            case 0x0A:
                return [frame(0x5A, 0x0A, *protocol.expected_auth_reply(data[2:12], MAC))]
            case 0x0B:
                return [frame(0x5A, 0x0B, 1 if self.accept_auth else 0)]
            case 0x04 if data[5] == 0:
                self._packet_count = (data[2] << 8) | data[3]
                return [self.status]
        return []


def frame(*fields: int) -> bytes:
    return bytes(fields).ljust(12, b"\x00")


def run(coroutine):
    return asyncio.run(coroutine)


def black_rows(height: int) -> Bitmap:
    return Bitmap(384, height, b"\xff" * 48 * height)


def test_print_with_pause_and_resend():
    client = FakePrinterClient(pause_after=5, resume_from=3)
    progress = []

    async def scenario():
        printer = Printer(client)
        await printer.handshake(timeout=1)
        await printer.print(
            black_rows(20), packet_interval=0, progress=lambda s, t: progress.append(s)
        )
        return printer

    printer = run(scenario())
    assert client.data_indices == [0, 1, 2, 3, 4, 5, 3, 4, 5, 6, 7, 8, 9]
    assert client.writes[-1] == protocol.end_job(10)
    assert progress[-1] == 10
    assert printer.battery_percent == 80


def test_narrow_bitmap_is_padded():
    client = FakePrinterClient()

    async def scenario():
        printer = Printer(client)
        await printer.handshake(timeout=1)
        await printer.print(Bitmap(8, 1, b"\xff"), packet_interval=0)

    run(scenario())
    first_packet = next(w for w in client.writes if w[0] == 0x55)
    assert first_packet[3:51] == b"\xff" + bytes(47)


def test_too_wide_bitmap():
    async def scenario():
        await Printer(FakePrinterClient()).print(Bitmap(385, 1, bytes(49)))

    with pytest.raises(ValueError, match="385 dots wide"):
        run(scenario())


def test_rejected_auth():
    async def scenario():
        await Printer(FakePrinterClient(accept_auth=False)).handshake(timeout=1)

    with pytest.raises(PrinterError):
        run(scenario())


def test_stall():
    client = FakePrinterClient(complete=False)

    async def scenario():
        printer = Printer(client)
        await printer.handshake(timeout=1)
        await printer.print(black_rows(2), packet_interval=0, stall_timeout=0.1)

    with pytest.raises(PrinterError, match="stopped responding"):
        run(scenario())


def test_silent_printer():
    with pytest.raises(PrinterError, match="did not respond"):
        run(Printer(FakePrinterClient(silent=True)).handshake(timeout=0.1))


def test_status():
    client = FakePrinterClient(out_of_paper=True)

    async def scenario():
        printer = Printer(client)
        assert printer.battery_percent is None
        await printer.handshake(timeout=1)
        return await printer.status(timeout=1)

    assert run(scenario()) == Status(battery_percent=80, out_of_paper=True, overheated=False)


def test_repeated_status_warns_once(caplog):
    # One status after connecting, another when the job starts
    print_job(FakePrinterClient(out_of_paper=True), black_rows(2))
    assert caplog.text.count("out of paper") == 1


def test_no_status():
    with pytest.raises(PrinterError, match="did not send its status"):
        run(Printer(FakePrinterClient(silent=True)).status(timeout=0.1))


def test_connection_lost_while_printing():
    with pytest.raises(PrinterError, match="Not connected"):
        print_job(FakePrinterClient(lost_at_packet=3), black_rows(20))


def use_fake_bluetooth(
    monkeypatch: pytest.MonkeyPatch,
    client: FakePrinterClient,
    scan_error: Exception | None = None,
) -> None:
    """Make `connect()` find `client`, or fail with `scan_error`."""

    async def find_device_by_name(name, timeout):
        if scan_error:
            raise scan_error
        return "a device"

    monkeypatch.setattr("bleak.BleakScanner.find_device_by_name", find_device_by_name)
    monkeypatch.setattr("thermal_printer_ble.printer.BleakClient", lambda device: client)


async def just_connect():
    async with connect():
        pass


def test_bluetooth_off(monkeypatch):
    use_fake_bluetooth(monkeypatch, FakePrinterClient(), BleakError("adapter is off"))
    with pytest.raises(PrinterError, match="adapter is off"):
        run(just_connect())


@pytest.mark.parametrize(
    ("error", "message"),
    [(BleakError("no such device"), "no such device"), (TimeoutError(), "timed out")],
)
def test_failed_connection(monkeypatch, error, message):
    use_fake_bluetooth(monkeypatch, FakePrinterClient(connect_error=error))
    with pytest.raises(PrinterError, match=message):
        run(just_connect())


@pytest.mark.parametrize(
    ("error", "message"),
    [
        # Like BleakBluetoothNotAvailableError and BleakGATTProtocolError, not in all bleak versions
        (BleakError("No adapters.", object()), "Bluetooth error: No adapters."),
        (BleakError(14, "Unlikely Error"), "Bluetooth error: Unlikely Error"),
        (BleakDBusError("org.bluez.Error", ["Busy"]), "Bluetooth error: [org.bluez.Error] Busy"),
        (BleakError(), "Bluetooth error: BleakError"),
    ],
)
def test_bluetooth_error_message(monkeypatch, error, message):
    use_fake_bluetooth(monkeypatch, FakePrinterClient(), error)
    with pytest.raises(PrinterError) as caught:
        run(just_connect())
    assert str(caught.value) == message


def test_disconnects_after_an_error(monkeypatch):
    client = FakePrinterClient(accept_auth=False)
    use_fake_bluetooth(monkeypatch, client)
    with pytest.raises(PrinterError, match="rejected"):
        run(just_connect())
    assert client.writes
    assert not client.connected


def test_errors_in_the_callers_code_are_not_changed(monkeypatch):
    async def scenario():
        async with connect():
            raise TimeoutError("not about the printer")

    use_fake_bluetooth(monkeypatch, FakePrinterClient())
    with pytest.raises(TimeoutError, match="not about the printer"):
        run(scenario())


def print_job(client: FakePrinterClient, bitmap: Bitmap) -> None:
    async def scenario():
        printer = Printer(client)
        await printer.handshake(timeout=1)
        await printer.print(bitmap, packet_interval=0)

    run(scenario())


def test_long_job_without_pause_warns_about_slow_link(caplog):
    print_job(FakePrinterClient(), black_rows(400))  # 200 packets
    assert "never paused" in caplog.text
    assert "/docs/troubleshooting.md" in caplog.text


def test_long_job_with_pause_does_not_warn(caplog):
    print_job(FakePrinterClient(pause_after=99, resume_from=95), black_rows(400))
    assert "never paused" not in caplog.text


def test_short_job_does_not_warn(caplog):
    print_job(FakePrinterClient(), black_rows(100))  # 50 packets
    assert "never paused" not in caplog.text
