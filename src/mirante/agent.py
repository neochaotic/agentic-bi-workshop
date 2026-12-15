"""The workshop's agents, built with the Agent Development Kit (ADK).

- `analyst`: answers in the chat. Official numbers come from the semantic layer
  (`query_metrics`); with a BigQuery data agent configured, it can also ask the
  `explorer` for questions the metrics do not cover, and says which numbers are which.
  What a term means and who owns it comes live from Knowledge Catalog (`explain_term`).
- `designer`: writes new dashboards as YAML that only names metrics, checks
  that every chart compiles, and saves them as drafts for a person to publish.
  The analyst calls it when someone asks for a dashboard.
- `explorer`: talks to the BigQuery data agent through ADK's own DataAgentToolset.
  The API runs it directly with `engine: "bigquery"`; the chat does not.

The tools write what they ran into the session state (`queries`), so every answer
can show its SQL.
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections import OrderedDict
from collections.abc import Callable
from importlib.resources import files
from typing import Any, Literal
from weakref import WeakValueDictionary

from google.adk.agents import LlmAgent
from google.adk.agents.context_cache_config import ContextCacheConfig
from google.adk.agents.run_config import RunConfig, ToolThreadPoolConfig
from google.adk.apps import App
from google.adk.apps.app import EventsCompactionConfig
from google.adk.models import BaseLlm, Gemini
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.tools import BaseTool, FunctionTool, ToolContext
from google.genai import types
from pydantic import BaseModel, ValidationError

from .catalog import Catalog, QueryResult
from .designer import Drafts, check, pages_without_a_chart
from .knowledge import Knowledge
from .semantic import DEFAULT_LIMIT, Request, RequestError

log = logging.getLogger("mirante")
PROMPT = files("mirante").joinpath("prompt.md").read_text()
EXPLORER_PROMPT = files("mirante").joinpath("explorer.md").read_text()
DESIGNER_PROMPT = files("mirante").joinpath("designer.md").read_text()
MODEL_TIMEOUT_MS = 40_000  # one model call; then it is tried again
DESIGNER_TIMEOUT_MS = 90_000  # writing a whole dashboard takes up to about 70 s
MAX_STEPS = 10  # model calls per agent and question; the last one must answer
MAX_ROWS_TO_MODEL = 200  # rows a tool hands the model; the chat still shows the SQL
MAX_SESSIONS = 300  # chats kept in memory; the oldest are dropped first
APP = "mirante"
DATA_AGENT_MODEL = "bigquery-data-agent"

Engine = Literal["semantic", "bigquery", "designer"]


class Answer(BaseModel):
    text: str
    model: str
    queries: list[QueryResult]
    # True when part of the answer came from the data agent (exploratory, not official metrics).
    delegated: bool = False
    # Draft dashboards the designer saved while answering.
    drafts: list[str] = []
    # Business terms the answer explained, read from Knowledge Catalog.
    terms: list[dict[str, str]] = []


Step = Callable[[dict[str, str]], None]


def _record(tool_context: ToolContext, result: QueryResult, delegated: bool = False) -> None:
    # Assign a new list: ADK tracks state changes by assignment. Single-turn
    # sub-agents run in the analyst's session, so their queries land there too.
    tool_context.state["queries"] = [*tool_context.state.get("queries", []), result.model_dump(mode="json")]
    if delegated:
        tool_context.state["delegated"] = True


def semantic_tools(catalog: Catalog) -> list[FunctionTool]:
    async def query_metrics(
        metrics: list[str],
        tool_context: ToolContext,
        model: str = "",
        dimensions: list[str] | None = None,
        filters: dict[str, list[str]] | None = None,
        order_by: str = "",
        limit: int = 0,
    ) -> dict[str, Any]:
        """Computes official business metrics, optionally grouped and filtered by dimensions.

        Use only metric and dimension ids from list_metrics. One call uses one model.

        Args:
            metrics: metric ids to compute, e.g. ["net_revenue"].
            model: model id that owns the metrics (sales, inventory, nps); empty picks it from the metrics.
            dimensions: dimension ids to group by, e.g. ["category"].
            filters: dimension id to allowed values, e.g. {"year": ["2026"]}.
            order_by: a requested metric or dimension id; prefix - for descending.
            limit: max rows, default 100, at most 1000.

        Returns:
            columns and rows, or an error that lists the valid ids.
        """
        try:
            req = Request(
                model=model,
                metrics=metrics,
                dimensions=dimensions or [],
                filters=filters or {},
                order_by=order_by,
                limit=limit,
            )
            res = await catalog.query(req)
        except (RequestError, ValidationError) as e:
            return {"error": str(e)}  # names the valid ids, so the model can try again
        except Exception as e:  # noqa: BLE001  BigQuery: byte cap, timeout, permission; the model can retry smaller
            return {"error": f"the query failed in BigQuery: {str(e)[:500]}"}
        _record(tool_context, res)
        out: dict[str, Any] = {"columns": res.columns, "rows": res.rows[:MAX_ROWS_TO_MODEL]}
        if len(res.rows) > MAX_ROWS_TO_MODEL:
            out["note"] = (
                f"first {MAX_ROWS_TO_MODEL} of {len(res.rows)} rows; filter or aggregate for the rest"
            )
        elif len(res.rows) >= (limit if limit > 0 else DEFAULT_LIMIT):
            out["note"] = (
                "there may be more rows: this is the limit; raise it (up to 1000) before you count or add up"
            )
        return out

    def list_metrics() -> str:
        """Lists the models with their metrics, dimensions, synonyms and example questions."""
        return catalog.describe()

    return [FunctionTool(query_metrics), FunctionTool(list_metrics)]


def knowledge_tools(knowledge: Knowledge) -> list[FunctionTool]:
    async def explain_term(term: str, tool_context: ToolContext) -> dict[str, Any]:
        """Reads what a business term means from the company's Knowledge Catalog.

        Args:
            term: a metric, dimension or business term, by name, synonym or id, e.g. "net revenue".

        Returns:
            its definition, the official formula, the team that owns it and the columns
            that hold it, or an error that lists the terms that exist.
        """
        t = await asyncio.to_thread(knowledge.term, term)
        if t is None:
            return {"error": f"no such term; the glossary has: {', '.join(knowledge.names())}"}
        seen = [x for x in tool_context.state.get("terms", []) if x["id"] != t.id]
        tool_context.state["terms"] = [*seen, {"id": t.id, "name": t.name, "source": t.source}]
        return t.model_dump(exclude={"id", "url"}, exclude_defaults=True)

    return [FunctionTool(explain_term)]


def designer_tools(catalog: Catalog, drafts: Drafts) -> list[FunctionTool]:
    def check_dashboard(dashboard_yaml: str) -> dict[str, Any]:
        """Checks a dashboard written as YAML: its fields, and that every chart compiles.

        Args:
            dashboard_yaml: the whole dashboard, as YAML.

        Returns:
            ok, or errors that name the item, like charts[2].type.
        """
        d, errors = check(dashboard_yaml, catalog)
        errors = errors or pages_without_a_chart(d)
        return {"errors": errors} if errors else {"ok": True, "charts": [c.id for c in d.charts]}

    def save_draft(dashboard_id: str, dashboard_yaml: str, tool_context: ToolContext) -> dict[str, Any]:
        """Saves a checked dashboard as a draft. A person reviews and publishes it.

        Args:
            dashboard_id: a new snake_case id, like returns_overview.
            dashboard_yaml: the whole dashboard, as YAML.

        Returns:
            the saved draft's id, or errors to fix first.
        """
        d, errors = drafts.save(dashboard_id, dashboard_yaml)
        if d is None:
            return {"errors": errors}
        tool_context.state["drafts"] = [*tool_context.state.get("drafts", []), d.id]
        return {"saved": d.id, "title": d.title, "charts": len(d.charts)}

    def list_dashboards() -> list[dict[str, Any]]:
        """Lists the dashboards that exist, with their charts, so a new one does not repeat them."""
        return [
            {
                "id": d.id,
                "title": d.title,
                "draft": d.draft,
                "pages": [p.title for p in d.pages],
                "charts": [c.title or c.id for c in d.charts],
            }
            for d in catalog.dashboards.values()
        ]

    return [FunctionTool(check_dashboard), FunctionTool(save_draft), FunctionTool(list_dashboards)]


def data_agent_tools(data_agent: str) -> tuple[list, Any, Any]:
    """ADK's own BigQuery data agent toolset, limited to asking the one agent we built."""
    import google.auth
    from google.adk.tools.data_agent import DataAgentCredentialsConfig, DataAgentToolset

    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    toolset = DataAgentToolset(
        tool_filter=["ask_data_agent"],
        credentials_config=DataAgentCredentialsConfig(credentials=creds),
    )
    return [toolset], pin_data_agent(data_agent), record_data_agent


def pin_data_agent(name: str):
    def before(tool: BaseTool, args: dict[str, Any], tool_context: ToolContext) -> None:
        if tool.name == "ask_data_agent":
            args["data_agent_name"] = name  # the model cannot point it at another agent

    return before


def _sql_in(node: Any) -> list[tuple[str, str]]:
    """Every SQL in a data agent step, wherever the API nests it, as
    (sql, verified question). A question that matches a verified query takes the
    fast path: no generatedSql, the verified SQL comes as matchedQuery.exampleQuery."""
    found: list[tuple[str, str]] = []
    if isinstance(node, dict):
        for k, v in node.items():
            if k in ("generatedSql", "generated_sql") and isinstance(v, str) and v.strip():
                found.append((v, ""))
            elif k in ("matchedQuery", "matched_query") and isinstance(v, dict):
                ex = v.get("exampleQuery") or v.get("example_query") or {}
                sql = ex.get("sqlQuery") or ex.get("sql_query")
                if isinstance(sql, str) and sql.strip():
                    question = ex.get("naturalLanguageQuestion") or ex.get("natural_language_question") or ""
                    found.append((sql, question or "verified query"))
            elif k != "citation":  # a citation repeats the matched query
                found += _sql_in(v)
    elif isinstance(node, list):
        for v in node:
            found += _sql_in(v)
    return found


def record_data_agent(
    tool: BaseTool, args: dict[str, Any], tool_context: ToolContext, tool_response: Any
) -> None:
    if tool.name != "ask_data_agent" or not isinstance(tool_response, dict):
        return
    queries: list[tuple[str, str, list, list]] = []  # (sql, verified, columns, rows) in the order they ran
    for step in tool_response.get("response") or []:
        if not isinstance(step, dict):
            continue
        for sql, verified in _sql_in(step):
            if not any(q[0] == sql for q in queries):  # the agent repeats steps with the same SQL
                queries.append((sql, verified, [], []))
        got = step.get("Data Retrieved")
        if isinstance(got, dict) and queries:  # it can also be a plain text note
            sql, verified, _, _ = queries[-1]
            queries[-1] = (sql, verified, got.get("headers") or [], got.get("rows") or [])
    for sql, verified, columns, rows in queries:
        res = QueryResult(
            model=DATA_AGENT_MODEL,
            columns=columns,
            rows=rows,
            sql=sql,
            source="bigquery",
            bytes_processed=0,
            verified_query=verified,
        )
        _record(tool_context, res, delegated=True)
    if not queries:  # still exploratory, even when the agent shows no SQL
        tool_context.state["delegated"] = True
        keys = [sorted(step)[:8] for step in tool_response.get("response") or [] if isinstance(step, dict)]
        log.warning("data agent answer without a generated SQL; step keys: %s", keys)


SAMPLE_NOTE = """

# Made-up numbers

This run uses the sample source: every number is invented for a demo and is
not the real business. Say so in every answer that gives a number, in one
short line at the start (e.g. "Made-up sample numbers:")."""


def sample_note(catalog: Catalog) -> str:
    return SAMPLE_NOTE if catalog.runner.name == "sample" else ""


def _steps_key(callback_context: Any) -> str:
    return f"temp:llm_calls:{callback_context.agent_name}"


def start_step_count(callback_context: Any) -> None:
    """Each agent run gets its own budget: a sub-agent does not inherit the
    calls its parent already made."""
    callback_context.state[_steps_key(callback_context)] = 0


def answer_on_last_step(callback_context: Any, llm_request: Any) -> None:
    """On an agent's last allowed model call, take the tools away so it answers
    with what it has, instead of failing with "too many calls"."""
    n = callback_context.state.get(_steps_key(callback_context), 0) + 1
    callback_context.state[_steps_key(callback_context)] = n
    if n >= MAX_STEPS:
        llm_request.config.tools = None
        llm_request.tools_dict.clear()
        llm_request.contents.append(
            types.Content(
                role="user", parts=[types.Part(text="Answer now with the numbers you already have.")]
            )
        )


def gemini(name: str, timeout_ms: int) -> Gemini:
    """A class asks many questions at once: retry rate limits, brief network errors
    and a call that never comes back."""
    return Gemini(
        model=name,
        retry_options=types.HttpRetryOptions(attempts=4, initial_delay=1.0),
        client_kwargs={"http_options": types.HttpOptions(timeout=timeout_ms)},
    )


class Agents:
    """Builds the ADK agents and runs one question in a session."""

    def __init__(
        self,
        model: str | BaseLlm,
        catalog: Catalog,
        data_agent: str | None = None,
        *,
        drafts: Drafts | None = None,
        explorer_tools: tuple[list, Any, Any] | None = None,
        knowledge: Knowledge | None = None,
    ):
        self.model_name = model if isinstance(model, str) else model.model
        designer_model = model
        if isinstance(model, str):
            designer_model = gemini(model, DESIGNER_TIMEOUT_MS)
            model = gemini(model, MODEL_TIMEOUT_MS)
        self.catalog = catalog
        # explorer and designer are single-turn sub-agents: ADK exposes each as a
        # tool of the analyst and runs it inline, in the analyst's session.
        sub_agents: list[LlmAgent] = []
        self.explorer: LlmAgent | None = None
        explorer = None
        if data_agent or explorer_tools:
            toolset, before, after = explorer_tools or data_agent_tools(data_agent or "")

            def explorer(mode: str | None = None) -> LlmAgent:
                return LlmAgent(
                    name="explorer",
                    model=model,
                    mode=mode,
                    description="Explores the warehouse through the BigQuery data agent, which writes its own "
                    "SQL. Use it only for questions the official metrics cannot answer. Its numbers are "
                    "exploratory.",
                    instruction=lambda _ctx: EXPLORER_PROMPT,  # a provider: no {placeholder} templating
                    tools=list(toolset),
                    before_agent_callback=start_step_count,
                    before_tool_callback=before,
                    before_model_callback=answer_on_last_step,
                    after_tool_callback=after,
                )

            sub_agents.append(explorer("single_turn"))
        self.designer: LlmAgent | None = None
        designer = None
        if drafts is not None:
            # writing the YAML is one long model call: a short reasoning keeps a demo quick
            # (MIRANTE_DESIGNER_THINKING=low by default; empty leaves it to the model)
            level = os.getenv("MIRANTE_DESIGNER_THINKING", "low").strip().upper()
            config = (
                types.GenerateContentConfig(thinking_config=types.ThinkingConfig(thinking_level=level))
                if level
                else None
            )

            def designer(mode: str | None = None) -> LlmAgent:
                return LlmAgent(
                    name="designer",
                    model=designer_model,
                    mode=mode,
                    generate_content_config=config,
                    description="Writes a new dashboard from a request, checks that every chart compiles, and "
                    "saves it as a draft that a person publishes. Use it when someone asks for a dashboard or a "
                    "chart page.",
                    instruction=lambda _ctx: DESIGNER_PROMPT + "\n\n# Metrics\n\n" + catalog.describe(),
                    tools=[*designer_tools(catalog, drafts), semantic_tools(catalog)[1]],
                    before_agent_callback=start_step_count,
                    before_model_callback=answer_on_last_step,
                )

            self.designer = designer("single_turn")
            sub_agents.append(self.designer)
        self.analyst = LlmAgent(
            name="analyst",
            model=model,
            description="Answers business questions with the official metrics.",
            instruction=lambda _ctx: PROMPT + sample_note(catalog) + "\n\n# Metrics\n\n" + catalog.describe(),
            tools=[*semantic_tools(catalog), *(knowledge_tools(knowledge) if knowledge else [])],
            sub_agents=sub_agents,
            before_agent_callback=start_step_count,
            before_model_callback=answer_on_last_step,
        )
        self.sessions = InMemorySessionService()
        self._recent: OrderedDict[tuple[str, str], None] = OrderedDict()
        # one question at a time per chat; an unused lock goes away by itself
        self._locks: WeakValueDictionary[tuple[str, str], asyncio.Lock] = WeakValueDictionary()
        self.runners = {"semantic": self._runner(self._app(APP, self.analyst))}
        if explorer is not None:
            # the API's "bigquery" engine talks to its own explorer, as a root agent
            self.explorer = explorer()
            self.runners["bigquery"] = self._runner(self._app(APP + "_explorer", self.explorer))
        if designer is not None:
            # the dashboard buttons go straight to the designer: no hop through the analyst
            self.runners["designer"] = self._runner(self._app(APP + "_designer", designer()))

    def _app(self, name: str, root: LlmAgent) -> App:
        # long chats: every 5 questions ADK summarizes the older turns, so the
        # prompt (and its cost) stops growing with the conversation
        return App(
            name=name,
            root_agent=root,
            events_compaction_config=EventsCompactionConfig(compaction_interval=5, overlap_size=1),
            # the analyst hands questions to the designer and the explorer: each agent
            # keeps its own cached prompt (models without explicit caching ignore it)
            context_cache_config=ContextCacheConfig(),
        )

    def _runner(self, app: App) -> Runner:
        return Runner(app=app, session_service=self.sessions, auto_create_session=True)

    async def _keep(self, app_name: str, session_id: str) -> None:
        """Remembers the session as the most recent and drops the oldest past MAX_SESSIONS."""
        key = (app_name, session_id)
        self._recent[key] = None
        self._recent.move_to_end(key)
        while len(self._recent) > MAX_SESSIONS:
            (old_app, old_id), _ = self._recent.popitem(last=False)
            await self.sessions.delete_session(app_name=old_app, user_id="workshop", session_id=old_id)

    @property
    def data_agent(self) -> bool:
        return self.explorer is not None

    async def ask(
        self,
        question: str,
        context: str = "",
        session_id: str = "default",
        engine: Engine = "semantic",
        on_step: Step | None = None,
    ) -> Answer:
        if not question.strip():
            raise ValueError("empty question")
        runner = self.runners.get(engine)
        if runner is None:
            raise ValueError(f"engine {engine} is not configured")
        # the sources of an answer live in the session: two questions at once would mix them
        lock = self._locks.setdefault((runner.app_name, session_id), asyncio.Lock())
        async with lock:
            return await self._answer(runner, question, context, session_id, engine, on_step)

    async def _answer(
        self,
        runner: Runner,
        question: str,
        context: str,
        session_id: str,
        engine: Engine,
        on_step: Step | None,
    ) -> Answer:
        await self._keep(runner.app_name, session_id)
        text = f"Context (what I am looking at): {context}\n\nQuestion: {question}" if context else question
        final = ""
        async for event in runner.run_async(
            user_id="workshop",
            session_id=session_id,
            new_message=types.Content(role="user", parts=[types.Part(text=text)]),
            state_delta={
                "queries": [],
                "delegated": False,
                "drafts": [],
                "terms": [],
            },  # fresh provenance for this question
            run_config=RunConfig(
                max_llm_calls=3 * MAX_STEPS,  # a hard stop above all the agents
                # the data agent tool is synchronous: run it in a thread, so one
                # exploratory question does not freeze every other chart and chat
                tool_thread_pool_config=ToolThreadPoolConfig(max_workers=8),
            ),
        ):
            if on_step is not None:
                for step in self.steps(event):
                    on_step(step)
            if event.is_final_response() and event.content and event.content.parts:
                final = "".join(p.text or "" for p in event.content.parts if not p.thought)
        session = await self.sessions.get_session(
            app_name=runner.app_name, user_id="workshop", session_id=session_id
        )
        state = session.state if session else {}
        queries = [QueryResult.model_validate(q) for q in state.get("queries", [])]
        return Answer(
            text=final,
            model=DATA_AGENT_MODEL if engine == "bigquery" else self.model_name,
            queries=queries,
            delegated=bool(state.get("delegated")) or engine == "bigquery",
            drafts=list(state.get("drafts", [])),
            terms=list(state.get("terms", [])),
        )

    def steps(self, event: Any) -> list[dict[str, str]]:
        """What an ADK event shows the person while they wait: one line per tool
        call, in business words."""
        out = []
        for call in event.get_function_calls() or []:
            text = describe_call(self.catalog, call.name, dict(call.args or {}))
            if text:
                out.append({"agent": event.author or "", "tool": call.name, "text": text})
        return out


def describe_call(catalog: Catalog, name: str, args: dict[str, Any]) -> str:
    """A tool call as a short sentence for the chat's progress list. Unknown
    tools get a generic line, so a new tool still shows that work goes on."""
    pub = catalog.public()

    def label(kind: str, ids: Any) -> str:
        ids = ids if isinstance(ids, list) else []
        names = [pub[kind].get(i, {}).get("label", i) for i in ids if isinstance(i, str)]
        return ", ".join(names) if len(names) <= 3 else f"{', '.join(names[:2])} and {len(names) - 2} more"

    match name:
        case "query_metrics":
            text = f"Querying {label('metrics', args.get('metrics')) or 'the metrics'}"
            if dims := label("dimensions", args.get("dimensions")):
                text += f" by {dims}"
            filters = args.get("filters")
            if isinstance(filters, dict) and filters:
                text += " for " + "; ".join(
                    f"{label('dimensions', [k])} {', '.join(map(str, v if isinstance(v, list) else [v]))}"
                    for k, v in filters.items()
                )
            return text + " (official metrics)"
        case "explain_term":
            return f"Reading “{str(args.get('term', ''))[:60]}” in the business glossary"
        case "list_metrics":
            return "Reading the metric definitions of the semantic layer"
        case "explorer":
            return "Handing the question to the explorer: no metric covers it"
        case "ask_data_agent":
            return "Asking the BigQuery data agent, which writes its own SQL (exploratory)"
        case "designer":
            return "Handing the request to the designer agent"
        case "list_dashboards":
            return "Looking at the dashboards that exist"
        case "check_dashboard":
            return "Checking that every chart compiles"
        case "save_draft":
            return f"Saving the draft {str(args.get('dashboard_id', '')).replace('_', ' ')}".rstrip()
    return f"Using the tool {name}"
