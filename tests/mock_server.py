"""Subprocess fixture: real MCP transports with an in-process fake upstream."""

import sys

import httpx

from mangaupdates_mcp.client import BASE_URL, MangaUpdatesClient
from mangaupdates_mcp.config import Settings
from mangaupdates_mcp.observability import configure
from mangaupdates_mcp.server import create_server
from tests.fixtures import handler

if __name__ == "__main__":
    configure("WARNING", False)
    config = Settings(request_interval=0.25)
    http = httpx.AsyncClient(base_url=BASE_URL, transport=httpx.MockTransport(handler))
    client = MangaUpdatesClient(config, http)
    create_server(config, client).run(transport=sys.argv[1])
