import httpx
import pytest

from mangaupdates_mcp.client import BASE_URL, MangaUpdatesClient
from mangaupdates_mcp.config import Settings


@pytest.fixture
def settings():
    return Settings(request_interval=0.25, retry_attempts=2)


@pytest.fixture
async def client(settings):
    async with httpx.AsyncClient(base_url=BASE_URL) as http:
        yield MangaUpdatesClient(settings, http=http)
