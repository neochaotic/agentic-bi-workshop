import json

import pytest
from fastapi.testclient import TestClient

from mirante.app import create_app
from mirante.knowledge import Knowledge
from mirante.mcp_server import build_mcp


@pytest.fixture
def client(catalog):
    with TestClient(
        create_app(catalog, None, web_dir=None), base_url="http://localhost:8080", headers={"X-Mirante": "1"}
    ) as c:
        yield c


def test_chart_query(client):
    r = client.post("/api/dashboards/sales/charts/margin_by_category", json={"filters": {"year": ["2026"]}})
    assert r.status_code == 200, r.text
    body = r.json()
    assert (
        len(body["rows"]) == 6 and body["columns"][0] == "category" and "workshop_dw.fct_sales" in body["sql"]
    )


def test_chart_of_another_model_ignores_filters_it_lacks(client):
    r = client.post(
        "/api/dashboards/sales/charts/stockouts_by_store",
        json={"filters": {"year": ["2026"], "channel": ["Store"]}},
    )
    assert r.status_code == 200, r.text
    assert r.json()["model"] == "inventory" and "fct_inventory_weekly" in r.json()["sql"]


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
    assert client.get("/api/dimensions/channel/values").json() == ["App", "Store", "Website"]
    assert "Delivery" in client.get("/api/dimensions/topic/values").json()
    # several models have these; sales, the main one, is the one with every member
    assert "Online" in client.get("/api/dimensions/region/values").json()
    assert "Anonymous" in client.get("/api/dimensions/customer_region/values").json()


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
        "query_metrics", {"metrics": ["net_revenue"], "dimensions": ["region"], "limit": 3}
    )
    assert "st.region AS region" in str(res)


class FakeAgents:
    model_name = "fake"
    data_agent = True

    def __init__(self):
        self.calls = []

    async def ask(self, question, context="", session_id="default", engine="semantic", on_step=None):
        from mirante.agent import Answer

        self.calls.append((session_id, engine))
        if on_step is not None:
            on_step({"agent": "analyst", "tool": "query_metrics", "text": "Querying Net revenue"})
        if question == "boom":
            raise RuntimeError("model down")
        return Answer(text=f"{engine}: {question}", model="fake", queries=[])


def sse(text: str) -> list[tuple[str, dict]]:
    out = []
    for block in text.split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines() if not line.startswith(":"))
        if "event" in lines:
            out.append((lines["event"], json.loads(lines["data"])))
    return out


def test_ask_stream_sends_steps_then_the_answer(catalog):
    agents = FakeAgents()
    with TestClient(
        create_app(catalog, agents, None), base_url="http://localhost:8080", headers={"X-Mirante": "1"}
    ) as c:
        r = c.post("/api/ask/stream", json={"question": "hi", "session_id": "s1"})
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
        events = sse(r.text)
        assert [k for k, _ in events] == ["step", "answer"]
        assert events[0][1]["text"] == "Querying Net revenue"
        assert events[1][1]["text"] == "semantic: hi"
        assert sse(c.post("/api/ask/stream", json={"question": "boom"}).text)[-1][0] == "error"
        assert (
            c.post("/api/ask/stream", json={"question": "hi"}, headers={"X-Mirante": ""}).status_code == 403
        )


def test_ask_stream_is_off_without_agents(catalog):
    with TestClient(
        create_app(catalog, None, None), base_url="http://localhost:8080", headers={"X-Mirante": "1"}
    ) as c:
        assert c.post("/api/ask/stream", json={"question": "hi"}).status_code == 503


def test_ask_routes_to_the_chosen_engine_and_session(catalog):
    agents = FakeAgents()
    with TestClient(
        create_app(catalog, agents, None), base_url="http://localhost:8080", headers={"X-Mirante": "1"}
    ) as c:
        assert c.get("/api/info").json()["data_agent"] is True
        r = c.post("/api/ask", json={"question": "hi", "engine": "bigquery", "session_id": "abc-1"})
        assert r.status_code == 200 and r.json()["text"] == "bigquery: hi"
        assert agents.calls == [("bigquery-abc-1", "bigquery")]
        assert c.post("/api/ask", json={"question": "hi", "session_id": "../x"}).status_code == 422


def test_ask_is_off_without_agents(catalog):
    with TestClient(
        create_app(catalog, None, None), base_url="http://localhost:8080", headers={"X-Mirante": "1"}
    ) as c:
        assert c.post("/api/ask", json={"question": "hi"}).status_code == 503


def test_changes_need_the_same_app_header(catalog):
    with TestClient(create_app(catalog, None, web_dir=None)) as c:
        r = c.post("/api/dashboards/sales/charts/margin_by_category", json={"filters": {}})
        assert r.status_code == 403 and "X-Mirante" in r.json()["detail"]
        assert c.get("/api/dashboards").status_code == 200  # reading needs nothing


def test_filter_values_work_for_return_reason(client):
    r = client.get("/api/dimensions/return_reason/values")
    assert r.status_code == 200 and r.json()


def test_each_answer_prints_one_line(catalog, caplog):
    import logging

    with (
        caplog.at_level(logging.INFO, logger="mirante"),
        TestClient(
            create_app(catalog, FakeAgents(), None),
            base_url="http://localhost:8080",
            headers={"X-Mirante": "1"},
        ) as c,
    ):
        assert c.post("/api/ask", json={"question": "hi"}).status_code == 200
    lines = [r.getMessage() for r in caplog.records if r.name == "mirante"]
    assert len(lines) == 1 and lines[0].startswith("💬 question answered in") and "(analyst)" in lines[0]


def test_who_answered():
    from mirante.agent import Answer
    from mirante.app import who_answered

    a = Answer(text="", model="m", queries=[], delegated=True, drafts=["x"])
    assert who_answered("semantic", a) == "analyst + explorer + designer"
    assert who_answered("bigquery", a) == "data agent"


@pytest.mark.parametrize(
    ("env", "expected", "absent"),
    [
        ({"CLOUD_SHELL": "true"}, ["in Cloud Shell", "made-up sample numbers", "Web Preview", "Ctrl+C"], []),
        ({}, ["on this machine", "http://127.0.0.1:8080", "Ctrl+C"], ["Web Preview"]),
        ({"K_SERVICE": "mirante"}, ["on Cloud Run (service mirante)"], ["Ctrl+C"]),
    ],
)
def test_banner_says_which_run_this_is(monkeypatch, env, expected, absent):
    from mirante import console

    for k in ("CLOUD_SHELL", "K_SERVICE"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    text = console.banner("127.0.0.1", 8080, "sample", "gemini-x", False)
    assert text.startswith("✅ Mirante BI is running")
    assert all(e in text for e in expected) and not any(a in text for a in absent)


def test_terms(catalog):
    app = create_app(catalog, None, web_dir=None, knowledge=Knowledge(catalog.models))
    with TestClient(app, base_url="http://localhost:8080") as c:
        t = c.get("/api/terms/net_revenue").json()
        assert t["name"] == "Net revenue" and t["owner"] and t["source"] == "warehouse/glossary.yaml"
        assert c.get("/api/terms/nope").status_code == 404
        explained = c.get("/api/info").json()["explained"]
        assert "net_revenue" in explained and "month" not in explained


def test_the_browser_gets_dashboard_starters_and_time_dimensions(client):
    m = client.get("/api/model").json()
    assert [s["title"] for s in m["starters"]][:2] == ["Returns", "Promotion payoff"] and len(
        m["starters"]
    ) == 4
    assert m["dimensions"]["month"]["time"] and not m["dimensions"]["store"]["time"]


def test_a_model_failure_reads_as_one_sentence():
    from mirante.app import plain_error

    assert "busy" in plain_error(Exception("429 RESOURCE_EXHAUSTED. {'error': {'code': 429}}"))
    assert plain_error(Exception("400 INVALID. {'error': 1}")) == "400 INVALID"


async def test_a_new_question_drops_the_one_that_lost_its_connection(catalog):
    import asyncio

    import httpx

    from mirante.agent import Answer

    dropped = []

    class Hanging(FakeAgents):
        async def ask(self, question, *_, on_step=None, **__):
            on_step({"agent": "analyst", "tool": "t", "text": question})
            if question == "stuck":
                try:
                    await asyncio.sleep(30)
                except asyncio.CancelledError:
                    dropped.append(question)
                    raise
            return Answer(text=question, model="fake", queries=[])

    app = create_app(catalog, Hanging(), None)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="http://localhost:8080", headers={"X-Mirante": "1"}
    ) as c:

        def send(q, chat):
            return asyncio.create_task(c.post("/api/ask/stream", json={"question": q, "session_id": chat}))

        stuck = send("stuck", "c1")
        await asyncio.sleep(0.2)
        assert "other" in (await send("other", "c2")).text and not dropped  # another chat is left alone
        assert "again" in (await send("again", "c1")).text
        assert dropped == ["stuck"]
        assert "newer question" in (await asyncio.wait_for(stuck, 2)).text  # its stream closes too


def test_filter_values_come_from_the_dashboards_own_model(catalog, monkeypatch):
    asked = []
    query = catalog.query

    async def spy(r):
        asked.append((r.model, r.dimensions[0]))
        return await query(r)

    monkeypatch.setattr(catalog, "query", spy)
    with TestClient(
        create_app(catalog, None, web_dir=None), base_url="http://localhost:8080", headers={"X-Mirante": "1"}
    ) as c:
        for dim in ("year", "region", "store", "channel"):
            assert c.get(f"/api/dimensions/{dim}/values?dashboard=sales").status_code == 200
        c.get("/api/dimensions/region/values?dashboard=sales")  # cached
        assert c.get("/api/dimensions/topic/values?dashboard=sales").status_code == 200
    # inventory holds only the physical stores: the sales dashboard must not take its regions from there
    assert asked == [
        ("sales", "year"),
        ("sales", "region"),
        ("sales", "store"),
        ("sales", "channel"),
        ("nps", "topic"),
    ]
