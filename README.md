# Thermal Printer

A Python library for printing on **Tronic Mini Pocket Printer**,
a Bluetooth-connected thermal 57 mm pocket printer sold by Lidl.
In Bluetooth scans it identifies itself as `Thermo Printer`. Product codes: IAN 558978_2601, Delta-Sport-Nr.: MP-18221, EAN 4054599594439

## Usage

```sh
./thermal-printer-ble image.pbm
```

The above is totally simple but it only works if you have already downloaded
this repo and your image is in a black-and-white not-too-wide format.

The following longer invocation solves both by:
1. downloading this library with [uv][]
2. using [Pillow][] to resize and dither any PNG, JPG, GIF image

```sh
uvx --with pillow thermal-printer-ble image.png
```

Alternatively, you can convert your image to the [Netpbm][] P1/P4 bitmap
format with:
`magick image.jpg -resize 384x -dither FloydSteinberg -monochrome image.pbm`

[Netpbm]: https://en.wikipedia.org/wiki/Netpbm
[Pillow]: https://python-pillow.org/
[uv]: https://docs.astral.sh/uv/

### Troubleshooting

If it prints but the printout looks garbled after about 25 mm, see
[docs/troubleshooting.md](https://github.com/mvidner/thermal-printer-ble/blob/main/docs/troubleshooting.md).

## Features

The printer has 384 dots per line and the printable area is 48 mm wide;
the resolution is 203 dpi.

This library deliberately focuses on doing one thing well:
printing a black-and-white image that is at most 384 pixels wide.
That's why even the Pillow dependency is optional.

## Protocol

See [docs/protocol.md](https://github.com/mvidner/thermal-printer-ble/blob/main/docs/protocol.md) for a description. The [protocol/](https://github.com/mvidner/thermal-printer-ble/tree/main/protocol)
directory has a btsnoop log of a communication that is the base of most of the
findings.

## License

MIT

## Acknowledgements

Made by [Martin Vidner][mvidner], with LLM assistance.
Most of my thinking time was spent on deciding _what_ to build to make it useful.

Based on [tronic-pocket-printer][] by Patryk Pyrkosz.

[mvidner]: https://github.com/mvidner
[tronic-pocket-printer]: https://github.com/pyrkoszzz/tronic-pocket-printer
