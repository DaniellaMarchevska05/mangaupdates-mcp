import asyncio
import os
import socket
import sys
import time
from contextlib import asynccontextmanager
from itertools import count

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.memory import create_connected_server_and_client_session

from mangaupdates_mcp.client import BASE_URL, MangaUpdatesClient
from mangaupdates_mcp.server import create_server
from tests.fixtures import handler

CALLS = [
    ("search_series", {"request": {"search": "海辺"}}),
    ("discover_series", {"request": {"genres": ["Shounen Ai"], "max_rating_votes": 20}}),
    ("get_series", {"series_id": 123}),
    ("list_genres", {}),
    ("search_categories", {"request": {"search": "Childhood"}}),
    ("search_creators", {"request": {"search": "Example"}}),
    ("get_creator", {"creator_id": 456}),
    ("get_reviews", {"series_id": 123}),
    ("get_review", {"review_id": 789}),
    ("get_series_releases", {"series_id": 123}),
    ("search_releases", {"search": "海辺"}),
]


async def exercise(session):
    tools = (await session.list_tools()).tools
    assert {t.name for t in tools} == {name for name, _ in CALLS}
    for tool in tools:
        assert tool.annotations.readOnlyHint
        assert not tool.annotations.destructiveHint
        assert tool.outputSchema
    for name, args in CALLS:
        result = await session.call_tool(name, args)
        assert not result.isError, (name, result)
        assert "MangaUpdates" in result.structuredContent["attribution"]
    invalid = await session.call_tool("get_series", {"series_id": -1})
    assert invalid.isError
    absent = await session.call_tool("get_series", {"series_id": 999})
    assert absent.isError
    assert "not found" in absent.content[0].text


async def test_memory_protocol(settings):
    async with httpx.AsyncClient(base_url=BASE_URL, transport=httpx.MockTransport(handler)) as http:
        server = create_server(settings, MangaUpdatesClient(settings, http))
        async with create_connected_server_and_client_session(server) as session:
            await exercise(session)


async def test_stdio_protocol():
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "tests.mock_server", "stdio"]
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            await exercise(session)


@asynccontextmanager
async def http_server():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "tests.mock_server",
        "streamable-http",
        env={**os.environ, "MU_PORT": str(port)},
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}/mcp"
    try:
        async with httpx.AsyncClient() as http:
            for _ in range(100):
                if process.returncode is not None:
                    raise RuntimeError("MCP subprocess exited before startup")
                try:
                    await http.get(url)
                    break
                except httpx.ConnectError:
                    await asyncio.sleep(0.1)
            else:
                raise TimeoutError("MCP HTTP startup timeout")
        yield url
    finally:
        if process.returncode is None:
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), 5)
            except TimeoutError:
                process.kill()
                await process.wait()


async def test_streamable_http_protocol_and_rebinding_protection():
    async with http_server() as url:
        async with streamable_http_client(url) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                await exercise(session)
        async with httpx.AsyncClient() as http:
            response = await http.post(url, headers={"Host": "evil.example"}, json={})
            assert response.status_code == 421
            response = await http.post(url, headers={"Origin": "https://evil.example"}, json={})
            assert response.status_code == 403


async def test_production_http_lifecycle_shares_cache_and_limiter(monkeypatch, settings):
    """Use production construction, not the pre-created client used by transport fixtures."""
    import mangaupdates_mcp.server as module

    created, closed, starts = [], [], []

    def upstream_handler(request):
        starts.append(time.monotonic())
        return handler(request)

    class TrackedClient(MangaUpdatesClient):
        def __init__(self, config):
            http = httpx.AsyncClient(
                base_url=BASE_URL, transport=httpx.MockTransport(upstream_handler)
            )
            super().__init__(config, http)
            self._owns_http = True
            created.append(self)

        async def close(self):
            closed.append(self)
            await super().close()

    monkeypatch.setattr(module, "MangaUpdatesClient", TrackedClient)
    server = module.create_server(settings)
    app = server.streamable_http_app()
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://localhost",
            headers={"Accept": "application/json, text/event-stream"},
        ) as http:

            async def call(name, args):
                response = await http.post(
                    "/mcp",
                    json={
                        "jsonrpc": "2.0",
                        "id": next(ids),
                        "method": "tools/call",
                        "params": {"name": name, "arguments": args},
                    },
                )
                assert response.status_code == 200
                assert not response.json()["result"]["isError"]

            await initialize_http(http)
            ids = count(10)
            await call("list_genres", {})
            await asyncio.gather(call("list_genres", {}), call("get_series", {"series_id": 123}))
            assert len(created) == 1
            assert len(starts) == 2
            assert starts[1] - starts[0] >= 0.24
            assert not closed
    assert closed == created
    assert created[0].http.is_closed


async def initialize_http(http):
    response = await http.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "1"},
            },
        },
    )
    assert response.status_code == 200
    http.headers["mcp-session-id"] = response.headers["mcp-session-id"]
    http.headers["mcp-protocol-version"] = response.json()["result"]["protocolVersion"]
    response = await http.post(
        "/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}
    )
    assert response.status_code == 202


async def test_http_protocol_cancellation_stops_detail_scan(settings):
    started, cancelled = asyncio.Event(), asyncio.Event()
    detail_calls = []

    async def blocked_handler(request):
        if request.url.path.startswith("/v1/series/") and request.method == "GET":
            detail_calls.append(request.url.path)
            started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                cancelled.set()
                raise
        return handler(request)

    async with httpx.AsyncClient(
        base_url=BASE_URL, transport=httpx.MockTransport(blocked_handler)
    ) as upstream:
        client = MangaUpdatesClient(settings, upstream)
        app = create_server(settings, client).streamable_http_app()
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://localhost:8000",
                headers={"Accept": "application/json, text/event-stream"},
            ) as http:
                await initialize_http(http)
                pending = asyncio.create_task(
                    http.post(
                        "/mcp",
                        json={
                            "jsonrpc": "2.0",
                            "id": 22,
                            "method": "tools/call",
                            "params": {
                                "name": "discover_series",
                                "arguments": {"request": {"status_contains": "complete"}},
                            },
                        },
                    )
                )
                try:
                    await asyncio.wait_for(started.wait(), 2)
                    response = await http.post(
                        "/mcp",
                        json={
                            "jsonrpc": "2.0",
                            "method": "notifications/cancelled",
                            "params": {"requestId": 22, "reason": "test cancellation"},
                        },
                    )
                    assert response.status_code == 202
                    await asyncio.wait_for(cancelled.wait(), 2)
                    assert len(detail_calls) == 1
                    assert not client._lock.locked()
                    response = await http.post(
                        "/mcp",
                        json={
                            "jsonrpc": "2.0",
                            "id": 23,
                            "method": "tools/call",
                            "params": {"name": "list_genres", "arguments": {}},
                        },
                    )
                    assert not response.json()["result"]["isError"]
                finally:
                    pending.cancel()
                    await asyncio.gather(pending, return_exceptions=True)
