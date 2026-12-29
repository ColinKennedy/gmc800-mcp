"""Exchange framed serial commands with a GMC-800."""

import os
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

import serial

_lock = threading.Lock()
FIRMWARE = b"GMC-800Re2.01"


class Counter:
    """Serialize command frames on one open GMC-800 connection."""

    def __init__(self, port: serial.Serial) -> None:
        """Use an already open port for this connection."""
        self.port = port

    def send(self, command: bytes) -> None:
        """Allow firmware time to finish the previous response."""
        time.sleep(0.12)
        self.port.write(b"<" + command + b">>")

    def query(self, command: bytes, size: int) -> bytes:
        """Retry a silent read once. A partial frame cannot be decoded safely."""
        for _ in range(2):
            self.send(command)
            data = self.port.read(size)

            if data:
                break

        if len(data) != size:
            raise RuntimeError(
                f"{command!r} returned {len(data)} of {size} bytes. Check USB and retry."
            )

        return data

    def settings(self) -> dict[str, int]:
        """Decode selected Re2.01 fields using the PyGMC 0.16 GMC-800 layout."""
        data = self.query(b"GETCFG", 512)

        return {
            "voice_volume": data[122],
            "click_sound": data[121],
            "backlight_level": data[53],
            "led": data[60],
            "save_mode": data[32],
            "power_saving_mode": data[44],
            "alarm_volume": data[71],
            "vibration": data[123],
            "alarm_cpm": int.from_bytes(data[125:129], "big"),
            "theme": data[129],
        }


@contextmanager
def connect() -> Iterator[Counter]:
    """Check identity before any other command and release the port on exit."""
    name = os.getenv("GMC800_PORT", "COM3")

    with _lock, serial.Serial(name, 115200, timeout=2.5, write_timeout=1) as port:
        counter = Counter(port)
        version = counter.query(b"GETVER", 13)

        if version != FIRMWARE:
            raise RuntimeError(
                f"Expected {FIRMWARE!r} on {name}, received {version!r}. Check GMC800_PORT and firmware."
            )

        yield counter
