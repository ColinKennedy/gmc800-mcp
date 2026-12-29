"""Check serial frames, decoding and failure handling."""

from datetime import datetime
from unittest.mock import MagicMock, call

import pytest

import counter
import server


@pytest.fixture
def port(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Intercept USB traffic without waiting for the counter."""
    serial = MagicMock()
    monkeypatch.setattr("counter.serial.Serial", serial)
    monkeypatch.setattr("counter.time.sleep", lambda seconds: None)
    connection = MagicMock()
    serial.return_value.__enter__.return_value = connection

    return connection


def test_live(port: MagicMock) -> None:
    """Retry a silent query and decode four-byte counts."""
    port.read.side_effect = [counter.FIRMWARE, b"", bytes.fromhex("00000102"), bytes(4)]
    assert server.get_live_reading()["cpm"] == 258
    assert port.write.call_args_list == [
        call(b"<GETVER>>"),
        call(b"<GETCPM>>"),
        call(b"<GETCPM>>"),
        call(b"<GETCPS>>"),
    ]


def test_partial(port: MagicMock) -> None:
    """Reject a truncated measurement."""
    port.read.side_effect = [counter.FIRMWARE, b"\x00"]

    with pytest.raises(RuntimeError, match="1 of 4"):
        server.get_live_reading()


def test_wrong_device(port: MagicMock) -> None:
    """Stop before sending a key to another device."""
    port.read.return_value = b"GMC-500Re2.01"

    with pytest.raises(RuntimeError, match="GMC800_PORT"):
        server.press_button("menu")

    port.write.assert_called_once_with(b"<GETVER>>")


@pytest.mark.parametrize("index,key", list(enumerate(["back", "down", "up", "menu"])))
def test_button(port: MagicMock, index: int, key: server.Button) -> None:
    """Map each short press to one frame."""
    port.read.return_value = counter.FIRMWARE
    assert server.press_button(key) == {"sent": key, "screen_verified": False}
    assert port.write.call_args_list == [
        call(b"<GETVER>>"),
        call(f"<KEY{index}>>".encode()),
    ]


def test_clock(port: MagicMock, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify clock encoding and readback."""
    clock = MagicMock(wraps=datetime)
    clock.now.return_value = datetime(2026, 12, 25, 13, 30, 20)
    monkeypatch.setattr(server, "datetime", clock)
    stamp = bytes([26, 12, 25, 13, 30, 20])
    port.read.side_effect = [
        counter.FIRMWARE,
        stamp + b"\xaa",
        b"\xaa",
        stamp + b"\xaa",
    ]
    assert server.sync_clock()["device_time"] == "2026-12-25T13:30:20"
    assert port.write.call_args_list[2] == call(b"<SETDATETIME" + stamp + b">>")


def test_settings(port: MagicMock) -> None:
    """Decode independent volume and threshold fields."""
    cfg = bytearray(512)
    cfg[122] = 14
    cfg[125:129] = (300).to_bytes(4, "big")
    port.read.side_effect = [counter.FIRMWARE, bytes(cfg)]
    result = server.get_settings()
    assert result["voice_volume"] == 14
    assert result["alarm_cpm"] == 300
