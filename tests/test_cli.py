"""Run the command, with a fake printer where it needs one."""

from pathlib import Path

import pytest
from bleak.exc import BleakError

from thermal_printer_ble import protocol
from thermal_printer_ble.cli import main

from .test_printer import FakePrinterClient, use_fake_bluetooth

IMAGE = str(Path(__file__).parent / "test_triangle.pbm")


def test_print(monkeypatch, capsys):
    client = FakePrinterClient()
    use_fake_bluetooth(monkeypatch, client)
    main([IMAGE, "--density", "3", "--packet-interval", "0"])
    assert protocol.set_density(3) in client.writes
    assert not client.connected
    output = capsys.readouterr().out
    assert "Printing: 100%" in output
    assert "Battery: 80%" in output


@pytest.mark.parametrize(
    ("problems", "warnings"),
    [
        ({}, []),
        ({"out_of_paper": True}, ["The printer reports: out of paper, or the lid is open"]),
        ({"overheated": True}, ["The printer reports: overheated"]),
    ],
)
def test_status(monkeypatch, capsys, caplog, problems, warnings):
    client = FakePrinterClient(**problems)
    use_fake_bluetooth(monkeypatch, client)
    main(["--status"])
    assert capsys.readouterr().out.splitlines()[1:] == ["Battery: 80%"]
    assert caplog.messages == warnings
    assert not client.connected
    # Nothing but the handshake
    assert {w[:2] for w in client.writes} == {b"\x5a\x01", b"\x5a\x0a", b"\x5a\x0b"}


@pytest.mark.parametrize("argv", [[], [IMAGE, "--status"]])
def test_either_image_or_status(argv, capsys):
    with pytest.raises(SystemExit):
        main(argv)
    assert "--status" in capsys.readouterr().err


def test_feed(monkeypatch):
    client = FakePrinterClient()
    use_fake_bluetooth(monkeypatch, client)
    main([IMAGE, "--feed", "1", "--packet-interval", "0"])
    assert client.writes[-1] == protocol.feed(1)


def test_no_feed_command_by_default(monkeypatch):
    client = FakePrinterClient()
    use_fake_bluetooth(monkeypatch, client)
    main([IMAGE, "--packet-interval", "0"])
    assert not any(w.startswith(b"\x5a\x03") for w in client.writes)


@pytest.mark.parametrize("amount", ["0", "-1", "x"])
def test_wrong_feed(amount, capsys):
    with pytest.raises(SystemExit):
        main([IMAGE, "--feed", amount])
    assert "argument --feed: must be a whole number, at least 1" in capsys.readouterr().err


def test_bluetooth_off(monkeypatch):
    use_fake_bluetooth(monkeypatch, FakePrinterClient(), BleakError("adapter is off"))
    with pytest.raises(SystemExit, match="adapter is off"):
        main([IMAGE])


def test_preview(tmp_path):
    preview = tmp_path / "preview.pbm"
    main([IMAGE, "--preview", str(preview)])
    assert preview.read_bytes().startswith(b"P4\n384 384\n")


def test_preview_in_missing_directory(tmp_path):
    preview = str(tmp_path / "missing" / "preview.pbm")
    with pytest.raises(SystemExit, match=r"preview\.pbm: .*No such file"):
        main([IMAGE, "--preview", preview])


def test_preview_in_unknown_format(tmp_path):
    pytest.importorskip("PIL")
    preview = str(tmp_path / "preview.nosuch")
    with pytest.raises(SystemExit, match=r"preview\.nosuch: unknown file extension"):
        main([IMAGE, "--preview", preview])
