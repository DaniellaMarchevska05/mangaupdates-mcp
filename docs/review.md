# Independent security and correctness review

**Final verdict, 2026-12-03: APPROVED. No remaining actionable blockers in the reviewed implementation.** All seven original findings are resolved. This review covers the working implementation identified by the lead as commit `605622b`, plus its tests, evaluation, packaging, CI, and documentation. The reviewer did not implement the fixes or change branch state, implementation, tests, or GitHub. Only this review document was modified during the review.

The lead will commit this report separately and rerun checks on the final head. Approval applies to the reviewed implementation; subsequent implementation changes require a focused recheck.

## Resolution and verification

| Finding | Original severity | Final status and evidence |
| --- | --- | --- |
| R1: HTTP client lifetime bypasses cache/limiter | High | **Resolved.** `src/mangaupdates_mcp/server.py:68` owns one client at application scope; session lifespans share its service. Production-path regression covers throttling/cache/shutdown. An additional independent two-session probe used distinct session IDs and concurrent identical reads: one client, one upstream request, exactly one close. |
| R2: long Retry-After blocks later reads | Medium | **Resolved.** `src/mangaupdates_mcp/client.py:43` rejects non-finite delays; `:104` serves cached data before cooldown checks; `:82` bounds queue/retry/network work with an operation deadline. Follow-up cooldown/cache and queued-timeout regressions pass. |
| R3: empty search breaks discovery | High | **Resolved.** `src/mangaupdates_mcp/service.py:72` omits empty search; `src/mangaupdates_mcp/models.py:14` and `:74` cap text at 400 characters. Regression checks the outgoing body; the rerun live filter checks succeeded. |
| R4: null genres reject an entire valid page | High | **Resolved.** `src/mangaupdates_mcp/models.py:179` normalizes nullable collections. Independent mixed-page check retained both records and normalized null genres. The live evaluation now reports zero schema errors. |
| R5: malformed schemas enter cache | Medium | **Resolved.** Validation runs before cache admission in `src/mangaupdates_mcp/client.py:132`; service requests supply validators at `src/mangaupdates_mcp/service.py:38` and `:44`. Independent bad-then-good probe verified an empty cache after failure and successful recovery on the second upstream response. |
| R6: HTTP cancellation cannot reach active work | Medium | **Resolved.** `src/mangaupdates_mcp/server.py:122` uses stateful SDK sessions. `tests/test_protocol.py` sends an actual HTTP cancellation notification during a detail scan, observes upstream cancellation and limiter release, then successfully calls another tool. Session count and idle lifetime are bounded. |
| R7: telemetry exports raw validation payloads | Medium | **Resolved.** Tool/upstream spans disable automatic exception recording at `src/mangaupdates_mcp/server.py:51` and `src/mangaupdates_mcp/client.py:142`, with sanitized error statuses. `tests/test_observability.py:18` checks response/query canaries across exported spans, logs, and client errors. |

Independent final checks:

- `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider`: **53 passed in 18.18s**, including actual SDK clients over stdio/HTTP and the new regressions. The initial 44 passing tests did not catch the original findings; the final coverage addresses their demonstrated causes.
- `.venv/bin/ruff check --no-cache .`: passed. `.venv/bin/ruff format --check --no-cache .`: 28 files already formatted.
- Supplemental in-memory probes confirmed sharing across two HTTP sessions, malformed-schema recovery, null-collection handling, and normalized pagination: requested size 25, returned page 2/size 40/total 81 correctly produced next page 3.
- API mappings agree with the extracted official schema and documented probes: creator aliases use `associated[].name`; releases use stringified IDs with series mode; public reviews need no credentials. The conservative 25/50/100 input whitelist is intentional and upstream pagination metadata remains authoritative.
- Three minimal, spaced live API requests during initial review confirmed R3/R4. Final benchmark and smoke evidence below were inspected and recomputed where possible; the reviewer did not repeat the full live run.

## Evaluation fairness

The saved `evaluation/latest.json` totals independently recompute from its rows: **19 queries, 0 errors, 18/19 top-one, 19/19 top-ten, and 32/32 sampled filter checks**. Scoring requires the expected publication type and a normalized exact title, or a separately specified ID. Errors remain in the denominator; partial-title matches are rejected. The rank-nine `19 Tian` case is preserved rather than hidden. Empty filter results are unscored. No scoring inflation or remaining blocker was identified.

These are query-weighted results from a small editorial sample, not population-level accuracy or full-catalog recall. Four queries concern Naruto, including all three non-Latin alias probes; thus 19 queries represent 16 distinct target works. “Lesser-known” and BL labels are editorial, and the sample does not establish parity across languages, popularity levels, or publication types. Category precision checks only three records; filter checks measure returned-result precision, not recall. The documented limitations are appropriate. Broader claims would require a larger, independently selected evaluation set.

The inspected `evaluation/protocol-smoke.json` records all eleven tools succeeding against the real API over stdio, and one real search over HTTP. Its limitation text correctly distinguishes this from offline tests exercising every tool over both transports. The lead also reports a separate description-search probe yielding 25/25 descriptions containing `ninja`; that additional result was not independently rerun.

## Packaging, CI, and documentation

The existing wheel was inspected without rebuilding or modifying it. All seven packaged Python modules matched current source byte-for-byte; the console entry point, MIT license, Python requirement, and runtime dependencies were present. Importing directly from the wheel and constructing the server exposed all eleven tools without contacting upstream. The source archive includes evaluation material and no `.env` secrets, virtual environment, or Git internals; `.env.example` is an intentional reference file.

The dependency floor now requires MCP 1.30 and declares Starlette directly. Docker uses a non-editable install, a non-root runtime user, and the documented loopback-only host port mapping. CI actions are pinned, permissions are read-only, tests cover Python 3.11–3.13, and the Docker job performs an MCP initialization without upstream traffic. README, tool reference, architecture, and security guidance accurately distinguish publication/scanlation status, native/page-local filters, public/local HTTP safety, process-local limits, and optional telemetry.

Docker is unavailable in the review environment, so the reviewer did not execute the image locally. The lead reports **green Docker build/initialization and Python 3.11/3.12/3.13 jobs for `605622b`** in [CI run 47207101551](https://github.com/DaniellaMarchevska05/mangaupdates-mcp/actions/runs/47207101551). That CI status is lead-supplied evidence, not an independently queried GitHub result. Final-head CI remains required after committing this report.

## Resolved findings: original reproductions

The following preserves the original findings and evidence for auditability. Locations in these historical descriptions refer to the pre-fix snapshot; current resolution locations are in the table above. None remains open.

### R1 — High, resolved: stateless HTTP creates a new upstream client per request, bypassing process-wide throttling and caching

**Locations:** `src/mangaupdates_mcp/server.py:66`–73 and `:88`; masking fixtures at `tests/mock_server.py:16`–18 and `tests/test_protocol.py:50`–54.

With `stateless_http=True`, installed MCP SDK 1.30.0 runs a fresh low-level server/lifespan for every HTTP request. The production lifespan constructs `MangaUpdatesClient(config)` each time. Therefore each call has a separate lock, request-spacing deadline, retry cooldown, and cache. Sequential repeats miss the cache; concurrent HTTP calls can flood upstream despite the configured interval. This also violates the API's caching/spacing policy in normal production usage. The tests inject a pre-created client, so their lifecycle differs from production.

**Reproduced:** instantiate `create_server(Settings(request_interval=1))` without an injected client, replace only the upstream client constructor's HTTP transport with `httpx.MockTransport`, and send four `tools/call` requests through `httpx.ASGITransport` inside the app lifespan. All four succeeded; four clients were constructed and four upstream requests ran. Successive request starts were approximately 0.0267s, 0.0262s, and **0.0001s** apart. Repeated `list_genres` calls were not cached.

**Fix:** own the upstream client at the HTTP application's lifespan/process scope and close it once at application shutdown. Ensure every request's catalog service shares that client. Add a regression using the production construction path (no pre-created client), with repeated and concurrent requests; assert shared caching, global spacing, and exactly-once cleanup.

### R2 — Medium, resolved: a long Retry-After blocks subsequent reads under the global lock

**Locations:** `src/mangaupdates_mcp/client.py:41`–50, `:80`, `:99`, and `:117`–123. Existing single-request coverage: `tests/test_client.py:93`–101.

The first 429/503 with `Retry-After: 3600` sets `_next_request` one hour ahead, then returns an actionable error because the delay exceeds 60 seconds. But the next uncached request acquires the shared lock and sleeps until that deadline. All following reads—including cache hits queued behind it—then wait too. The HTTPX timeout does not cover this sleep. `Retry-After: inf` is also accepted by `float()` and poisons the deadline indefinitely.

**Reproduced:** fake upstream returns 429/3600 followed by success. First call fails promptly; `_next_request - monotonic()` is 3600. The second call remains pending until externally cancelled and never reaches upstream. `retry_after_seconds("inf")` returns infinity.

**Fix:** preserve the upstream cooldown but fail new calls promptly with remaining retry time when waiting would exceed an explicit budget; do not hold the serialization lock for a multi-minute cooldown. Reject non-finite Retry-After values. Consider a total operation/queue deadline in addition to socket timeouts. Test follow-up reads, cache hits, cancellation during cooldown, and non-finite values.

### R3 — High, resolved: every filter-only discovery sends an invalid empty search string

**Locations:** `src/mangaupdates_mcp/service.py:58`–65; `src/mangaupdates_mcp/models.py:67`; advertised behavior at `src/mangaupdates_mcp/server.py:112`–119. Mocks at `tests/fixtures.py:42`–43 accept invalid upstream bodies.

`SeriesQuery` defaults `search` to `""`, and `series()` always includes it in the upstream body. MangaUpdates requires a supplied search string to contain 1–400 characters; filter-only discovery must omit the property. Thus ordinary `discover_series` requests fail HTTP 400, including all three filter checks in the initial `evaluation/latest.json`.

**Live reproduction:** `{ "search": "", "stype": "title", "page": 1, "perpage": 25, "orderby": "score", "include_rank_metadata": true, "genre": ["Action", "Romance"], "exclude_genre": ["Comedy"] }` returns HTTP 400, with a field-validation error requiring search length 1–400. Changing `orderby` to `title` still fails. Earlier research's successful filter-only probes omitted `search`. The same evidence also shows the local maximum of 500 permits series queries the API rejects.

**Fix:** omit empty search values, and align series search length validation with the observed 400-character API limit. Add request-body assertions for unfiltered discovery and combined native filters; the mock must reject a present empty search. Keep a small opt-in live contract check.

### R4 — High, resolved: valid null genres make an entire search page unusable

**Location:** `src/mangaupdates_mcp/models.py:163`; page-wide validation at `src/mangaupdates_mcp/service.py:43`.

`Series.genres` allows a missing field via `default_factory`, but rejects an explicitly null field. Live MangaUpdates responses contain `genres: null` for uncategorized records. One such record invalidates the entire page, even if the wanted title is otherwise returned correctly. The initial evaluation contains six schema failures out of 19 searches; those six failures should not be characterized as search misses without identifying this adapter defect.

**Live reproduction:** search `Haru no Noroi` with the production body (`stype: title`, `page: 1`, `perpage: 25`, `orderby: score`, `include_rank_metadata: true`) returns HTTP 200. Validation fails at `results[10].record.genres`, error `list_type`, input `None`.

**Fix:** normalize verified nullable collection fields appropriately before validation (e.g. unknown/missing genres to an empty list when that is the intended public contract). Audit other optional upstream collections against actual responses rather than assuming a default handles null. Add a mixed-page regression containing both a valid expected record and an unrelated null-genres record, then rerun the live evaluation.

### R5 — Medium, resolved: invalid schemas are cached before domain validation

**Locations:** `src/mangaupdates_mcp/client.py:102`; `src/mangaupdates_mcp/service.py:38`–43 and `:155`–159.

The client caches any object/list before the service validates its shape. A temporary HTTP 200 malformed response is retained for the full cache TTL (default five minutes), causing subsequent calls to repeat an error even after upstream recovers. This compounds R4 and contradicts a blanket claim that errors are not cached.

**Reproduced:** fake upstream returns `{"unexpected": []}` once, then a valid series page. Two identical service calls both fail schema validation; there is only one upstream request and one retained cache entry.

**Fix:** cache only successfully validated domain payloads, or explicitly invalidate the associated entry on schema failure. Test bad-then-good responses for both pages and detail/list endpoints. Do not retry malformed schemas blindly within one call.

### R6 — Medium, resolved: HTTP cancellation notifications do not cancel active work

**Location:** `src/mangaupdates_mcp/server.py:88`–89; coverage gap at `tests/test_client.py:119`–133 and `tests/test_protocol.py:105`–115.

Each stateless HTTP request has its own SDK session. A `notifications/cancelled` POST is handled in a new session and cannot locate the original tool request. Directly cancelling a Python client task, as the existing unit test does, does not verify MCP cancellation. Abandoned status-filter calls can continue making up to 25 detail reads; after R1 is fixed they can continue occupying the shared limiter.

**Reproduced:** hold a `list_genres` tool's upstream request on an event, POST a valid cancellation notification for its JSON-RPC ID to the same app, and wait. The notification receives 202; the original work remains pending, sees no cancellation, and completes normally when released. This is a lifecycle limitation, not an assertion that cancellation is guaranteed by every MCP transport.

**Fix:** choose transport/session handling that can route cancellations to active requests, or explicitly document the limitation and enforce a bounded total execution budget. Add a protocol-level cancellation regression, including stopping later detail requests and releasing the limiter. Merely sharing the HTTP upstream client does not resolve session-local cancellation routing.

### R7 — Medium, resolved: enabled telemetry exports raw validation payloads via chained exceptions

**Locations:** `src/mangaupdates_mcp/server.py:49`–54; `src/mangaupdates_mcp/client.py:110`; exception chaining at `src/mangaupdates_mcp/service.py:29`–30. Related privacy statement: `SECURITY.md:12`.

OpenTelemetry's default span context manager records exception tracebacks. Although MCP receives a sanitized `ToolError`, the traceback includes its chained Pydantic `ValidationError`, whose text contains rejected upstream field values. These values can include titles/search-related data or raw upstream content. Excluding query attributes alone does not make exported errors payload-free. This occurs only with telemetry enabled; no external exporter was used in the review.

**Reproduced:** use `InMemorySpanExporter` and return `{"private_marker": "REVIEW_PRIVATE_CANARY"}` from a fake upstream. The public error remains generic, but `tool.search_series`'s exported `exception.stacktrace` contains the canary. The requested query was not observed in this particular payload; the demonstrated leak is raw rejected response content.

**Fix:** disable automatic exception recording for these spans and record sanitized classifications/statuses explicitly, or otherwise remove causal raw validation/transport details from exported events. Add a canary test covering logs, span events, and client-visible errors.

## Scope limits

This approval is for the documented local/controlled deployment, not an unauthenticated public service. Cache bounds are by entries and per-response size, not a measured aggregate Python heap budget; the operation deadline is per upstream operation, not an entire multi-detail tool call. Upstream schema/ranking/deep-pagination behavior can change. No load testing, full-catalog audit, GUI-client exercise, or independent Docker execution was performed. These limits are not unresolved release blockers for the documented scope.
