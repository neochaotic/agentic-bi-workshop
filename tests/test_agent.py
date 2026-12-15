from typing import Any

import pytest
from google.adk.models import BaseLlm, LlmResponse
from google.adk.tools import FunctionTool, ToolContext
from google.genai import types
from pydantic import Field

from mirante.agent import DATA_AGENT_MODEL, MAX_STEPS, Agents, pin_data_agent, record_data_agent
from mirante.knowledge import Knowledge


class Script(BaseLlm):
    """A fake model: each call returns the next scripted content, per agent."""

    model: str = "fake"
    steps: dict[str, list[types.Content]] = Field(default_factory=dict)
    seen: list[Any] = Field(default_factory=list)

    async def generate_content_async(self, llm_request, stream=False):
        self.seen.append(llm_request)
        agent = "explorer" if "You explore" in str(llm_request.config.system_instruction) else "analyst"
        yield LlmResponse(content=self.steps[agent].pop(0))


def call(name, **args):
    return types.Content(
        role="model", parts=[types.Part(function_call=types.FunctionCall(name=name, args=args))]
    )


def text(t):
    return types.Content(role="model", parts=[types.Part(text=t)])


def responses(llm, n):
    """The function responses the model saw on its n-th call."""
    return [p.function_response for c in llm.seen[n].contents for p in c.parts if p.function_response]


async def test_analyst_answers_with_the_tools_numbers(catalog):
    llm = Script(
        steps={
            "analyst": [
                call(
                    "query_metrics",
                    metrics=["net_revenue"],
                    dimensions=["category"],
                    filters={"year": ["2026"]},
                ),
                text("Fashion."),
            ]
        }
    )
    ans = await Agents(llm, catalog).ask("top category?", "dashboard Store sales")
    assert ans.text == "Fashion." and len(ans.queries) == 1 and not ans.delegated
    assert "category" in ans.queries[0].sql  # the answer carries the SQL it ran
    assert responses(llm, 1)[-1].response["rows"]


async def test_analyst_explains_a_term_from_the_catalog(catalog):
    live = {
        "name": "Net revenue",
        "definition": "As the console says.",
        "owner": "Finance",
        "rules": [
            {"metric": "sales.net_revenue", "formula": "ROUND(SUM(s.net_amount), 2)", "unit": "currency"}
        ],
    }
    llm = Script(
        steps={
            "analyst": [
                call("explain_term", term="faturamento"),
                call("explain_term", term="moon"),
                text("ok"),
            ]
        }
    )
    ans = await Agents(llm, catalog, knowledge=Knowledge(catalog.models, lambda tid: live)).ask("what is it?")
    assert ans.terms == [{"id": "net-revenue", "name": "Net revenue", "source": "Knowledge Catalog"}]
    assert not ans.queries
    got = responses(llm, 1)[-1].response
    assert got["definition"] == "As the console says." and got["owner"] == "Finance" and "warning" not in got
    assert "Net revenue" in responses(llm, 2)[-1].response["error"]


async def test_tool_errors_go_back_to_the_model(catalog):
    llm = Script(steps={"analyst": [call("query_metrics", metrics=["profit"]), text("No profit metric.")]})
    await Agents(llm, catalog).ask("profit?")
    assert "valid:" in responses(llm, 1)[-1].response["error"]


async def test_each_question_starts_fresh_but_the_session_remembers(catalog):
    llm = Script(
        steps={"analyst": [call("query_metrics", metrics=["orders"]), text("1."), text("Same as before.")]}
    )
    agents = Agents(llm, catalog)
    first = await agents.ask("orders?", session_id="s1")
    second = await agents.ask("and again?", session_id="s1")
    assert len(first.queries) == 1 and second.queries == []
    said = " ".join(p.text or "" for c in llm.seen[-1].contents for p in c.parts)
    assert "orders?" in said  # ADK sent the earlier turns


async def test_analyst_answers_on_its_last_step(catalog):
    steps = [call("query_metrics", metrics=["orders"]) for _ in range(MAX_STEPS - 1)]
    llm = Script(steps={"analyst": [*steps, text("Here is what I found.")]})
    ans = await Agents(llm, catalog).ask("loop")
    assert ans.text == "Here is what I found." and len(ans.queries) == MAX_STEPS - 1
    assert not llm.seen[-1].config.tools  # the last call could only answer


# The explorer, with a fake in place of ADK's DataAgentToolset.

GDA_RESPONSE = {
    "status": "SUCCESS",
    "response": [
        {"data": {"generatedSql": "SELECT sku FROM fct_sales"}},
        {"Data Retrieved": {"headers": ["sku"], "rows": [["A-1"]]}},
        {"text": {"parts": ["A-1 sells most."], "textType": "FINAL_RESPONSE"}},
    ],
}
ASKED: list[dict] = []


def ask_data_agent(data_agent_name: str, query: str) -> dict:
    """Asks a question to a data agent."""
    ASKED.append({"data_agent_name": data_agent_name, "query": query})
    return GDA_RESPONSE


def fake_explorer_tools(name="projects/p/locations/global/dataAgents/retail"):
    return [FunctionTool(ask_data_agent)], pin_data_agent(name), record_data_agent


async def test_analyst_delegates_exploration_to_the_explorer(catalog):
    ASKED.clear()
    llm = Script(
        steps={
            "analyst": [call("explorer", request="best selling sku in Recife?"), text("A-1 (exploratory).")],
            "explorer": [
                call("ask_data_agent", data_agent_name="other", query="best sku in Recife?"),
                text("A-1."),
            ],
        }
    )
    ans = await Agents(llm, catalog, explorer_tools=fake_explorer_tools()).ask("best sku in Recife?")
    assert ASKED == [
        {"data_agent_name": "projects/p/locations/global/dataAgents/retail", "query": "best sku in Recife?"}
    ]
    assert ans.text == "A-1 (exploratory)." and ans.delegated
    assert [q.model for q in ans.queries] == [DATA_AGENT_MODEL] and ans.queries[0].rows == [["A-1"]]


async def test_bigquery_engine_runs_the_explorer_directly(catalog):
    llm = Script(steps={"explorer": [call("ask_data_agent", data_agent_name="", query="q"), text("A-1.")]})
    agents = Agents(llm, catalog, explorer_tools=fake_explorer_tools())
    ans = await agents.ask("q", engine="bigquery")
    assert ans.model == DATA_AGENT_MODEL and ans.queries[0].sql.startswith("SELECT")


async def test_no_explorer_without_a_data_agent(catalog):
    agents = Agents(Script(), catalog)
    assert not agents.data_agent and [t.name for t in agents.analyst.tools] == [
        "query_metrics",
        "list_metrics",
    ]
    with pytest.raises(ValueError):
        await agents.ask("q", engine="bigquery")


def test_record_ignores_other_tools():
    class T:
        name = "other"

    assert record_data_agent(T(), {}, None, GDA_RESPONSE) is None  # type: ignore[arg-type]


_ = ToolContext  # imported for readers: tools receive it by name


async def test_designer_drafts_a_dashboard_for_the_analyst(catalog, tmp_path):
    from mirante.designer import Drafts

    bad = "title: Returns\nmodel: sales\ncharts:\n  - {id: a, type: pie, metrics: [return_rate]}\n"
    good = bad.replace("pie", "bar").replace("[return_rate]", "[return_rate], dimensions: [category]")

    class Both(Script):
        async def generate_content_async(self, llm_request, stream=False):
            self.seen.append(llm_request)
            who = (
                "designer"
                if "You design dashboards" in str(llm_request.config.system_instruction)
                else "analyst"
            )
            yield LlmResponse(content=self.steps[who].pop(0))

    llm = Both(
        steps={
            "analyst": [
                call("designer", request="a returns dashboard"),
                text("Draft returns_overview is ready."),
            ],
            "designer": [
                call("save_draft", dashboard_id="returns_overview", dashboard_yaml=bad),
                call("save_draft", dashboard_id="returns_overview", dashboard_yaml=good),
                text("Saved returns_overview."),
            ],
        }
    )
    agents = Agents(llm, catalog, drafts=Drafts(catalog, tmp_path, tmp_path / "drafts"))
    ans = await agents.ask("make me a returns dashboard")
    assert ans.drafts == ["returns_overview"] and catalog.dashboards["returns_overview"].draft
    errors = next(r.response for r in responses(llm, 2) if r.name == "save_draft")["errors"]
    assert "charts[0].type" in errors[0]  # the designer saw what to fix


async def test_designer_engine_skips_the_analyst_and_thinks_briefly(catalog, tmp_path):
    from mirante.designer import Drafts

    good = "title: Returns\nmodel: sales\ncharts:\n  - {id: a, type: bar, metrics: [return_rate], dimensions: [category]}\n"
    llm = Script(
        steps={  # Script names every non-explorer agent "analyst"; the prompt check below tells them apart
            "analyst": [
                call("save_draft", dashboard_id="returns_overview", dashboard_yaml=good),
                text("Saved returns_overview."),
            ]
        }
    )
    agents = Agents(llm, catalog, drafts=Drafts(catalog, tmp_path, tmp_path / "drafts"))
    ans = await agents.ask("a returns dashboard", engine="designer")
    assert ans.drafts == ["returns_overview"] and ans.model == llm.model
    assert all(
        "You design dashboards" in str(r.config.system_instruction) for r in llm.seen
    )  # no analyst call
    assert llm.seen[0].config.thinking_config.thinking_level == "LOW"


def test_each_agent_has_its_own_step_budget():
    from types import SimpleNamespace

    from mirante.agent import answer_on_last_step, start_step_count

    state: dict = {}
    analyst = SimpleNamespace(agent_name="analyst", state=state)
    designer = SimpleNamespace(agent_name="designer", state=state)

    def request():
        return SimpleNamespace(config=SimpleNamespace(tools=["t"]), tools_dict={"t": 1}, contents=[])

    start_step_count(analyst)
    for _ in range(MAX_STEPS - 1):
        answer_on_last_step(analyst, request())
    start_step_count(designer)  # the designer starts at zero, not where the analyst is
    r = request()
    answer_on_last_step(designer, r)
    assert r.config.tools == ["t"]
    r = request()
    answer_on_last_step(analyst, r)  # the analyst's own last step
    assert r.config.tools is None


async def test_bigquery_errors_go_back_to_the_model(catalog, monkeypatch):
    from mirante.agent import semantic_tools

    async def boom(_req):
        raise RuntimeError("Query exceeded limit for bytes billed")

    monkeypatch.setattr(catalog, "query", boom)
    query_metrics = semantic_tools(catalog)[0].func
    got = await query_metrics(metrics=["orders"], tool_context=None)
    assert "bytes billed" in got["error"]


async def test_old_sessions_are_dropped(catalog, monkeypatch):
    import mirante.agent as agent_mod

    monkeypatch.setattr(agent_mod, "MAX_SESSIONS", 1)
    llm = Script(steps={"analyst": [text("a"), text("b")]})
    agents = Agents(llm, catalog)
    await agents.ask("q1", session_id="s1")
    await agents.ask("q2", session_id="s2")
    gone = await agents.sessions.get_session(app_name="mirante", user_id="workshop", session_id="s1")
    assert gone is None


def test_record_finds_every_sql_wherever_it_is_nested():
    from types import SimpleNamespace

    class T:
        name = "ask_data_agent"

    ctx = SimpleNamespace(state={})
    resp = {
        "response": [
            {"data": {"query": {"generatedSql": "SELECT 1"}}},
            {"Data Retrieved": {"headers": ["a"], "rows": [[1]]}},
            {"data": {"generatedSql": "SELECT 2"}},
            {"Data Retrieved": "Intermediate result omitted"},
        ]
    }
    record_data_agent(T(), {}, ctx, resp)  # type: ignore[arg-type]
    assert [q["sql"] for q in ctx.state["queries"]] == ["SELECT 1", "SELECT 2"]
    assert ctx.state["queries"][0]["rows"] == [[1]] and ctx.state["delegated"]


def test_record_finds_the_verified_query_of_the_fast_path():
    from types import SimpleNamespace

    class T:
        name = "ask_data_agent"

    ctx = SimpleNamespace(state={})
    ex = {"naturalLanguageQuestion": "Net revenue by month in 2026", "sqlQuery": "SELECT 3"}
    step = {"data": {"matchedQuery": {"exampleQuery": ex}}}
    resp = {
        "response": [
            {"text": {"parts": ["thinking"]}},
            step,
            {"data": {"bigQueryJob": {"jobId": "job_1"}}},
            {"Data Retrieved": {"headers": ["month"], "rows": [["2026-01"]]}},
            {
                "text": {"parts": ["done"]},
                "citation": {"sources": [{"id": "fast_path_verified_query", "exampleQuery": ex}]},
            },
            step,  # the agent repeats the same steps
        ]
    }
    record_data_agent(T(), {}, ctx, resp)  # type: ignore[arg-type]
    assert [q["sql"] for q in ctx.state["queries"]] == ["SELECT 3"]
    assert ctx.state["queries"][0]["verified_query"] == "Net revenue by month in 2026"
    assert ctx.state["queries"][0]["rows"] == [["2026-01"]]


async def test_on_sample_data_the_analyst_is_told_the_numbers_are_made_up(catalog):
    llm = Script(steps={"analyst": [text("Made-up sample numbers: 1.")]})
    await Agents(llm, catalog).ask("orders?")
    assert "Made-up numbers" in str(llm.seen[0].config.system_instruction)


def test_tool_calls_read_as_business_steps(catalog):
    from mirante.agent import describe_call

    text = describe_call(
        catalog,
        "query_metrics",
        {"metrics": ["net_revenue"], "dimensions": ["channel"], "filters": {"year": ["2026"]}},
    )
    assert text == "Querying Net revenue by Channel for Year 2026 (official metrics)"
    assert "BigQuery data agent" in describe_call(catalog, "ask_data_agent", {})
    assert (
        describe_call(catalog, "save_draft", {"dashboard_id": "returns_by_reason"})
        == "Checking every chart and saving the draft returns by reason"
    )
    assert describe_call(catalog, "explain_term", {"term": "NPS"}) == "Reading “NPS” in the business glossary"
    many = {"metrics": ["net_revenue", "orders", "refunds", "gross_margin"]}
    assert describe_call(catalog, "query_metrics", many).startswith("Querying Net revenue, Orders and 2 more")
    assert describe_call(catalog, "something_new", {}) == "Using the tool something_new"


async def test_each_tool_call_is_reported_while_the_agent_works(catalog):
    llm = Script(
        steps={
            "analyst": [
                call("query_metrics", metrics=["net_revenue"], dimensions=["channel"]),
                text("App leads."),
            ]
        }
    )
    seen = []
    answer = await Agents(llm, catalog).ask("Which channel?", on_step=seen.append)
    assert answer.text == "App leads."
    assert seen == [
        {
            "agent": "analyst",
            "tool": "query_metrics",
            "text": "Querying Net revenue by Channel (official metrics)",
        }
    ]


async def test_the_agent_is_told_when_the_limit_may_have_cut_rows(catalog):
    llm = Script(
        steps={
            "analyst": [
                call("query_metrics", metrics=["net_revenue"], dimensions=["channel"], limit=2),
                call("query_metrics", metrics=["net_revenue"], dimensions=["channel"]),
                text("ok"),
            ]
        }
    )
    await Agents(llm, catalog).ask("q")
    assert "there may be more rows" in str(llm.seen[1].contents)
    assert str(llm.seen[2].contents).count("there may be more rows") == 1  # the full list has no such note


def test_the_agent_knows_the_last_returns_are_incomplete(catalog):
    assert "Never read the fall in November 2026 as an improvement" in catalog.describe()


async def test_two_questions_at_once_in_one_chat_keep_their_own_sources(catalog):
    import asyncio

    class Slow(Script):
        async def generate_content_async(self, llm_request, stream=False):
            await asyncio.sleep(0.01)
            async for r in super().generate_content_async(llm_request, stream):
                yield r

    llm = Slow(
        steps={
            "analyst": [
                call("query_metrics", metrics=["net_revenue"], dimensions=["category"]),
                text("by category"),
                call("query_metrics", metrics=["orders"], dimensions=["channel"]),
                text("by channel"),
            ]
        }
    )
    agents = Agents(llm, catalog)
    first, second = await asyncio.gather(agents.ask("a", session_id="c1"), agents.ask("b", session_id="c1"))
    assert [q.columns for q in first.queries] == [["category", "net_revenue"]]
    assert [q.columns for q in second.queries] == [["channel", "orders"]]


async def test_a_model_call_that_never_comes_back_is_tried_again(catalog, monkeypatch):
    """Through the real SDK: the first call hangs, the second one answers."""
    import asyncio

    from mirante import agent

    calls = []

    async def server(reader, writer):
        head = await reader.readuntil(b"\r\n\r\n")
        size = int(
            next(h.split(b":")[1] for h in head.split(b"\r\n") if h.lower().startswith(b"content-length"))
        )
        await reader.readexactly(size)
        calls.append(1)
        if len(calls) == 1:
            await asyncio.sleep(5)
        body = (
            b'{"candidates":[{"content":{"role":"model","parts":[{"text":"back"}]},"finishReason":"STOP"}]}'
        )
        writer.write(
            b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nConnection: close\r\n"
            + f"Content-Length: {len(body)}\r\n\r\n".encode()
            + body
        )
        writer.close()

    srv = await asyncio.start_server(server, "127.0.0.1", 0)
    monkeypatch.setattr(agent, "MODEL_TIMEOUT_MS", 300)
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "false")
    monkeypatch.setenv("GOOGLE_API_KEY", "test")
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", f"http://127.0.0.1:{srv.sockets[0].getsockname()[1]}")
    answer = await asyncio.wait_for(Agents("gemini-test", catalog).ask("hi"), 15)
    assert answer.text == "back" and len(calls) == 2
    srv.close()
