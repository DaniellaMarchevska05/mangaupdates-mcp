"""Run a bounded live benchmark: uv run python -m evaluation.run --output evaluation/latest.json."""

import argparse
import asyncio
import json
import unicodedata
from datetime import UTC, datetime
from pathlib import Path

from mangaupdates_mcp.client import MangaUpdatesClient, UpstreamError
from mangaupdates_mcp.config import Settings
from mangaupdates_mcp.models import SearchQuery, Series, SeriesQuery
from mangaupdates_mcp.service import CatalogService


def normalize(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKC", value).casefold() if c.isalnum())


def match_rank(case: dict, records: list[Series]) -> int | None:
    expected = {normalize(name) for name in case["expected_titles"]}
    for rank, record in enumerate(records, 1):
        if record.type != case["type"]:
            continue
        if case.get("expected_id"):
            matches = record.series_id == case["expected_id"]
        else:
            matches = normalize(record.title) in expected
        if matches:
            return rank
    return None


def summarize(rows: list[dict]) -> dict:
    n = len(rows)
    return {
        "queries": n,
        "errors": sum("error" in r for r in rows),
        "top1_accuracy": sum(r.get("rank") == 1 for r in rows) / n if n else None,
        "recall_at_10": sum(0 < (r.get("rank") or 999) <= 10 for r in rows) / n if n else None,
        "sample_coverage_at_25": sum(r.get("rank") is not None for r in rows) / n if n else None,
        "mean_reciprocal_rank": sum(1 / r["rank"] for r in rows if r.get("rank")) / n
        if n
        else None,
    }


async def evaluate() -> dict:
    cases = json.loads(Path(__file__).with_name("catalog.json").read_text())["cases"]
    client = MangaUpdatesClient(Settings(request_interval=1.5))
    service = CatalogService(client)
    rows = []
    filters = []
    try:
        for case in cases:
            row = {
                "key": case["key"],
                "query": case["query"],
                "type": case["type"],
                "stratum": case["stratum"],
                "bl": case["bl"],
            }
            try:
                result = await service.series(SearchQuery(search=case["query"]))
                records = [hit.record for hit in result.results]
                rank = match_rank(case, records)
                row.update(
                    rank=rank,
                    candidates=len(records),
                    matched_id=records[rank - 1].series_id if rank else None,
                    top_title=records[0].title if records else None,
                )
            except UpstreamError as exc:
                row.update(rank=None, error=str(exc))
            rows.append(row)
        queries = [
            SeriesQuery(genres=["Yaoi"], publication_types=["Manhwa"], min_rating=7),
            SeriesQuery(genres=["Action", "Romance"], exclude_genres=["Comedy"]),
            SeriesQuery(categories=["Strong Female Lead", "-Reincarnation"]),
        ]
        for query in queries:
            check = {"query": query.model_dump(exclude_defaults=True), "checked": 0, "passed": 0}
            try:
                result = await service.series(query)
                # Categories require detail calls; bound evaluation to three detail records.
                candidates = result.results[:3] if query.categories else result.results
                for hit in candidates:
                    record = hit.record
                    genre_names = {g.genre for g in record.genres}
                    passed = all(g in genre_names for g in query.genres)
                    passed &= not any(g in genre_names for g in query.exclude_genres)
                    passed &= not query.publication_types or record.type in query.publication_types
                    if query.min_rating is not None:
                        passed &= (
                            record.bayesian_rating is not None
                            and record.bayesian_rating >= query.min_rating
                        )
                    if query.categories:
                        detail = await service.detail("series", record.series_id, Series)
                        names = {c.category for c in detail.record.categories}
                        passed &= all(
                            c in names if not c.startswith("-") else c[1:] not in names
                            for c in query.categories
                        )
                    check["checked"] += 1
                    check["passed"] += int(passed)
                check["accuracy"] = check["passed"] / check["checked"] if check["checked"] else None
            except UpstreamError as exc:
                check["error"] = str(exc)
            filters.append(check)
    finally:
        await client.close()
    return {
        "evaluated_at": datetime.now(UTC).isoformat(),
        "source": "https://api.mangaupdates.com/v1/",
        "attribution": "Data provided by MangaUpdates. https://www.mangaupdates.com/",
        "limitations": (
            "Small editorial sample; coverage means finding expected title/type among first 25 "
            "hits, not full-catalog recall. Errors count as misses. Aliases use independently "
            "verified Naruto ID. Filter results measure precision only, not recall; empty "
            "results are unscored. No semantic search evaluation."
        ),
        "overall": summarize(rows),
        "by_stratum": {
            key: summarize([r for r in rows if r["stratum"] == key])
            for key in sorted({r["stratum"] for r in rows})
        },
        "bl": summarize([r for r in rows if r["bl"]]),
        "cases": rows,
        "filter_checks": filters,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("evaluation/latest.json"))
    args = parser.parse_args()
    report = asyncio.run(evaluate())
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report["overall"], indent=2))


if __name__ == "__main__":
    main()
