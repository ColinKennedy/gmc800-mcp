"""Check a connected counter over stdio."""

import asyncio
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def _main() -> None:
    """Exercise only the read tools over stdio with a connected counter."""
    config = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("server.py").resolve())],
    )

    async with stdio_client(config) as streams, ClientSession(*streams) as client:
        await client.initialize()
        print([t.name for t in (await client.list_tools()).tools])

        for name in [
            "get_device_info",
            "get_live_reading",
            "get_settings",
            "get_display_mode",
            "sample_radiation",
        ]:
            result = await client.call_tool(
                name, {"samples": 3} if name == "sample_radiation" else {}
            )

            if result.isError or not result.structuredContent:
                raise RuntimeError(result.content)

            print(name, result.structuredContent)


if __name__ == "__main__":
    asyncio.run(_main())
