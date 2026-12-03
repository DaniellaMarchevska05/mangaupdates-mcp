# mangaupdates-mcp

Read-only manga, manhwa, and manhua discovery through the official MangaUpdates API.
Built with Python, the official MCP SDK's FastMCP, HTTPX, and Pydantic. No LLM dependency,
scraping, user account, or write operations.

**Data provided by [MangaUpdates](https://www.mangaupdates.com/).** Keep that attribution when
displaying or reusing results. The MIT license covers this server's code, not catalog content.

## Install and run

Requires [uv](https://docs.astral.sh/uv/) and Python 3.11+. uv can install Python for you.
The package is distributed through this repository; it is not published to PyPI.

```sh
git clone https://github.com/DaniellaMarchevska05/mangaupdates-mcp.git
cd mangaupdates-mcp
uv sync --frozen
uv run mangaupdates-mcp                          # stdio, for an MCP client
uv run mangaupdates-mcp --transport streamable-http  # http://127.0.0.1:8000/mcp
```

stdio waits for MCP messages; it is not an interactive terminal application. Logs go to stderr.
Use the [actual SDK client example](examples/client.py) in a second terminal:

```sh
uv run python examples/client.py
# Or, with the HTTP server running:
uv run python examples/client.py --http http://127.0.0.1:8000/mcp
```

For a GUI client, use [Claude Desktop JSON](examples/claude-desktop.json),
[VS Code MCP JSON](examples/vscode-mcp.json), or [Codex TOML](examples/codex-config.toml).
Replace the checkout path with an absolute path. If your GUI cannot find `uv`, put its absolute
executable path in `command`. These examples start stdio; HTTP-capable clients can instead connect
to the `/mcp` URL. The examples follow each client's configuration format; GUI setup itself has
not been manually exercised in this project.

## Tools

All eleven tools declare read-only/idempotent MCP annotations and return typed structured output
with attribution. Use numeric API IDs from results, not legacy IDs or website slugs.

| Tool | Purpose |
| --- | --- |
| `search_series` | Primary/alternative/Unicode title search or lexical plot-description search |
| `discover_series` | Combined native and explicitly labeled page-local filters; empty query allowed |
| `get_series` | Detailed metadata, alternate titles, genres, categories, credits, status, related titles |
| `list_genres` | Canonical genres and descriptions, including Yaoi and Shounen Ai |
| `search_categories` | Find trope/category names by text and usage |
| `search_creators` | Search the shared author/artist directory, including aliases |
| `get_creator` | Author/artist profile and aliases |
| `get_reviews` | Paginated public review excerpts for a series |
| `get_review` | Full public review |
| `get_series_releases` | Release announcements for an exact series ID |
| `search_releases` | Release announcements matching title text |

See [tool semantics and examples](docs/tools.md) for precise arguments and limitations.

```json
{
  "name": "discover_series",
  "arguments": {
    "request": {
      "genres": ["Yaoi"],
      "publication_types": ["Manhwa"],
      "categories": ["Childhood Friends"],
      "max_rating_votes": 100,
      "order_by": "title",
      "page": 1,
      "per_page": 25
    }
  }
}
```

There is no popularity floor, language restriction, or automatic genre exclusion. BL is not one
universal API flag: use the appropriate canonical genre/category. Yaoi and Shounen Ai are distinct
genres; including both requests their intersection. Call separately and deduplicate by `series_id`
when you want their union. Categories can express more specific tropes. No relevance, sensitivity,
or content-policy classification is inferred by this server.

## Filtering and pagination

**Native upstream:** text search, genre inclusion/exclusion, categories, publication types,
completion/release filters, year, licensing, sorting, and pagination. Genres/categories combine
with AND in verified probes; a leading `-` excludes a category natively.

**Server-side, this page only:** rating bounds, vote-count bounds, weekly-rank bounds, and literal
case-insensitive `status_contains`. Status filtering fetches at most 25 detail records. A larger
positive rank means less popular; rank zero/unknown fails an active rank filter. Missing numeric
metadata fails the corresponding active filter.

Responses expose `native_filters`, `server_side_filters`, `scanned_count`, `returned_count`,
`upstream_total_hits`, and `next_page`. **An empty filtered page is not the end:** follow `next_page`.
The upstream total is before local filtering. The server never silently scans the full catalog.
The input page sizes 25/50/100 are a conservative server choice; some API endpoints normalize them.
Returned `page` and `per_page` are always upstream values.

`status` is free text about publication in the country of origin. Detail `completed` means
**completely scanlated**, not publication-completed. Search `filters: ["completed"]` and
`filters: ["scanlated"]` are distinct native filters. Description search is lexical, not semantic.

## Configuration and observability

See [.env.example](.env.example). Export variables or put them in the MCP client's `env` block;
the server does not automatically read a `.env` file.

| Variable | Default | Meaning |
| --- | --- | --- |
| `MU_REQUEST_INTERVAL` | `1` | Minimum seconds between upstream request starts, per process |
| `MU_TIMEOUT_SECONDS` | `20` | HTTPX timeout for network phases |
| `MU_OPERATION_TIMEOUT` | `60` | Total budget per upstream operation, including queue and retries |
| `MU_RETRY_ATTEMPTS` | `3` | Maximum attempts for transport errors, 429, and transient 5xx |
| `MU_CACHE_TTL` | `300` | In-memory response lifetime in seconds |
| `MU_CACHE_ENTRIES` | `256` | Maximum LRU entries |
| `MU_MAX_RESPONSE_BYTES` | `8000000` | Maximum decompressed upstream response size |
| `MU_HOST` / `MU_PORT` | `127.0.0.1` / `8000` | Streamable HTTP bind address |
| `MU_TELEMETRY_ENABLED` | `false` | Enable OTLP HTTP traces and metrics |
| `MU_LOG_LEVEL` | `INFO` | Structured JSON logging level |

One client, limiter, and cache are shared across tools and HTTP requests. Retries honor
`Retry-After`, with capped exponential backoff; long cooldowns return an actionable error.
There is **no published numeric API quota** in the verified policy. The one-second interval is
this server's conservative default, not an official allowance. Use one worker; multiple processes
do not share a limiter. Cache is process-local and disappears on restart.

Telemetry is off by default. Set `MU_TELEMETRY_ENABLED=true` and standard
`OTEL_EXPORTER_OTLP_ENDPOINT`/OTLP HTTP exporter variables to export tool timings, upstream latency,
request/error/retry counters, and cache hits/misses/evictions. No collector is required to run the
server. Logs and attributes omit user query text. See [architecture](docs/architecture.md).

## Docker

```sh
docker build -t mangaupdates-mcp .
docker run --rm -p 127.0.0.1:8000:8000 mangaupdates-mcp
# stdio: omit -t, which would interfere with protocol framing
docker run --rm -i mangaupdates-mcp --transport stdio
```

The container runs as a non-root user. HTTP checks Host/Origin but does not implement authentication.
Keep it on loopback or behind an authenticated TLS gateway. See [security guidance](SECURITY.md).

## Tests and catalog evaluation

```sh
uv run ruff check .
uv run ruff format --check .
uv run pytest --cov=mangaupdates_mcp --cov-report=term-missing
uv build
# Opt-in live traffic, bounded and spaced:
uv run python -m evaluation.run
uv run python -m evaluation.smoke
```

Normal tests require no network: respx tests cover errors, retries, rate limiting, cache behavior,
and filtering; official SDK clients exercise every tool over stdio and Streamable HTTP. A production
HTTP lifecycle regression verifies sharing and shutdown without the injected-client shortcut.
GitHub Actions runs tests on Python 3.11–3.13 and builds/initializes the Docker server.

[The evaluation sample](evaluation/catalog.json) includes 19 queries across Manga, Manhwa, and
Manhua, with popular, lesser-known, BL, and Japanese/Chinese/Russian alias cases. The
[latest measured report](evaluation/latest.json) records top-1 accuracy, recall@10, reciprocal rank,
sample coverage@25, and combined-filter precision. It is an editorial sample, not a population
benchmark; coverage does not claim that absent titles are missing from the catalog. BL/lesser-known
labels are editorial. Errors remain in the denominator, and empty filter results are unscored.

## API policy and limitations

See [verified API research](docs/api-research.md), [request schema snapshot](docs/api-contract.json),
and the [official documentation](https://mangaupdates.apidocumentation.com/). The policy requires
MangaUpdates attribution, request spacing and caching. It prohibits deceptive/fraudulent or illegal
use, spam, and database damage; availability and data accuracy are not guaranteed. Never use this
server to evade API restrictions. No bulk catalog export, chapter scraping, or authentication
endpoints are exposed.

Upstream ranking, tokenization, data completeness, deep-pagination limits, and some Boolean edge
cases are not fully documented. Categories are broad search results, not exact lookup. Creator
search has no separate artist-role filter; roles are available in series credits. API recommendation
fields are passed through as data; this server does not generate recommendations. Deterministic
means no LLM/random ranking: results can still change with upstream data and cache expiry.

The independent implementation review is recorded in [docs/review.md](docs/review.md).
Contributions are welcome via feature branches and reviewed PRs; see [CONTRIBUTING.md](CONTRIBUTING.md).
