# Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## 0.2.0 - 2026-12-28

### Changed

- All Bluetooth failures now raise `PrinterError`: Bluetooth turned off,
  a failed or lost connection, a printer that does not respond.
  Code that caught `bleak.exc.BleakError` or `TimeoutError` needs to be changed.
- `--feed 0` is now an error. It never meant "no feed": without a feed command,
  the printer feeds 10 mm by itself. Use `--feed 1` for the least paper.

### Added

- `--status` shows the battery level and any problem the printer reports,
  without printing.
  In the library: `Printer.status()`.
- Type checkers now use the library's type annotations (`py.typed`).

### Fixed

- The "out of paper" warning is shown once, not every 2 seconds,
  and says that the lid may be open.
- Plain PBM (P1) images with comments after the header are now accepted.
- 16-bit grayscale images no longer print almost entirely white.
- The command shows a short message instead of a traceback when Bluetooth fails
  or when the `--preview` file cannot be saved.
- The warning about a slow Bluetooth link points to the right document.

## 0.1.0 - 2026-12-27

First release.
