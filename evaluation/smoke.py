"""Opt-in end-to-end live API smoke test through official MCP clients on both transports."""

import asyncio
import json
import os
import socket
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client


async def call(session, results, name, arguments):
    response = await session.call_tool(name, arguments)
    if response.isError:
        raise RuntimeError(f"{name}: {response.content}")
    data = response.structuredContent
    assert data and "MangaUpdates" in data["attribution"]
    results.append({"tool": name, "success": True, "returned_count": data.get("returned_count")})
    return data


async def smoke() -> dict:
    results = []
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "mangaupdates_mcp.server"],
        env={**os.environ, "MU_LOG_LEVEL": "WARNING", "MU_REQUEST_INTERVAL": "1.5"},
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            assert len((await session.list_tools()).tools) == 11
            data = await call(session, results, "search_series", {"request": {"search": "ナルト"}})
            series_id = data["results"][0]["record"]["series_id"]
            assert series_id == 17360452316
            await call(
                session,
                results,
                "discover_series",
                {"request": {"genres": ["Yaoi"], "publication_types": ["Manhwa"], "min_rating": 7}},
            )
            await call(session, results, "get_series", {"series_id": series_id})
            await call(session, results, "list_genres", {})
            await call(
                session, results, "search_categories", {"request": {"search": "Childhood Friends"}}
            )
            creators = await call(
                session, results, "search_creators", {"request": {"search": "Kishimoto"}}
            )
            creator_id = creators["results"][0]["record"]["id"]
            await call(session, results, "get_creator", {"creator_id": creator_id})
            reviews = await call(session, results, "get_reviews", {"series_id": series_id})
            review_id = reviews["results"][0]["record"]["id"]
            await call(session, results, "get_review", {"review_id": review_id})
            releases = await call(session, results, "get_series_releases", {"series_id": series_id})
            assert all(
                hit["metadata"]["series"]["series_id"] == series_id for hit in releases["results"]
            )
            await call(session, results, "search_releases", {"search": "Naruto"})
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "mangaupdates_mcp.server",
        "--transport",
        "streamable-http",
        env={**os.environ, "MU_HOST": "127.0.0.1", "MU_PORT": str(port), "MU_LOG_LEVEL": "WARNING"},
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    http_results = []
    url = f"http://127.0.0.1:{port}/mcp"
    try:
        async with httpx.AsyncClient() as http:
            for _ in range(100):
                if process.returncode is not None:
                    raise RuntimeError("Live server exited before startup")
                try:
                    await http.get(url)
                    break
                except httpx.ConnectError:
                    await asyncio.sleep(0.1)
            else:
                raise TimeoutError("Live server did not start")
        async with streamable_http_client(url) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                assert len((await session.list_tools()).tools) == 11
                await call(
                    session, http_results, "search_series", {"request": {"search": "Naruto"}}
                )
    finally:
        if process.returncode is None:
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), 5)
            except TimeoutError:
                process.kill()
                await process.wait()
    return {
        "checked_at": datetime.now(UTC).isoformat(),
        "client": "official MCP Python SDK ClientSession",
        "upstream": "https://api.mangaupdates.com/v1/",
        "attribution": "Data provided by MangaUpdates. https://www.mangaupdates.com/",
        "stdio": results,
        "streamable_http": http_results,
        "limitations": (
            "Live smoke exercises every tool over stdio and one live search over HTTP. "
            "Offline protocol tests exercise every tool over both transports. "
            "No GUI clients or Inspector were manually tested."
        ),
    }


if __name__ == "__main__":
    report = asyncio.run(smoke())
    Path("evaluation/protocol-smoke.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"Live MCP smoke passed: {len(report['stdio'])} stdio tools, HTTP search.")
