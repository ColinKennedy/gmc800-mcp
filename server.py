"""Serve GMC-800 measurements and controls over MCP."""

import time
from datetime import datetime
from enum import StrEnum
from statistics import mean
from typing import Annotated, Literal, NamedTuple

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field, StrictInt

from counter import FIRMWARE, Counter, connect

__all__ = (
    "Button",
    "get_device_info",
    "get_display_mode",
    "get_live_reading",
    "get_settings",
    "mcp",
    "press_button",
    "sample_radiation",
    "show_page",
    "sync_clock",
)

Button = Literal["back", "down", "up", "menu"]
mcp = FastMCP("GMC-800")
_READ = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
_WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False)


class _Reading(NamedTuple):
    """Keep both counts with the host time of the read."""

    timestamp: str
    cpm: int
    cps: int

    def as_dict(self) -> dict[str, object]:
        """Preserve field names in the MCP response."""
        return {"timestamp": self.timestamp, "cpm": self.cpm, "cps": self.cps}


class _Page(StrEnum):
    """Display pages selectable through MCP on Re2.01, in cycling order."""

    DOSE_RATE = "dose_rate"
    GRAPHIC = "graphic"
    DOSIMETER = "dosimeter"
    HISTORY = "history"
    MENU = "menu"


def _display_modes() -> tuple[_Page, ...]:
    """List the pages at the positions of their mode codes."""
    return (
        _Page.DOSE_RATE,
        _Page.GRAPHIC,
        _Page.DOSIMETER,
        _Page.HISTORY,
        _Page.MENU,
    )


def _clock_frame(counter: Counter) -> bytes:
    """Query the seven-byte clock response, which must end in an acknowledgement."""
    data = counter.query(b"GETDATETIME", 7)

    if data[-1] != 0xAA:
        raise RuntimeError("Invalid clock response")

    return data


def _device_time(counter: Counter) -> datetime:
    """Decode the device clock, which keeps a two-digit year."""
    data = _clock_frame(counter)

    return datetime(2000 + data[0], *data[1:6])


@mcp.tool(annotations=_READ)
def get_device_info() -> dict[str, str | None]:
    """Verify the connected counter and read its local clock."""
    with connect() as counter:
        return {
            "port": counter.port.port,
            "version": FIRMWARE.decode(),
            "device_time": _device_time(counter).isoformat(),
        }


def _reading(counter: Counter) -> _Reading:
    """Read consecutive registers. CPM and CPS describe different windows."""
    cpm = int.from_bytes(counter.query(b"GETCPM", 4), "big")
    cps = int.from_bytes(counter.query(b"GETCPS", 4), "big")

    return _Reading(
        timestamp=datetime.now().astimezone().isoformat(timespec="milliseconds"),
        cpm=cpm,
        cps=cps,
    )


@mcp.tool(annotations=_READ)
def get_live_reading() -> dict[str, object]:
    """Read current counts per minute and counts per second with host time."""
    with connect() as counter:
        return _reading(counter).as_dict()


@mcp.tool(annotations=_READ)
def sample_radiation(
    samples: Annotated[int, Field(ge=2, le=30)] = 10,
) -> dict[str, object]:
    """Poll approximately once per second and summarize the reported CPM values. Holds the port until done."""
    rows = []

    with connect() as counter:
        for _ in range(samples):
            start = time.monotonic()
            rows.append(_reading(counter))

            if len(rows) < samples:
                time.sleep(max(0, 1 - (time.monotonic() - start)))

    values = [row.cpm for row in rows]

    return {
        "readings": tuple(row.as_dict() for row in rows),
        "min_cpm": min(values),
        "max_cpm": max(values),
        "mean_cpm": mean(values),
    }


@mcp.tool(annotations=_READ)
def get_settings() -> dict[str, int]:
    """Read inferred GMC-800 settings. Check alarms on the physical display. Save modes 0-3 mean off, second, minute, hour."""
    with connect() as counter:
        return counter.settings()


def _powered_config(counter: Counter) -> bytes:
    """Read the configuration block, rejecting a counter that reports power off."""
    data = counter.query(b"GETCFG", 512)

    if data[0] != 0:
        raise RuntimeError("The counter reports power off. Check its display.")

    return data


def _display(counter: Counter) -> int:
    """Read IdleDisplayMode only on the firmware checked by connect."""
    return _powered_config(counter)[26]


def _describe(code: int) -> dict[str, object]:
    """Distinguish a reported mode code from visual confirmation."""
    name = _display_modes()[code] if code < len(_display_modes()) else "unknown"

    return {"mode_code": code, "inferred_mode": name, "screen_verified": False}


@mcp.tool(annotations=_READ)
def get_display_mode() -> dict[str, object]:
    """Read the inferred display tab. USB cannot show overlays or menu depth."""
    with connect() as counter:
        return _describe(_display(counter))


def _advance_display(counter: Counter, current: int) -> int:
    """Retry stale mode reads, never the key itself."""
    counter.send(b"KEY0")

    if counter.port.read(1) != b"\xaa":
        raise RuntimeError(
            "Display key unconfirmed. Read get_display_mode before retrying."
        )

    expected = (current + 1) % len(_display_modes())

    for _ in range(3):
        time.sleep(0.65)
        observed = _display(counter)

        if observed == expected:
            return observed

        if observed != current:
            break

    raise RuntimeError(
        f"Stopped at display code {observed}, expected {expected}. Check the screen."
    )


def _page_offset(page: _Page | int | None, index: int | None, code: int) -> int:
    """Measure the forward or backward move from the current mode code."""
    # Zero is a valid index and offset, so truthiness cannot replace these checks.
    if index is not None:  # colint: ignore[API-006]
        return index - code

    if isinstance(page, int):
        return page

    if page is None:  # colint: ignore[API-006]
        raise ValueError("Supply a page name, signed offset, or absolute index.")

    return _display_modes().index(page) - code


@mcp.tool(annotations=_WRITE)
def show_page(
    page: _Page | StrictInt | None = None,
    *,
    index: Annotated[int, Field(strict=True, ge=0, le=4)] | None = None,
) -> dict[str, object]:
    """Pass exactly one of page (name or signed offset) or index (absolute 0 to 4).

    page=2 moves forward two, page=-2 moves back two. Both wrap by cycling forward.
    Avoid while editing settings. Names are inferred.
    """
    # Zero is a valid index and offset, so truthiness cannot replace these checks.
    if page is None and index is None:  # colint: ignore[API-006]
        raise ValueError("Supply a page name, signed offset, or absolute index.")

    if page is not None and index is not None:  # colint: ignore[API-006]
        raise ValueError("Supply either page or index, exactly one.")

    with connect() as counter:
        code = _display(counter)

        if code >= len(_display_modes()):
            raise RuntimeError(f"Unknown display code {code}. No key sent.")

        presses = _page_offset(page, index, code) % len(_display_modes())

        for _ in range(presses):
            code = _advance_display(counter, code)

        return {**_describe(code), "presses": presses}


@mcp.tool(annotations=_WRITE)
def sync_clock() -> dict[str, str]:
    """Set the counter to the computer's local time and verify. Changes future log timestamps."""
    with connect() as counter:
        previous = _device_time(counter)
        now = datetime.now().replace(microsecond=0)

        if not 2000 <= now.year <= 2099:
            raise ValueError("Clock requires a year from 2000 to 2099")

        counter.send(
            b"SETDATETIME"
            + bytes(
                [now.year - 2000, now.month, now.day, now.hour, now.minute, now.second]
            )
        )

        if counter.port.read(1) != b"\xaa":
            raise RuntimeError(
                "Clock change unconfirmed. Check get_device_info before retrying."
            )

        actual = _device_time(counter)

        if abs((actual - datetime.now()).total_seconds()) > 2:
            raise RuntimeError(f"Clock verification failed. Counter reports {actual}")

        return {"previous": previous.isoformat(), "device_time": actual.isoformat()}


@mcp.tool(annotations=_WRITE)
def press_button(button: Button) -> dict[str, str | bool]:
    """Send one short press only when requested. Have the user check the screen first. Menu can confirm changes, including alarms or reset. Never automate sequences."""
    keys = {"back": b"KEY0", "down": b"KEY1", "up": b"KEY2", "menu": b"KEY3"}

    with connect() as counter:
        counter.send(keys[button])
        counter.port.flush()

    return {"sent": button, "screen_verified": False}


if __name__ == "__main__":
    mcp.run()
