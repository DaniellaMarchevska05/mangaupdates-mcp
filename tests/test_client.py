import asyncio
import json
import time
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest

from mangaupdates_mcp.client import BASE_URL, UpstreamError, retry_after_seconds


@pytest.mark.parametrize(
    "method,path",
    [
        ("DELETE", "series/1"),
        ("POST", "series"),
        ("GET", "https://evil.test"),
        ("GET", "series/../account"),
        ("GET", "series/1?x=y"),
        ("GET", "series/0"),
    ],
)
async def test_read_only_allowlist(client, method, path):
    with pytest.raises(ValueError):
        await client.request(method, path)


async def test_cache_copy_singleflight_expiry_and_eviction(client, respx_mock):
    route = respx_mock.post(BASE_URL + "series/search").mock(
        return_value=httpx.Response(200, json={"results": []})
    )
    a, b = await asyncio.gather(
        *[client.request("POST", "series/search", {"search": "a"}) for _ in range(2)]
    )
    a["results"].append(1)
    assert b == {"results": []}
    assert route.call_count == 1
    key = next(iter(client._cache))
    client._cache[key] = (0, b)
    await client.request("POST", "series/search", {"search": "a"})
    assert route.call_count == 2
    client.settings.cache_entries = 1
    await client.request("POST", "series/search", {"search": "b"})
    assert len(client._cache) == 1
    assert json.loads(next(iter(client._cache)))[2]["search"] == "b"


async def test_spacing(client, respx_mock):
    times = []

    def respond(request):
        times.append(time.monotonic())
        return httpx.Response(200, json=[])

    respx_mock.get(BASE_URL + "genres").mock(side_effect=respond)
    await client.request("GET", "genres")
    client._cache.clear()
    await client.request("GET", "genres")
    assert times[1] - times[0] >= 0.24


@pytest.mark.parametrize("status", [429, 500, 502, 503, 504])
async def test_retry_transient(client, respx_mock, status):
    route = respx_mock.get(BASE_URL + "genres").mock(
        side_effect=[
            httpx.Response(status, headers={"Retry-After": "0"}),
            httpx.Response(200, json=[]),
        ]
    )
    assert await client.request("GET", "genres") == []
    assert route.call_count == 2


async def test_retry_transport_and_exhaustion(client, respx_mock):
    route = respx_mock.get(BASE_URL + "genres").mock(side_effect=httpx.ReadTimeout("sensitive"))
    with pytest.raises(UpstreamError, match="Could not reach"):
        await client.request("GET", "genres")
    assert route.call_count == 2
    assert not client._cache


@pytest.mark.parametrize(
    "response,match",
    [
        (httpx.Response(404), "not found"),
        (httpx.Response(400), "HTTP 400"),
        (httpx.Response(401), "HTTP 401"),
        (httpx.Response(302), "HTTP 302"),
        (httpx.Response(200, text="not json"), "invalid JSON"),
        (httpx.Response(200, content=b"null"), "unexpected response"),
        (httpx.Response(200, json={"status": "exception", "reason": "private"}), "API error"),
        (httpx.Response(429, headers={"Retry-After": "3600"}), "3600s"),
    ],
)
async def test_permanent_errors_not_retried_or_cached(client, respx_mock, response, match):
    route = respx_mock.get(BASE_URL + "genres").mock(return_value=response)
    with pytest.raises(UpstreamError, match=match):
        await client.request("GET", "genres")
    assert route.call_count == 1
    assert not client._cache


async def test_response_limit(client, respx_mock):
    client.settings.max_response_bytes = 1024
    respx_mock.get(BASE_URL + "genres").mock(return_value=httpx.Response(200, text="x" * 1025))
    with pytest.raises(UpstreamError, match="size limit"):
        await client.request("GET", "genres")


def test_retry_after_parsing():
    assert retry_after_seconds("3") == 3
    assert retry_after_seconds("invalid") == 0
    assert retry_after_seconds("-1") == 0
    assert retry_after_seconds("inf") == 0
    assert retry_after_seconds("nan") == 0
    value = format_datetime(datetime.now(UTC) + timedelta(seconds=30))
    assert 28 <= retry_after_seconds(value) <= 30


async def test_cancellation_releases_lock(client, respx_mock):
    started = asyncio.Event()

    async def respond(request):
        started.set()
        await asyncio.Event().wait()

    route = respx_mock.get(BASE_URL + "genres").mock(side_effect=respond)
    task = asyncio.create_task(client.request("GET", "genres"))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    route.mock(return_value=httpx.Response(200, json=[]))
    assert await client.request("GET", "genres") == []


async def test_long_cooldown_fails_fast_but_serves_cache(client, respx_mock):
    respx_mock.get(BASE_URL + "genres").mock(return_value=httpx.Response(200, json=[]))
    await client.request("GET", "genres")
    route = respx_mock.get(BASE_URL + "series/123").mock(
        return_value=httpx.Response(429, headers={"Retry-After": "3600"})
    )
    with pytest.raises(UpstreamError, match="3600s"):
        await client.request("GET", "series/123")
    with pytest.raises(UpstreamError, match="cooling down"):
        async with asyncio.timeout(0.1):
            await client.request("GET", "series/123")
    assert await client.request("GET", "genres") == []
    assert route.call_count == 1


async def test_queue_has_total_deadline(client):
    client.settings.operation_timeout = 0.02
    async with client._lock:
        with pytest.raises(UpstreamError, match="including queue"):
            await client.request("GET", "genres")
