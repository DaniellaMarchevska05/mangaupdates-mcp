# Architecture

```text
MCP client (stdio or Streamable HTTP)
  -> CatalogMCP tools: input schemas, annotations, metrics, safe errors
  -> CatalogService: API mapping, typed responses, page-local filters
  -> MangaUpdatesClient: read allowlist, shared cache, limiter, retries, timeout
  -> https://api.mangaupdates.com/v1/
```

`models.py` defines strict input models and forward-compatible response models. Inputs reject unknown
fields and conflicting constraints. Core response fields are validated; unknown metadata is retained.
Nullable upstream collection fields normalize to empty lists, because observed records violate the
OpenAPI array declarations. Neither review text nor descriptions are interpreted as instructions.

`service.py` is an ordinary asynchronous Python API. Future LangGraph nodes can call
`CatalogService.series(SeriesQuery(...))` or adapt its typed outputs without depending on MCP,
an LLM, or a graph framework here. Native request fields are explicitly mapped and returned with each
page. Local filters consume exactly one upstream page and preserve upstream pagination. Status text
filtering performs bounded sequential detail reads. There is no hidden catalog index or background job.

`client.py` fixes the upstream host and allowlists each read route. Even POST is restricted to public
search operations. HTTP redirects are not followed. Each process has one HTTPX connection pool and
serialization lock, enforcing spacing for cache misses and retry attempts. Concurrent identical
requests share the first cached result. TTL/LRU bounds entry count; response size is capped while
streaming decompressed bytes. Callers receive copies so filtering cannot mutate cached values.
Schema-invalid/error responses are not admitted to cache. Network-phase timeouts plus an overall
operation deadline bound queuing and retries; cancellation releases the lock. Cooldown state survives
failed requests so retries by other tools cannot bypass upstream Retry-After. Cache hits remain usable
during a long cooldown.

The server uses the official MCP SDK **1.x** (`mcp.server.fastmcp.FastMCP`), locked to the resolved
version in uv.lock; current upstream main also documents a different v2 API. The version bound avoids
accidental migration. The SDK handles protocol negotiation, tool schemas, validation and transports.
`CatalogMCP` owns the upstream client at application scope. HTTP uses SDK sessions so cancellation
notifications can reach active requests; each session lifespan yields the same shared service.
The outer ASGI application lifespan closes the client at shutdown; stdio closes it when its transport
stops. Injected clients remain owned
by their callers. A server instance is intended for one transport/application lifetime.

Telemetry uses OpenTelemetry counters/histograms and spans at tool and upstream boundaries. Metrics:

- `mu.tool.calls`, `mu.tool.duration`: tool execution count and latency.
- `mu.upstream.requests`, `mu.upstream.duration`: outbound attempts and network latency.
- `mu.upstream.retries`, `mu.errors`: retries and categorized failures.
- `mu.cache.events`: hit/miss/eviction counts.

Attributes contain bounded tool names and route templates, never query text or full response bodies.
Logs are JSON on stderr; stdout belongs to MCP. OTLP export is opt-in and shuts down with the CLI.
No collector, database, Redis, or external infrastructure is required.

HTTP defaults to loopback with DNS rebinding protection. It is not a public authenticated service.
Deployments needing remote access must add authentication/TLS at a gateway and preserve a permitted
upstream Host header. One worker is the default architecture; distributed limiting is intentionally
left to a deployment that actually requires it. Cached data and rate budgets are not cross-process.
