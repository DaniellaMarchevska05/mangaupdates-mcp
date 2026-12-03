import json
import logging

import httpx
import pytest
from mcp.server.fastmcp.exceptions import ToolError
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from mangaupdates_mcp import observability as obs
from mangaupdates_mcp.client import BASE_URL
from mangaupdates_mcp.models import SearchQuery
from mangaupdates_mcp.server import execute
from mangaupdates_mcp.service import CatalogService


async def test_sensitive_payloads_never_reach_spans_logs_or_client(
    monkeypatch,
    client,
    respx_mock,
    caplog,
):
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(obs, "tracer", provider.get_tracer("test"))
    respx_mock.post(BASE_URL + "series/search").mock(
        return_value=httpx.Response(200, json={"private_marker": "PRIVATE_RESPONSE_CANARY"})
    )
    with caplog.at_level(logging.INFO), pytest.raises(ToolError) as error:
        await execute(
            "search_series",
            CatalogService(client).series(SearchQuery(search="PRIVATE_QUERY_CANARY")),
        )
    spans = exporter.get_finished_spans()
    rendered = str(error.value) + caplog.text + "".join(span.to_json() for span in spans)
    assert "PRIVATE_RESPONSE_CANARY" not in rendered
    assert "PRIVATE_QUERY_CANARY" not in rendered
    assert any(span.status.is_ok is False for span in spans)
    provider.shutdown()


def test_log_records_are_json():
    record = logging.LogRecord("test", logging.INFO, "test", 1, "event=%s", ("ok",), None)
    parsed = json.loads(obs.JSONFormatter().format(record))
    assert parsed["event"] == "event=ok"
    assert parsed["level"] == "INFO"
