"""Actual SDK client: uv run python examples/client.py [--http URL]."""

import argparse
import asyncio
import json

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client


async def run(url: str | None):
    transport = (
        streamable_http_client(url)
        if url
        else stdio_client(
            StdioServerParameters(command="uv", args=["run", "--frozen", "mangaupdates-mcp"])
        )
    )
    async with transport as streams:
        async with ClientSession(streams[0], streams[1]) as session:
            await session.initialize()
            result = await session.call_tool("search_series", {"request": {"search": "ナルト"}})
            if result.isError:
                raise RuntimeError(result.content)
            print(json.dumps(result.structuredContent, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--http")
    asyncio.run(run(parser.parse_args().http))
