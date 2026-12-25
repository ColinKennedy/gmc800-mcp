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
    reads = {"get_device_info", "get_live_reading", "get_settings", "sample_radiation"}
    assert {tool.name for tool in tools} == reads | {"press_button", "sync_clock"}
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
