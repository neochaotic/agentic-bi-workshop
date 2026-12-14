import pytest
from fastapi.testclient import TestClient

from mirante.app import create_app
from mirante.mcp_server import build_mcp


@pytest.fixture
def client(catalog):
    with TestClient(create_app(catalog, None, web_dir=None), base_url="http://localhost:8080") as c:
        yield c


def test_chart_query(client):
    r = client.post("/api/dashboards/sales/charts/revenue_by_category", json={"filters": {"year": ["2025"]}})
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["rows"]) == 8 and body["columns"][0] == "category" and body["sql"]


@pytest.mark.parametrize(
    "path,body,code",
    [
        ("/api/dashboards/nope/charts/x", {}, 404),
        ("/api/dashboards/sales/charts/nope", {}, 404),
        ("/api/dashboards/sales/charts/headline", {"sql": "DROP"}, 422),
        ("/api/dashboards/sales/charts/headline", {"filters": {"planet": ["x"]}}, 400),
        ("/api/ask", {"question": "hi"}, 503),
    ],
)
def test_bad_requests(client, path, body, code):
    assert client.post(path, json=body).status_code == code


def test_dimension_values(client):
    assert "Brasil" in client.get("/api/dimensions/country/values").json()


def test_mcp_endpoint_is_mounted(client):
    r = client.post(
        "/mcp/",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        headers={"Accept": "application/json, text/event-stream"},
    )
    assert r.status_code in (200, 400, 406), r.text  # served by MCP, not a 404


async def test_mcp_tools_use_the_catalog(catalog):
    server = build_mcp(catalog)
    assert {t.name for t in await server.list_tools()} == {"list_metrics", "query_metrics"}
    res = await server.call_tool(
        "query_metrics", {"metrics": ["revenue"], "dimensions": ["country"], "limit": 3}
    )
    assert "u.country AS country" in str(res)
