"""Validated tool inputs and forward-compatible typed API responses."""

from typing import Annotated, Generic, Literal, TypeVar

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]
Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
PositiveID = Annotated[int, Field(gt=0, strict=True)]
PageNumber = Annotated[int, Field(ge=1, le=10000, strict=True)]
PageSize = Literal[25, 50, 100]
PublicationType = Literal[
    "Artbook",
    "Doujinshi",
    "Drama CD",
    "Filipino",
    "Indonesian",
    "Manga",
    "Manhwa",
    "Manhua",
    "Novel",
    "OEL",
    "Thai",
    "Vietnamese",
    "Malaysian",
    "Nordic",
    "French",
    "Spanish",
]
Sort = Literal[
    "score",
    "title",
    "rank",
    "rating",
    "year",
    "date_added",
    "week_pos",
    "month1_pos",
    "month3_pos",
    "month6_pos",
    "year_pos",
    "list_reading",
    "list_wish",
    "list_complete",
    "list_unfinished",
]
NativeFilter = Literal[
    "scanlated",
    "completed",
    "oneshots",
    "no_oneshots",
    "some_releases",
    "no_releases",
]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Pagination(Input):
    page: PageNumber = 1
    per_page: PageSize = 25


class SeriesQuery(Pagination):
    search: Annotated[str, StringConstraints(strip_whitespace=True, max_length=400)] = ""
    search_type: Literal["title", "description"] = "title"
    genres: list[Tag] = Field(default_factory=list, max_length=20)
    exclude_genres: list[Tag] = Field(default_factory=list, max_length=20)
    categories: list[Tag] = Field(default_factory=list, max_length=20)
    publication_types: list[PublicationType] = Field(default_factory=list, max_length=16)
    filters: list[NativeFilter] = Field(default_factory=list, max_length=6)
    licensed: bool | None = None
    year: Annotated[str, StringConstraints(pattern=r"^[0-9]{4}$")] | None = None
    order_by: Sort = "score"
    min_rating: float | None = Field(default=None, ge=0, le=10, allow_inf_nan=False)
    max_rating: float | None = Field(default=None, ge=0, le=10, allow_inf_nan=False)
    min_rating_votes: int | None = Field(default=None, ge=0)
    max_rating_votes: int | None = Field(default=None, ge=0)
    min_weekly_rank: int | None = Field(default=None, ge=1)
    max_weekly_rank: int | None = Field(default=None, ge=1)
    status_contains: Text | None = None

    @model_validator(mode="after")
    def consistent(self) -> "SeriesQuery":
        for lower, upper in [
            (self.min_rating, self.max_rating),
            (self.min_rating_votes, self.max_rating_votes),
            (self.min_weekly_rank, self.max_weekly_rank),
        ]:
            if lower is not None and upper is not None and lower > upper:
                raise ValueError("Minimum cannot exceed maximum")
        if {s.casefold() for s in self.genres} & {s.casefold() for s in self.exclude_genres}:
            raise ValueError("A genre cannot be both included and excluded")
        for a, b in [("oneshots", "no_oneshots"), ("some_releases", "no_releases")]:
            if a in self.filters and b in self.filters:
                raise ValueError(f"Conflicting filters: {a} and {b}")
        if self.status_contains and self.per_page != 25:
            raise ValueError("status_contains requires per_page=25 to bound detail requests")
        return self


class SearchQuery(SeriesQuery):
    search: Text


class CategoryQuery(Pagination):
    search: Text
    order_by: Literal["category", "agree", "disagree", "usage"] = "usage"


class CreatorQuery(Pagination):
    search: Text
    genres: list[Tag] = Field(default_factory=list, max_length=20)
    order_by: Literal["name", "series", "score"] = "score"


class UpstreamModel(BaseModel):
    model_config = ConfigDict(extra="allow")


class Genre(UpstreamModel):
    genre: str


class Category(UpstreamModel):
    category: str
    usage: int | None = None


class AssociatedTitle(UpstreamModel):
    title: str


class Credit(UpstreamModel):
    name: str
    author_id: int
    type: str


class RankPosition(UpstreamModel):
    week: int | None = None
    month: int | None = None
    three_months: int | None = None
    six_months: int | None = None
    year: int | None = None


class Rank(UpstreamModel):
    position: RankPosition = Field(default_factory=RankPosition)


class Series(UpstreamModel):
    series_id: int
    title: str
    url: str
    description: str | None = None
    type: str | None = None
    year: str | None = None
    bayesian_rating: float | None = None
    rating_votes: int | None = None
    genres: list[Genre] = Field(default_factory=list)
    associated: list[AssociatedTitle] = Field(default_factory=list)
    categories: list[Category] = Field(default_factory=list)
    authors: list[Credit] = Field(default_factory=list)
    status: str | None = None
    completed: bool | None = None
    licensed: bool | None = None
    rank: Rank | None = None

    @field_validator("genres", "associated", "categories", "authors", mode="before")
    @classmethod
    def nullable_collections(cls, value):
        # Live records with missing metadata use null despite the OpenAPI array types.
        return [] if value is None else value


class CreatorAlias(UpstreamModel):
    name: str


class Creator(UpstreamModel):
    id: int
    name: str
    url: str | None = None
    associated: list[CreatorAlias] = Field(default_factory=list)

    @field_validator("associated", mode="before")
    @classmethod
    def nullable_aliases(cls, value):
        return [] if value is None else value


class Review(UpstreamModel):
    id: int
    title: str
    body_excerpt: str | None = None
    body: str | None = None


class Release(UpstreamModel):
    id: int
    title: str
    volume: str | None = None
    chapter: str | None = None
    release_date: str | None = None


T = TypeVar("T")


class Hit(UpstreamModel, Generic[T]):
    record: T
    hit_title: str | None = None


class UpstreamPage(UpstreamModel, Generic[T]):
    total_hits: int = Field(ge=0)
    page: int = Field(ge=1)
    per_page: int = Field(ge=1)
    results: list[Hit[T]]


class Attribution(BaseModel):
    attribution: str = "Data provided by MangaUpdates. https://www.mangaupdates.com/"


class ResultPage(Attribution, Generic[T]):
    results: list[Hit[T]]
    upstream_total_hits: int
    page: int
    per_page: int
    next_page: int | None
    scanned_count: int
    returned_count: int
    native_filters: dict
    server_side_filters: dict = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class Detail(Attribution, Generic[T]):
    record: T


class GenreList(Attribution):
    genres: list[Genre]
