# Thermal Printer

A Python library for printing on **Tronic Mini Pocket Printer**,
a Bluetooth-connected thermal 58 mm pocket printer sold by Lidl.
In Bluetooth scans it identifies itself as `Thermo Printer`. Product codes: IAN 558978_2601, Delta-Sport-Nr.: MP-18221, EAN 4054599594439

## Usage

```sh
./thermal-printer image.pbm
```

The above is totally simple but it only works if you have already downloaded
this repo and your image is in a black-and-white not-too-wide format.

The following longer invocation solves both by:
1. downloading this library with [uv][]
2. using [Pillow][] to resize and dither any PNG, JPG, GIF image

```sh
uvx --with pillow --from git+https://github.com/mvidner/thermal-printer thermal-printer image.png
```

(That long `--from` is needed until this library is published on PyPI.)

Alternatively, you can convert your image to the [Netpbm][] P1/P4 bitmap
format with:
`magick image.jpg -resize 384x -dither FloydSteinberg -monochrome image.pbm`

[Netpbm]: https://en.wikipedia.org/wiki/Netpbm
[Pillow]: https://python-pillow.org/
[uv]: https://docs.astral.sh/uv/

## Troubleshooting: garbled printout on Linux

> TODO(you): What does a garbled printout look like? (Your photos: clean for
> about 25 mm, then lines printed over each other.) What warning does the CLI
> print in that case?

> TODO(you): Why does it happen? How much do you want to explain: that the
> printer's buffer runs dry when Bluetooth delivers data more slowly than it
> prints, that some adapters send only 2 packets per connection event, and
> that Linux defaults to a 30-50 ms connection interval?

> TODO(you): Is this Linux only? You have tested one USB adapter (Realtek
> 0bda:8771) on Linux, plus the official app on Android. What do you want to
> say about macOS, Windows and other adapters?

The fix that worked: a 7.5-15 ms connection interval, in the `[LE]` section
of `/etc/bluetooth/main.conf`:

```ini
MinConnectionInterval=6
MaxConnectionInterval=12
```

```sh
sudo systemctl restart bluetooth
bluetoothctl remove 26:08:13:00:8C:B3   # your printer's address
# then unplug and replug a USB Bluetooth adapter
```

> TODO(you): Why are the last two steps needed? (The old interval stayed
> cached for the printer until both were done.) How does a user find their
> printer's address? Does this setting affect their other Bluetooth devices,
> and do they need to undo it?

## Features

The printer has 384 dots per line and the printable area is 48 mm wide;
the resolution is 203 dpi.

This library deliberately focuses on doing one thing well:
printing a black-and-white image that is at most 384 pixels wide.
That's why even the Pillow dependency is optional.

## Protocol

## License

MIT

## Acknowledgements

Made by [Martin Vidner][mvidner], with LLM assistance.
Most of my thinking time was spent on deciding _what_ to build to make it useful.

Based on [tronic-pocket-printer][] by Patryk Pyrkosz.

[mvidner]: https://github.com/mvidner
[tronic-pocket-printer]: https://github.com/pyrkoszzz/tronic-pocket-printer
