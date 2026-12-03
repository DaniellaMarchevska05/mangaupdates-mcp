import json

import httpx
import pytest

from mangaupdates_mcp.client import BASE_URL, UpstreamError
from mangaupdates_mcp.models import SearchQuery, SeriesQuery
from mangaupdates_mcp.service import CatalogService
from tests.fixtures import DETAIL, SERIES, page


async def test_combined_native_and_local_filters(client, respx_mock):
    records = [
        SERIES,
        {**SERIES, "series_id": 124, "bayesian_rating": 5},
        {**SERIES, "series_id": 125, "rating_votes": None},
    ]
    payload = {**page(total=30), "results": [{"record": r} for r in records]}
    route = respx_mock.post(BASE_URL + "series/search").mock(
        return_value=httpx.Response(200, json=payload)
    )
    result = await CatalogService(client).series(
        SeriesQuery(
            genres=["Shounen Ai"],
            exclude_genres=["Horror"],
            categories=["Childhood Friends"],
            publication_types=["Manga"],
            filters=["completed"],
            licensed=False,
            min_rating=7,
            max_rating_votes=20,
            min_weekly_rank=1000,
        )
    )
    body = json.loads(route.calls[0].request.content)
    assert body["genre"] == ["Shounen Ai"]
    assert body["exclude_genre"] == ["Horror"]
    assert body["category"] == ["Childhood Friends"]
    assert body["type"] == ["Manga"]
    assert body["licensed"] == "no"
    assert "min_rating" not in body
    assert result.returned_count == 1
    assert result.scanned_count == 3
    assert result.upstream_total_hits == 30
    assert result.next_page == 2
    assert result.server_side_filters["max_rating_votes"] == 20
    assert result.warnings


async def test_empty_filtered_page_keeps_pagination(client, respx_mock):
    respx_mock.post(BASE_URL + "series/search").mock(
        return_value=httpx.Response(200, json=page(total=101))
    )
    result = await CatalogService(client).series(SeriesQuery(min_rating=10))
    assert result.results == []
    assert result.next_page == 2


async def test_status_filter_uses_details_and_preserves_alias(client, respx_mock):
    respx_mock.post(BASE_URL + "series/search").mock(return_value=httpx.Response(200, json=page()))
    respx_mock.get(BASE_URL + "series/123").mock(return_value=httpx.Response(200, json=DETAIL))
    result = await CatalogService(client).series(
        SearchQuery(search="海辺", status_contains="complete")
    )
    assert result.results[0].record.associated[0].title == "A Promise by the Sea"
    assert result.results[0].hit_title == SERIES["title"]


async def test_schema_drift_is_an_error(client, respx_mock):
    respx_mock.post(BASE_URL + "series/search").mock(
        return_value=httpx.Response(200, json={"unexpected": []})
    )
    with pytest.raises(UpstreamError, match="schema"):
        await CatalogService(client).series(SeriesQuery())
    assert not client._cache


async def test_discovery_omits_empty_search_and_accepts_unknown_genres(client, respx_mock):
    route = respx_mock.post(BASE_URL + "series/search").mock(
        return_value=httpx.Response(200, json=page({**SERIES, "genres": None}))
    )
    result = await CatalogService(client).series(SeriesQuery())
    assert "search" not in json.loads(route.calls[0].request.content)
    assert result.results[0].record.genres == []
