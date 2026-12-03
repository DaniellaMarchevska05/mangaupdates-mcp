"""JSON stderr logs and optional OTLP traces/metrics; never log query text."""

import json
import logging
import sys
from datetime import UTC, datetime

from opentelemetry import metrics, trace

tracer = trace.get_tracer("mangaupdates_mcp")
meter = metrics.get_meter("mangaupdates_mcp")
requests = meter.create_counter("mu.upstream.requests")
errors = meter.create_counter("mu.errors")
retries = meter.create_counter("mu.upstream.retries")
cache_events = meter.create_counter("mu.cache.events")
latency = meter.create_histogram("mu.upstream.duration", unit="s")
tool_latency = meter.create_histogram("mu.tool.duration", unit="s")
tool_calls = meter.create_counter("mu.tool.calls")
logger = logging.getLogger("mangaupdates_mcp")


class JSONFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return json.dumps(
            {
                "timestamp": datetime.now(UTC).isoformat(),
                "level": record.levelname,
                "logger": record.name,
                "event": record.getMessage(),
            }
        )


def configure(level: str, enabled: bool) -> list:
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JSONFormatter())
    logging.basicConfig(level=level, handlers=[handler], force=True)
    # HTTPX INFO logs include URLs; our own metrics use route templates only.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    if not enabled:
        return []
    from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    resource = Resource.create({"service.name": "mangaupdates-mcp"})
    traces = TracerProvider(resource=resource)
    traces.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    metric_provider = MeterProvider(
        resource=resource,
        metric_readers=[PeriodicExportingMetricReader(OTLPMetricExporter())],
    )
    trace.set_tracer_provider(traces)
    metrics.set_meter_provider(metric_provider)
    return [traces, metric_provider]
