"""Synthetic records for deterministic tests; never a live catalog claim."""

import json

import httpx

SERIES = {
    "series_id": 123,
    "title": "海辺の約束",
    "url": "https://www.mangaupdates.com/series/test",
    "description": "Two classmates meet again.",
    "type": "Manga",
    "year": "2020",
    "bayesian_rating": 8.2,
    "rating_votes": 17,
    "genres": [{"genre": "Shounen Ai"}],
    "rank": {"position": {"week": 7000}},
}
DETAIL = {
    **SERIES,
    "associated": [{"title": "A Promise by the Sea"}],
    "categories": [{"category": "Childhood Friends"}],
    "status": "2 Volumes (Complete)",
    "authors": [{"name": "Example", "author_id": 456, "type": "Artist"}],
}


def page(record=SERIES, *, total=1, number=1, per_page=25):
    return {
        "total_hits": total,
        "page": number,
        "per_page": per_page,
        "results": [{"record": record, "hit_title": record.get("title")}],
    }


def handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path.removeprefix("/v1/")
    body = json.loads(request.content) if request.content else {}
    if path == "genres":
        data = [{"genre": "Yaoi", "description": "Example genre"}, {"genre": "Shounen Ai"}]
    elif path == "series/search":
        data = page(number=body.get("page", 1), per_page=body.get("perpage", 25))
    elif path == "series/123":
        data = DETAIL
    elif path == "authors/search":
        data = page({"id": 456, "name": "Example"})
    elif path == "authors/456":
        data = {"id": 456, "name": "Example", "associated": [{"name": "別名"}]}
    elif path == "categories/search":
        data = page({"category": "Childhood Friends", "usage": 100})
    elif path == "reviews/search":
        data = page({"id": 789, "title": "Example review", "body_excerpt": "A thoughtful story."})
    elif path == "reviews/789":
        data = {"id": 789, "title": "Example review", "body": "A thoughtful story in full."}
    elif path == "releases/search":
        data = page({"id": 1, "title": "海辺の約束", "chapter": "1", "volume": "1"})
    else:
        return httpx.Response(404)
    return httpx.Response(200, json=data)
