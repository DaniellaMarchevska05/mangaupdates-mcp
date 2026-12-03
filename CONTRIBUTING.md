# Contributing

Use Python 3.11 or newer and uv. Fork the repository, create a feature branch, and open a PR.
Implementation changes must not be pushed directly to main.

```sh
uv sync --frozen
uv run ruff check .
uv run ruff format --check .
uv run pytest --cov=mangaupdates_mcp --cov-report=term-missing
uv build
```

Normal tests use synthetic responses and never contact MangaUpdates. Live checks are opt-in;
keep them small, sequential and cached. Never load-test the upstream or scrape its catalog.
Verify new capabilities in official documentation and with a minimal read-only probe; update
the research notes and tool documentation. Preserve Unicode, attribution, read-only behavior,
and the distinction between native and page-local filters. Add regression tests for meaningful
behavior changes. Do not add recommendation LLMs, credentials, or write endpoints.

Keep transport code separate from catalog operations. A reviewer should inspect the implementation
and CI must pass before merge. The initial independent agent review is recorded in docs/review.md.
