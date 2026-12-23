# Thermal Printer

A Python library for printing on **Tronic Mini Pocket Printer**,
a Bluetooth-connected thermal 58 mm pocket printer sold by Lidl.
In Bluetooth scans it identifies itself as `Thermo Printer`. Product codes: IAN 558978_2601, Delta-Sport-Nr.: MP-18221, EAN 4054599594439

## Usage

```sh
uvx --from git+https://github.com/mvidner/thermal-printer thermal-printer image.png
```

If you are not familiar with [uv][]:
the above is a shorthand for downloading thermal-printer off this repo
and running it as a script.

[uv]: https://docs.astral.sh/uv/

## Features

The printer has 384 dots per line and the printable area is 48 mm wide;
the resolution is 203 dpi.

This library deliberately focuses on doing one thing well:
printing a black-and-white image that is at most 384 pixels wide.

## Protocol

## License

MIT

Made by [Martin Vidner][mvidner], with LLM assistance.

[mvidner]: https://github.com/mvidner

## Acknowledgements

Based on [tronic-pocket-printer][] by Patryk Pyrkosz

[tronic-pocket-printer]: https://github.com/pyrkoszzz/tronic-pocket-printer
