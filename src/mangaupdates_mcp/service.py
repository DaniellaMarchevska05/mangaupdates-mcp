"""Transport-independent catalog operations, suitable for direct async integration."""

from typing import TypeVar

from pydantic import BaseModel, TypeAdapter, ValidationError

from .client import MangaUpdatesClient, UpstreamError
from .models import (
    Category,
    CategoryQuery,
    Creator,
    CreatorQuery,
    Detail,
    Genre,
    GenreList,
    ResultPage,
    Review,
    Series,
    SeriesQuery,
    UpstreamPage,
)

T = TypeVar("T", bound=BaseModel)


def parse(model: type[T], data: object) -> T:
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        raise UpstreamError("MangaUpdates response did not match the expected schema.") from exc


class CatalogService:
    def __init__(self, client: MangaUpdatesClient):
        self.client = client

    async def detail(self, entity: str, record_id: int, model: type[T]) -> Detail[T]:
        data = await self.client.request(
            "GET", f"{entity}/{record_id}", validate=lambda data: parse(model, data)
        )
        return Detail[model](record=parse(model, data))

    async def page(self, entity: str, body: dict, model: type[T]) -> ResultPage[T]:
        data = await self.client.request(
            "POST",
            f"{entity}/search",
            body,
            validate=lambda data: parse(UpstreamPage[model], data),
        )
        upstream = parse(UpstreamPage[model], data)
        return ResultPage[model](
            results=upstream.results,
            upstream_total_hits=upstream.total_hits,
            page=upstream.page,
            per_page=upstream.per_page,
            next_page=upstream.page + 1
            if upstream.page * upstream.per_page < upstream.total_hits
            else None,
            scanned_count=len(upstream.results),
            returned_count=len(upstream.results),
            native_filters=body,
        )

    async def series(self, query: SeriesQuery) -> ResultPage[Series]:
        body = {
            "stype": query.search_type,
            "page": query.page,
            "perpage": query.per_page,
            "orderby": query.order_by,
            "include_rank_metadata": True,
        }
        if query.search:
            body["search"] = query.search
        for name, value in {
            "genre": query.genres,
            "exclude_genre": query.exclude_genres,
            "category": query.categories,
            "type": query.publication_types,
            "filters": query.filters,
            "year": query.year,
            "licensed": ("yes" if query.licensed else "no") if query.licensed is not None else None,
        }.items():
            if value is not None and value != []:
                body[name] = value
        result = await self.page("series", body, Series)
        local_names = [
            "min_rating",
            "max_rating",
            "min_rating_votes",
            "max_rating_votes",
            "min_weekly_rank",
            "max_weekly_rank",
            "status_contains",
        ]
        result.server_side_filters = {
            name: getattr(query, name) for name in local_names if getattr(query, name) is not None
        }
        kept = []
        for hit in result.results:
            record = hit.record
            weekly_rank = record.rank.position.week if record.rank else None
            checks = [
                (record.bayesian_rating, query.min_rating, query.max_rating),
                (record.rating_votes, query.min_rating_votes, query.max_rating_votes),
                (
                    weekly_rank if weekly_rank and weekly_rank > 0 else None,
                    query.min_weekly_rank,
                    query.max_weekly_rank,
                ),
            ]
            if any(
                (low is not None or high is not None)
                and (
                    value is None
                    or (low is not None and value < low)
                    or (high is not None and value > high)
                )
                for value, low, high in checks
            ):
                continue
            if query.status_contains:
                detail = await self.detail("series", record.series_id, Series)
                if query.status_contains.casefold() not in (detail.record.status or "").casefold():
                    continue
                hit = hit.model_copy(update={"record": detail.record})
            kept.append(hit)
        result.results = kept
        result.returned_count = len(kept)
        if result.server_side_filters:
            result.warnings.append(
                "Server-side filters apply only to this upstream page. upstream_total_hits is "
                "the unfiltered count; follow next_page even when results is empty. Missing "
                "values fail active numeric filters. Rank 0 is treated as unknown."
            )
        return result

    async def categories(self, query: CategoryQuery) -> ResultPage[Category]:
        return await self.page(
            "categories",
            {
                "search": query.search,
                "page": query.page,
                "perpage": query.per_page,
                "orderby": query.order_by,
            },
            Category,
        )

    async def creators(self, query: CreatorQuery) -> ResultPage[Creator]:
        return await self.page(
            "authors",
            {
                "search": query.search,
                "page": query.page,
                "perpage": query.per_page,
                "orderby": query.order_by,
                "genre": query.genres,
            },
            Creator,
        )

    async def genres(self) -> GenreList:
        try:
            data = await self.client.request(
                "GET", "genres", validate=TypeAdapter(list[Genre]).validate_python
            )
            return GenreList(genres=TypeAdapter(list[Genre]).validate_python(data))
        except ValidationError as exc:
            raise UpstreamError("MangaUpdates returned an invalid genre list.") from exc

    async def reviews(self, series_id: int, page: int, per_page: int) -> ResultPage[Review]:
        return await self.page(
            "reviews",
            {
                "series_id": series_id,
                "page": page,
                "perpage": per_page,
            },
            Review,
        )
