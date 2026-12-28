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
    assert "Printing: 100%" in output and "Battery: 80%" in output


def test_bluetooth_off(monkeypatch):
    use_fake_bluetooth(monkeypatch, FakePrinterClient(), BleakError("adapter is off"))
    with pytest.raises(SystemExit, match="adapter is off"):
        main([IMAGE])
