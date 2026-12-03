"""Allowlisted reads with bounded caching, request spacing and retry policy."""

import asyncio
import copy
import json
import math
import re
import time
from collections import OrderedDict
from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx
from opentelemetry.trace import StatusCode
from tenacity import AsyncRetrying, retry_if_exception_type, stop_after_attempt

from . import __version__
from . import observability as obs
from .config import Settings

BASE_URL = "https://api.mangaupdates.com/v1/"
READ_POSTS = {
    "series/search",
    "authors/search",
    "categories/search",
    "reviews/search",
    "releases/search",
}
READ_GET = re.compile(r"(?:genres|(?:series|authors|reviews)/[1-9][0-9]*)\Z")


class UpstreamError(Exception):
    """Safe, actionable error that may be returned to an MCP client."""


class RetryableError(UpstreamError):
    def __init__(self, message: str, retry_after: float = 0):
        super().__init__(message)
        self.retry_after = retry_after


def retry_after_seconds(value: str | None) -> float:
    if not value:
        return 0
    try:
        seconds = float(value)
        return max(0, seconds) if math.isfinite(seconds) else 0
    except ValueError:
        try:
            return max(0, (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds())
        except (ValueError, TypeError, OverflowError):
            return 0


class MangaUpdatesClient:
    def __init__(self, settings: Settings, http: httpx.AsyncClient | None = None):
        self.settings = settings
        self.http = http or httpx.AsyncClient(
            base_url=BASE_URL,
            timeout=httpx.Timeout(settings.timeout_seconds),
            follow_redirects=False,
            headers={"User-Agent": f"mangaupdates-mcp/{__version__}", "Accept": "application/json"},
        )
        self._owns_http = http is None
        self._lock = asyncio.Lock()
        self._next_request = 0.0
        self._cache: OrderedDict[str, tuple[float, Any]] = OrderedDict()

    async def close(self) -> None:
        if self._owns_http:
            await self.http.aclose()

    async def request(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        validate: Callable[[Any], Any] | None = None,
    ) -> Any:
        try:
            async with asyncio.timeout(self.settings.operation_timeout):
                return await self._request(method, path, body, validate)
        except TimeoutError as exc:
            raise UpstreamError(
                "MangaUpdates operation timed out, including queue/retry time."
            ) from exc

    async def _request(
        self,
        method: str,
        path: str,
        body: dict | None,
        validate: Callable[[Any], Any] | None,
    ) -> Any:
        if not (
            (method == "POST" and path in READ_POSTS)
            or (method == "GET" and READ_GET.fullmatch(path))
        ):
            raise ValueError("Only allowlisted read operations are permitted")
        key = json.dumps([method, path, body], sort_keys=True, ensure_ascii=False)
        route = re.sub(r"/\d+", "/{id}", path)
        # Serializing reads bounds concurrency and coalesces identical pending requests.
        async with self._lock:
            cached = self._cache.get(key)
            if cached and cached[0] > time.monotonic():
                if validate:
                    validate(cached[1])
                self._cache.move_to_end(key)
                obs.cache_events.add(1, {"result": "hit"})
                return copy.deepcopy(cached[1])
            self._cache.pop(key, None)
            obs.cache_events.add(1, {"result": "miss"})
            remaining = self._next_request - time.monotonic()
            if remaining > min(60, self.settings.operation_timeout):
                raise UpstreamError(f"MangaUpdates is cooling down; retry after {remaining:.0f}s.")
            async for attempt in AsyncRetrying(
                stop=stop_after_attempt(self.settings.retry_attempts),
                retry=retry_if_exception_type(RetryableError),
                wait=lambda state: max(
                    min(2 ** (state.attempt_number - 1), 8),
                    getattr(state.outcome.exception(), "retry_after", 0),
                ),
                before_sleep=lambda state: obs.retries.add(1, {"route": route}),
                reraise=True,
            ):
                with attempt:
                    await asyncio.sleep(max(0, self._next_request - time.monotonic()))
                    self._next_request = time.monotonic() + self.settings.request_interval
                    data = await self._fetch(method, path, body, route)
            if validate:
                validate(data)
            self._cache[key] = (time.monotonic() + self.settings.cache_ttl, data)
            while len(self._cache) > self.settings.cache_entries:
                self._cache.popitem(last=False)
                obs.cache_events.add(1, {"result": "eviction"})
            return copy.deepcopy(data)

    async def _fetch(self, method: str, path: str, body: dict | None, route: str) -> Any:
        start = time.monotonic()
        with obs.tracer.start_as_current_span(
            "mangaupdates.request",
            record_exception=False,
            set_status_on_exception=False,
        ) as span:
            span.set_attribute("http.route", route)
            try:
                obs.requests.add(1, {"route": route})
                async with self.http.stream(method, path, json=body) as response:
                    status = response.status_code
                    span.set_attribute("http.response.status_code", status)
                    if status == 429 or status in {500, 502, 503, 504}:
                        delay = retry_after_seconds(response.headers.get("Retry-After"))
                        self._next_request = max(self._next_request, time.monotonic() + delay)
                        if delay > 60:
                            raise UpstreamError(
                                f"MangaUpdates is busy (HTTP {status}); retry after {delay:.0f}s."
                            )
                        raise RetryableError(
                            f"MangaUpdates temporarily unavailable (HTTP {status}).", delay
                        )
                    if status == 404:
                        raise UpstreamError("MangaUpdates record not found (HTTP 404).")
                    if status >= 300:
                        raise UpstreamError(f"MangaUpdates rejected the request (HTTP {status}).")
                    content = bytearray()
                    async for chunk in response.aiter_bytes():
                        content.extend(chunk)
                        if len(content) > self.settings.max_response_bytes:
                            raise UpstreamError(
                                "MangaUpdates response exceeded the configured size limit."
                            )
                    try:
                        data = json.loads(content)
                    except (ValueError, UnicodeDecodeError) as exc:
                        raise UpstreamError("MangaUpdates returned invalid JSON.") from exc
                    if not isinstance(data, (dict, list)):
                        raise UpstreamError("MangaUpdates returned an unexpected response shape.")
                    if isinstance(data, dict) and data.get("status") in {"error", "exception"}:
                        raise UpstreamError(
                            "MangaUpdates reported an API error; check input parameters."
                        )
                    return data
            except httpx.TransportError as exc:
                span.set_status(StatusCode.ERROR, "transport_error")
                obs.errors.add(1, {"kind": "transport"})
                raise RetryableError("Could not reach MangaUpdates; retry later.") from exc
            except UpstreamError:
                span.set_status(StatusCode.ERROR, "upstream_error")
                obs.errors.add(1, {"kind": "upstream"})
                raise
            finally:
                elapsed = time.monotonic() - start
                obs.latency.record(elapsed, {"route": route})
                obs.logger.info("upstream_request route=%s duration_s=%.3f", route, elapsed)
