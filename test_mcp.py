"""Check the tools an MCP client sees using an in-memory transport and fake USB."""

from collections.abc import AsyncIterator
from datetime import datetime
from unittest.mock import MagicMock, call

import pytest
from mcp import ClientSession
from mcp.shared.memory import create_connected_server_and_client_session
from mcp.types import TextContent

import server

pytestmark = pytest.mark.anyio
_VERSION = b"GMC-800Re2.01"
_CLOCK = bytes((26, 12, 25, 13, 30, 20, 0xAA))


@pytest.fixture
def anyio_backend() -> str:
    """Use the asyncio backend provided by Python."""
    return "asyncio"


@pytest.fixture(autouse=True)
def serial_factory(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Intercept every port open, including unexpected calls during validation."""
    factory = MagicMock()
    monkeypatch.setattr("counter.serial.Serial", factory)
    monkeypatch.setattr("counter.time.sleep", lambda seconds: None)
    monkeypatch.setenv("GMC800_PORT", "COM42")

    return factory


@pytest.fixture
def port(serial_factory: MagicMock) -> MagicMock:
    """Supply the mock returned when the serial context opens."""
    connection = MagicMock(port="COM42")
    serial_factory.return_value.__enter__.return_value = connection

    return connection


@pytest.fixture
async def client() -> AsyncIterator[ClientSession]:
    """Initialize the client against the same tools served over stdio."""
    async with create_connected_server_and_client_session(server.mcp) as session:
        yield session


async def test_tool_access(client: ClientSession, serial_factory: MagicMock) -> None:
    """Discovery advertises which tools change the device without opening USB."""
    tools = (await client.list_tools()).tools
    reads = {
        "get_display_mode",
        "get_device_info",
        "get_live_reading",
        "get_settings",
        "sample_radiation",
    }
    assert {tool.name for tool in tools} == reads | {
        "press_button",
        "sync_clock",
        "show_page",
    }

    for tool in tools:
        assert tool.annotations is not None
        assert tool.annotations.readOnlyHint is (tool.name in reads)

        if tool.name not in reads:
            assert tool.annotations.destructiveHint is True
            assert tool.annotations.idempotentHint is False

    serial_factory.assert_not_called()


@pytest.mark.parametrize(
    "tool,arguments",
    (
        ("sample_radiation", {"samples": 1}),
        ("sample_radiation", {"samples": 31}),
        ("press_button", {"button": "reset"}),
        ("press_button", {}),
        ("show_page", {}),
        ("show_page", {"index": 5}),
        ("show_page", {"index": -1}),
        ("show_page", {"index": True}),
        ("show_page", {"page": 0, "index": 0}),
        ("show_page", {"page": "+2"}),
        ("show_page", {"page": False}),
        ("show_page", {"page": 1.5}),
        ("show_page", {"page": "+"}),
        ("show_page", {"page": "reset"}),
    ),
)
async def test_invalid_input(
    client: ClientSession,
    serial_factory: MagicMock,
    tool: str,
    arguments: dict[str, object],
) -> None:
    """Reject unsupported requests before opening the device."""
    result = await client.call_tool(tool, arguments)
    assert result.isError
    serial_factory.assert_not_called()


async def test_device_info(
    client: ClientSession, port: MagicMock, serial_factory: MagicMock
) -> None:
    """Read the selected port and decode the device clock through MCP."""
    port.read.side_effect = (_VERSION, _CLOCK)
    result = await client.call_tool("get_device_info")
    assert not result.isError
    assert result.structuredContent == {
        "version": "GMC-800Re2.01",
        "device_time": "2026-12-25T13:30:20",
        "port": "COM42",
    }
    assert serial_factory.call_args.args[0] == "COM42"


async def test_sample_statistics(client: ClientSession, port: MagicMock) -> None:
    """Preserve the order and units of samples and summarize only CPM."""
    port.read.side_effect = (_VERSION, *(n.to_bytes(4, "big") for n in (21, 1, 18, 0)))
    result = await client.call_tool("sample_radiation", {"samples": 2})
    assert not result.isError
    data = result.structuredContent
    assert data is not None
    assert (data["min_cpm"], data["mean_cpm"], data["max_cpm"]) == (18, 19.5, 21)
    rows = data["readings"]
    assert tuple((row["cpm"], row["cps"]) for row in rows) == ((21, 1), (18, 0))
    assert all(datetime.fromisoformat(row["timestamp"]).tzinfo for row in rows)


async def test_settings(client: ClientSession, port: MagicMock) -> None:
    """Expose decoded settings as structured fields through the client."""
    port.read.side_effect = (_VERSION, bytes(122) + bytes((14,)) + bytes(389))
    result = await client.call_tool("get_settings")
    assert not result.isError
    assert result.structuredContent is not None
    assert result.structuredContent["voice_volume"] == 14


async def test_button(client: ClientSession, port: MagicMock) -> None:
    """Report the sent command without claiming an observed screen change."""
    port.read.return_value = _VERSION
    result = await client.call_tool("press_button", {"button": "down"})
    assert not result.isError
    assert result.structuredContent == {"sent": "down", "screen_verified": False}
    assert port.write.call_args_list == [call(b"<GETVER>>"), call(b"<KEY1>>")]


async def test_clock_missing_acknowledgement(
    client: ClientSession, port: MagicMock, serial_factory: MagicMock
) -> None:
    """Release USB after an unconfirmed write and allow the client to recover."""
    port.read.side_effect = (
        _VERSION,
        _CLOCK,
        b"",
        _VERSION,
        (25).to_bytes(4, "big"),
        bytes(4),
    )
    failed = await client.call_tool("sync_clock")
    assert failed.isError
    assert any(
        isinstance(item, TextContent) and "unconfirmed" in item.text
        for item in failed.content
    )
    assert (
        len(
            [
                frame
                for frame in port.write.call_args_list
                if frame.args[0].startswith(b"<SETDATETIME")
            ]
        )
        == 1
    )
    serial_factory.return_value.__exit__.assert_called_once()
    live = await client.call_tool("get_live_reading")
    assert not live.isError
    assert live.structuredContent is not None
    assert live.structuredContent["cpm"] == 25
    assert live.structuredContent["cps"] == 0


def _display_frame(code: int) -> bytes:
    """Build a powered-on configuration frame with one mode byte."""
    return bytes(26) + bytes((code,)) + bytes(485)


async def test_read_display(client: ClientSession, port: MagicMock) -> None:
    """Return fresh mode codes, including unrecognized firmware values."""
    port.read.side_effect = (_VERSION, _display_frame(1), _VERSION, _display_frame(255))

    for expected in ("graphic", "unknown"):
        result = await client.call_tool("get_display_mode")
        assert result.structuredContent is not None
        assert result.structuredContent["inferred_mode"] == expected

    assert port.write.call_args_list == [call(b"<GETVER>>"), call(b"<GETCFG>>")] * 2


@pytest.mark.parametrize("start", (0, 1, 2, 3, 4))
@pytest.mark.parametrize(
    "target,page",
    ((0, "dose_rate"), (1, "graphic"), (2, "dosimeter"), (3, "history"), (4, "menu")),
)
async def test_show_page(
    client: ClientSession, port: MagicMock, start: int, target: int, page: str
) -> None:
    """Visit every target from every start, including wraparound and no-op calls."""
    cycle = (0, 1, 2, 3, 4)
    remaining = cycle[start:] + cycle[:start]
    steps = remaining[1 : remaining.index(target) + 1]
    port.read.side_effect = (
        _VERSION,
        _display_frame(start),
        *(part for code in steps for part in (b"\xaa", _display_frame(code))),
    )
    result = await client.call_tool("show_page", {"page": page})
    assert result.structuredContent == {
        "inferred_mode": page,
        "mode_code": target,
        "screen_verified": False,
        "presses": len(steps),
    }
    assert port.write.call_args_list == [call(b"<GETVER>>"), call(b"<GETCFG>>")] + [
        call(b"<KEY0>>"),
        call(b"<GETCFG>>"),
    ] * len(steps)


@pytest.mark.parametrize(
    "frames,keys",
    (
        ((_display_frame(255),), 0),
        ((bytes((1,)) + bytes(511),), 0),
        ((_display_frame(0), b""), 1),
        ((_display_frame(0), b"\xaa", *(_display_frame(0),) * 3), 1),
        ((_display_frame(0), b"\xaa", _display_frame(3)), 1),
        ((_display_frame(0), b"\xaa", bytes(27)), 1),
    ),
)
async def test_stop_navigation(
    client: ClientSession, port: MagicMock, frames: tuple[bytes, ...], keys: int
) -> None:
    """Never retry an unconfirmed press or navigate through an unknown state."""
    port.read.side_effect = (_VERSION, *frames)
    result = await client.call_tool("show_page", {"page": "dosimeter"})
    assert result.isError
    assert port.read.call_count == len(frames) + 1
    assert port.write.call_args_list.count(call(b"<KEY0>>")) == keys


async def test_delayed_display(client: ClientSession, port: MagicMock) -> None:
    """An acknowledged key can take two configuration reads to become visible."""
    port.read.side_effect = (
        _VERSION,
        _display_frame(4),
        b"\xaa",
        _display_frame(4),
        _display_frame(0),
        b"\xaa",
        _display_frame(1),
        b"\xaa",
        _display_frame(2),
    )
    result = await client.call_tool("show_page", {"page": "dosimeter"})
    assert not result.isError
    assert port.write.call_args_list.count(call(b"<KEY0>>")) == 3
    assert port.write.call_args_list.count(call(b"<GETCFG>>")) == 5


@pytest.mark.parametrize(
    "arguments,start,steps",
    (
        ({"index": 0}, 4, (0,)),
        ({"index": 1}, 1, ()),
        ({"index": 2}, 1, (2,)),
        ({"index": 3}, 2, (3,)),
        ({"index": 4}, 3, (4,)),
        ({"page": -2}, 2, (3, 4, 0)),
        ({"page": -2}, 0, (1, 2, 3)),
        ({"page": -1}, 1, (2, 3, 4, 0)),
        ({"page": -5}, 4, ()),
        ({"page": -7}, 1, (2, 3, 4)),
        ({"page": 0}, 4, ()),
        ({"page": 2}, 4, (0, 1)),
        ({"page": 5}, 2, ()),
        ({"page": 2}, 1, (2, 3)),
        ({"page": 7}, 0, (1, 2)),
    ),
)
async def test_numeric_page(
    client: ClientSession,
    port: MagicMock,
    arguments: dict[str, int],
    start: int,
    steps: tuple[int, ...],
) -> None:
    """Resolve each offset from USB and check every press including wraparound."""
    port.read.side_effect = (
        _VERSION,
        _display_frame(start),
        *(item for mode in steps for item in (b"\xaa", _display_frame(mode))),
    )
    result = await client.call_tool("show_page", arguments)
    assert not result.isError, result.content
    assert result.structuredContent is not None
    assert result.structuredContent["mode_code"] == (steps[-1] if steps else start)
    assert result.structuredContent["presses"] == len(steps)
    assert port.write.call_args_list == [call(b"<GETVER>>"), call(b"<GETCFG>>")] + [
        call(b"<KEY0>>"),
        call(b"<GETCFG>>"),
    ] * len(steps)
