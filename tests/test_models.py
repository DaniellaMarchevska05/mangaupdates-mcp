import pytest
from pydantic import ValidationError

from mangaupdates_mcp.models import SearchQuery, SeriesQuery


@pytest.mark.parametrize(
    "data",
    [
        {"search": ""},
        {"search": "   "},
        {"search": "a", "page": 0},
        {"search": "a", "per_page": 2},
        {"search": "a", "min_rating": 11},
        {"search": "a", "min_rating": float("nan")},
        {"search": "a", "min_rating": 9, "max_rating": 5},
        {"search": "a", "genres": ["Yaoi"], "exclude_genres": ["yaoi"]},
        {"search": "a", "filters": ["oneshots", "no_oneshots"]},
        {"search": "a", "status_contains": "ongoing", "per_page": 100},
        {"search": "a", "made_up_filter": True},
    ],
)
def test_invalid_search(data):
    with pytest.raises(ValidationError):
        SearchQuery(**data)


def test_unicode_and_unrestricted_discovery():
    assert SearchQuery(search="  魔道祖师  ").search == "魔道祖师"
    assert SeriesQuery().genres == []
    assert SeriesQuery().min_rating_votes is None
