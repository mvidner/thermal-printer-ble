"""The thermal-printer-ble command."""

import argparse
import asyncio
import io
import logging
import sys
from collections.abc import Coroutine
from pathlib import Path
from typing import Any

from .bitmap import Bitmap
from .printer import PrinterError, connect
from .protocol import DENSITY_LEVELS, DEVICE_NAME, PRINT_WIDTH

DOTS_PER_MM = 8  # 203 dpi

PILLOW_HINT = """\
Only PBM images (P1, P4) can be read without Pillow. Add it, for example:
  uvx --with pillow thermal-printer-ble IMAGE
  uv run --with pillow --script ./thermal-printer-ble IMAGE"""


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    if args.verbose:
        logging.basicConfig(format="%(relativeCreated)8.1f ms %(message)s", level=logging.DEBUG)
    else:
        logging.basicConfig(format="%(message)s", level=logging.INFO)
    # bleak's own debug output is too noisy for -v
    logging.getLogger("bleak").setLevel(logging.INFO)

    if args.status:
        _run(_show_status())
        return

    try:
        bitmap = _load(args.image, args.dither)
    except (OSError, ValueError) as e:
        sys.exit(f"{args.image}: {e}")
    print(f"{bitmap.width}x{bitmap.height} dots, {bitmap.height / DOTS_PER_MM:.0f} mm of paper")

    if args.preview:
        try:
            _save(bitmap, args.preview)
        except (OSError, ValueError) as e:
            sys.exit(f"{args.preview}: {e}")
        print(f"Preview saved to {args.preview}")
        return

    _run(_print(bitmap, args.density, args.feed, args.packet_interval))


def _run(coroutine: Coroutine[Any, Any, None]) -> None:
    """Run the part that talks to the printer; exit with a short message if it fails."""
    try:
        asyncio.run(coroutine)
    except PrinterError as e:
        sys.exit(str(e))
    except KeyboardInterrupt:
        sys.exit("Interrupted")


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="thermal-printer-ble",
        description=f"Print an image on the {DEVICE_NAME!r} Bluetooth printer.",
    )
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument(
        "image",
        nargs="?",
        help=f"PBM (P1, P4) up to {PRINT_WIDTH} dots wide, printed as is; "
        f"or any other format (needs Pillow), scaled to {PRINT_WIDTH} dots",
    )
    action.add_argument(
        "--status",
        action="store_true",
        help="show the battery level and any problem the printer reports, without printing",
    )
    dither = parser.add_mutually_exclusive_group()
    dither.add_argument(
        "--dither-photo",
        dest="dither",
        action="store_const",
        const="photo",
        default="photo",
        help="Floyd-Steinberg dithering, for photos and drawings (default)",
    )
    dither.add_argument(
        "--dither-text",
        dest="dither",
        action="store_const",
        const="text",
        help="plain black/white threshold, for text and line art",
    )
    parser.add_argument(
        "--density",
        type=int,
        choices=DENSITY_LEVELS,
        help="darkness, 0 (light) to 6 (default: keep the printer's setting)",
    )
    parser.add_argument(
        "--feed",
        type=_feed_amount,
        metavar="MM",
        help="blank paper after printing, at least 1 (default: leave it to the printer, 10 mm)",
    )
    parser.add_argument(
        "--preview",
        metavar="FILE",
        help="save what would be printed (.pbm, or any format with Pillow) and exit",
    )
    parser.add_argument(
        "--packet-interval",
        type=float,
        default=0.004,
        metavar="SECONDS",
        help="pause between image data packets (default: %(default)s)",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="log the Bluetooth traffic")
    return parser.parse_args(argv)


def _feed_amount(text: str) -> int:
    # Not 0: without a feed command, the printer feeds 10 mm by itself
    if not text.isdecimal() or int(text) < 1:
        raise argparse.ArgumentTypeError("must be a whole number, at least 1")
    return int(text)


def _load(path: str, dither: str) -> Bitmap:
    data = Path(path).read_bytes()
    if data[:2] in (b"P1", b"P4"):
        bitmap = Bitmap.from_pbm(data)
        if bitmap.width > PRINT_WIDTH:
            raise ValueError(
                f"PBM image is {bitmap.width} dots wide, the printer has {PRINT_WIDTH}"
            )
        return bitmap
    _require_pillow()
    from . import imaging

    return imaging.load(io.BytesIO(data), imaging.Dither(dither))


def _save(bitmap: Bitmap, path: str) -> None:
    if path.lower().endswith(".pbm"):
        Path(path).write_bytes(bitmap.to_pbm())
    else:
        _require_pillow()
        from . import imaging

        imaging.to_pil(bitmap).save(path)


def _require_pillow() -> None:
    """Exit with a hint if Pillow, which the `imaging` module needs, is not installed."""
    try:
        import PIL  # noqa: F401
    except ModuleNotFoundError:
        sys.exit(PILLOW_HINT)


async def _print(
    bitmap: Bitmap, density: int | None, feed: int | None, packet_interval: float
) -> None:
    print(f"Looking for {DEVICE_NAME!r}...")
    async with connect() as printer:
        print("Connected.")
        if density is not None:
            await printer.set_density(density)
        await printer.print(bitmap, progress=_show_progress, packet_interval=packet_interval)
        print()
        if feed is not None:
            await printer.feed(feed)
    if printer.battery_percent is not None:
        print(f"Battery: {printer.battery_percent}%")


async def _show_status() -> None:
    print(f"Looking for {DEVICE_NAME!r}...")
    async with connect() as printer:
        # Problems, such as no paper, are logged as warnings by the library
        status = await printer.status()
    print(f"Battery: {status.battery_percent}%")


def _show_progress(sent: int, total: int) -> None:
    print(f"\rPrinting: {sent * 100 // total}%", end="", flush=True)
