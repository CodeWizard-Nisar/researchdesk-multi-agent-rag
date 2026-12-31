from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient

from halvora_api.api import create_app
from halvora_api.config import Settings
from halvora_api.data import HalvoraData, load_data
from halvora_api.mcp_server import create_mcp_server

AS_OF = date(2026, 12, 31)


@pytest.fixture(scope="session")
def data() -> HalvoraData:
    return load_data(Settings().company_json, AS_OF)


@pytest.fixture(scope="session")
def api(data):
    return create_app(data)


@pytest.fixture
def client(api) -> TestClient:
    return TestClient(api)


@pytest.fixture(scope="session")
def mcp(api):
    """The MCP server, calling the API in-process instead of over the network."""

    def make() -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=api), base_url="http://internal-api")

    return create_mcp_server(make)
