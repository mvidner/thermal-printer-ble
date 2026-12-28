"""Talking to the printer over Bluetooth LE."""

import asyncio
import logging
import os
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager, contextmanager
from typing import Any, TypeVar

from bleak import BleakClient, BleakScanner
from bleak.exc import BleakDBusError, BleakError

from . import protocol
from .bitmap import Bitmap

log = logging.getLogger(__name__)

Progress = Callable[[int, int], None]
T = TypeVar("T")

# The printer buffers about 100 packets and pauses us when that fills up.
# On a long job a fast enough link always fills it; if it never pauses,
# the data probably came slower than the printer prints, which garbles the output.
SLOW_LINK_PACKETS = 200
SLOW_LINK_WARNING = (
    "The printer never paused the transfer, so the Bluetooth link was probably "
    "slower than printing, and the printout may be garbled. "
    "On Linux, try a shorter connection interval; see "
    "https://github.com/mvidner/thermal-printer-ble/blob/main/docs/troubleshooting.md"
)


class PrinterError(Exception):
    """Printing failed, on the printer's side or in the Bluetooth connection."""


class PrinterNotFound(PrinterError):
    pass


def _message(error: BleakError) -> str:
    """The text of the error, without the codes that bleak puts next to it in `args`."""
    if isinstance(error, BleakDBusError):
        return str(error)
    texts = [arg for arg in error.args if isinstance(arg, str)]
    return " ".join(texts) or type(error).__name__


@contextmanager
def _bluetooth_errors() -> Iterator[None]:
    """Turn bleak's exceptions into PrinterError, so that callers need not know bleak."""
    try:
        yield
    except BleakError as e:
        raise PrinterError(f"Bluetooth error: {_message(e)}") from e
    except TimeoutError as e:
        raise PrinterError("The Bluetooth connection timed out") from e


class Printer:
    """A connected printer. Get one with `connect()`.

    `client` is a connected `bleak.BleakClient`, or anything with its
    `start_notify` and `write_gatt_char` methods.
    """

    def __init__(self, client: Any) -> None:
        self._client = client
        self._notifications: asyncio.Queue[protocol.Notification] = asyncio.Queue()
        self._payload_size = protocol.DEFAULT_PAYLOAD_SIZE
        self._status: protocol.Status | None = None
        self._status_received = asyncio.Event()

    @property
    def battery_percent(self) -> int | None:
        """Battery charge in the latest status; None if there was no status yet."""
        return self._status.battery_percent if self._status else None

    async def handshake(self, timeout: float = 5.0) -> None:
        """Subscribe to notifications and authenticate. Needed before anything else."""
        with _bluetooth_errors():
            await self._client.start_notify(protocol.NOTIFY_UUID, self._on_notify)
        await self._write(protocol.info_request())
        info = await self._expect(protocol.DeviceInfo, timeout)
        self._payload_size = info.payload_size

        nonce = os.urandom(protocol.NONCE_LENGTH)
        await self._write(protocol.auth_challenge(nonce))
        reply = await self._expect(protocol.AuthReply, timeout)
        if reply.payload != protocol.expected_auth_reply(nonce, info.mac):
            log.warning("Printer's authentication reply does not match; continuing anyway")
        await self._write(protocol.auth_answer(nonce, info.mac))
        result = await self._expect(protocol.AuthResult, timeout)
        if not result.accepted:
            raise PrinterError("The printer rejected authentication")

    async def status(self, timeout: float = 5.0) -> protocol.Status:
        """The latest status. The printer sends one every 2 s; wait for the first if needed."""
        try:
            async with asyncio.timeout(timeout):
                await self._status_received.wait()
        except TimeoutError:
            raise PrinterError("The printer did not send its status") from None
        assert self._status is not None
        return self._status

    async def set_density(self, level: int) -> None:
        """Set print darkness, 0 (lightest) to 6."""
        await self._write(protocol.set_density(level))
        await asyncio.sleep(0.1)

    async def feed(self, amount: int) -> None:
        """Feed blank paper, `amount` in millimetres.

        After a job the printer feeds 10 mm by itself, unless this is called right after it.
        """
        while amount > 0:
            step = min(255, amount)
            await self._write(protocol.feed(step))
            amount -= step
            await asyncio.sleep(0.3)

    async def print(
        self,
        bitmap: Bitmap,
        *,
        progress: Progress | None = None,
        packet_interval: float = 0.004,
        stall_timeout: float = 30.0,
    ) -> None:
        """Print a bitmap at most PRINT_WIDTH dots wide; narrower ones are left-aligned.

        `progress(sent, total)` is called after each data packet.
        """
        if bitmap.width > protocol.PRINT_WIDTH:
            raise ValueError(
                f"bitmap is {bitmap.width} dots wide, the maximum is {protocol.PRINT_WIDTH}"
            )
        bitmap = bitmap.padded(protocol.PRINT_WIDTH)
        packets = protocol.data_packets(bitmap, self._payload_size)
        count = len(packets)

        self._drain()
        await self._write(protocol.start_job(count, protocol.max_dots_per_row(bitmap)))
        await asyncio.sleep(0.05)

        # Flow control: the printer says Pause when its buffer fills,
        # then Resume with the index to continue (and maybe resend) from.
        next_index, paused, ever_paused = 0, False, False
        while True:
            if not paused and next_index < count:
                await self._write(packets[next_index])
                next_index += 1
                if progress:
                    progress(next_index, count)
                await asyncio.sleep(packet_interval)
                received = self._drain()
            else:
                try:
                    async with asyncio.timeout(stall_timeout):
                        received = [await self._notifications.get()]
                except TimeoutError:
                    raise PrinterError("The printer stopped responding") from None

            for notification in received:
                match notification:
                    case protocol.Pause():
                        paused = ever_paused = True
                    case protocol.Resume(index=index):
                        next_index, paused = min(index, count), False
                    case protocol.JobComplete(packet_count=total):
                        await self._write(protocol.end_job(count))
                        if total != count:
                            raise PrinterError(f"The printer received {total} of {count} packets")
                        if count >= SLOW_LINK_PACKETS and not ever_paused:
                            log.warning(SLOW_LINK_WARNING)
                        return

    async def _write(self, data: bytes) -> None:
        log.debug("-> %s", data.hex())
        with _bluetooth_errors():
            await self._client.write_gatt_char(protocol.WRITE_UUID, data, response=False)

    def _on_notify(self, _characteristic: Any, data: bytearray) -> None:
        log.debug("<- %s", data.hex())
        notification = protocol.parse_notification(bytes(data))
        if isinstance(notification, protocol.Status):
            previous, self._status = self._status, notification
            self._status_received.set()
            # A status comes every 2 s, so warn only when a problem appears
            if notification.out_of_paper and not (previous and previous.out_of_paper):
                log.warning("The printer reports: out of paper, or the lid is open")
            if notification.overheated and not (previous and previous.overheated):
                log.warning("The printer reports: overheated")
        elif notification is not None:
            self._notifications.put_nowait(notification)

    async def _expect(self, kind: type[T], timeout: float) -> T:
        try:
            async with asyncio.timeout(timeout):
                while True:
                    notification = await self._notifications.get()
                    if isinstance(notification, kind):
                        return notification
                    log.debug("Ignoring %r while waiting for %s", notification, kind.__name__)
        except TimeoutError:
            raise PrinterError("The printer did not respond") from None

    def _drain(self) -> list[protocol.Notification]:
        received = []
        while not self._notifications.empty():
            received.append(self._notifications.get_nowait())
        return received


@asynccontextmanager
async def connect(
    name: str = protocol.DEVICE_NAME, *, scan_timeout: float = 20.0, timeout: float = 5.0
) -> AsyncIterator[Printer]:
    """Find the printer by its Bluetooth name, connect, and authenticate."""
    with _bluetooth_errors():
        device = await BleakScanner.find_device_by_name(name, timeout=scan_timeout)
    if device is None:
        raise PrinterNotFound(
            f"No printer named {name!r} found. "
            "Is it switched on, and is the phone app disconnected?"
        )
    # Not `async with client`, to tell its errors from those in the caller's code
    client = BleakClient(device)
    with _bluetooth_errors():
        await client.connect()
    try:
        printer = Printer(client)
        await printer.handshake(timeout)
        yield printer
        await asyncio.sleep(1)  # let the last writes go out before disconnecting
    finally:
        with _bluetooth_errors():
            await client.disconnect()
