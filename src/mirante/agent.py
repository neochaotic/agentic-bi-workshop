"""The workshop's agents, built with the Agent Development Kit (ADK).

- `analyst`: answers in the chat. Official numbers come from the semantic layer
  (`query_metrics`); with a BigQuery data agent configured, it can also ask the
  `explorer` for questions the metrics do not cover, and says which numbers are which.
- `explorer`: talks to the BigQuery data agent through ADK's own DataAgentToolset.
  The "BigQuery data agent" engine in the chat runs it directly.

The tools write what they ran into the session state (`queries`), so every answer
can show its SQL.
"""

from __future__ import annotations

from importlib.resources import files
from typing import Any, Literal

from google.adk.agents import LlmAgent
from google.adk.agents.run_config import RunConfig
from google.adk.apps import App
from google.adk.models import BaseLlm
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.tools import AgentTool, BaseTool, FunctionTool, ToolContext
from google.genai import types
from pydantic import BaseModel, ValidationError

from .catalog import Catalog, QueryResult
from .semantic import Request, RequestError

PROMPT = files("mirante").joinpath("prompt.md").read_text()
EXPLORER_PROMPT = files("mirante").joinpath("explorer.md").read_text()
MAX_STEPS = 8  # model calls per agent and question; the last one must answer
APP = "mirante"
DATA_AGENT_MODEL = "bigquery-data-agent"

Engine = Literal["semantic", "bigquery"]


class Answer(BaseModel):
    text: str
    model: str
    queries: list[QueryResult]
    # True when part of the answer came from the data agent (exploratory, not official metrics).
    delegated: bool = False


def _record(tool_context: ToolContext, result: QueryResult, delegated: bool = False) -> None:
    # Assign a new list: ADK tracks state changes by assignment, and AgentTool
    # carries the explorer's changes back to the analyst's session.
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
        _record(tool_context, res)
        return {"columns": res.columns, "rows": res.rows}

    def list_metrics() -> str:
        """Lists the models with their metrics, dimensions, synonyms and example questions."""
        return catalog.describe()

    return [FunctionTool(query_metrics), FunctionTool(list_metrics)]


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


def record_data_agent(
    tool: BaseTool, args: dict[str, Any], tool_context: ToolContext, tool_response: Any
) -> None:
    if tool.name != "ask_data_agent" or not isinstance(tool_response, dict):
        return
    sql, columns, rows = "", [], []
    for step in tool_response.get("response") or []:
        if not isinstance(step, dict):
            continue
        sql = (step.get("data") or {}).get("generatedSql") or sql
        if got := step.get("Data Retrieved"):
            columns, rows = got.get("headers") or [], got.get("rows") or []
    if sql:
        res = QueryResult(
            model=DATA_AGENT_MODEL, columns=columns, rows=rows, sql=sql, source="bigquery", bytes_processed=0
        )
        _record(tool_context, res, delegated=True)
    return


def answer_on_last_step(callback_context: Any, llm_request: Any) -> None:
    """On an agent's last allowed model call, take the tools away so it answers
    with what it has, instead of failing with "too many calls"."""
    n = callback_context.state.get("temp:llm_calls", 0) + 1
    callback_context.state["temp:llm_calls"] = n
    if n >= MAX_STEPS:
        llm_request.config.tools = None
        llm_request.tools_dict.clear()
        llm_request.contents.append(
            types.Content(
                role="user", parts=[types.Part(text="Answer now with the numbers you already have.")]
            )
        )


class Agents:
    """Builds the ADK agents and runs one question in a session."""

    def __init__(
        self,
        model: str | BaseLlm,
        catalog: Catalog,
        data_agent: str | None = None,
        *,
        explorer_tools: tuple[list, Any, Any] | None = None,
    ):
        self.model_name = model if isinstance(model, str) else model.model
        self.catalog = catalog
        tools: list = semantic_tools(catalog)
        self.explorer: LlmAgent | None = None
        if data_agent or explorer_tools:
            toolset, before, after = explorer_tools or data_agent_tools(data_agent or "")
            self.explorer = LlmAgent(
                name="explorer",
                model=model,
                description="Explores the warehouse through the BigQuery data agent, which writes its own SQL. "
                "Use it only for questions the official metrics cannot answer. Its numbers are exploratory.",
                instruction=lambda _ctx: EXPLORER_PROMPT,  # a provider: no {placeholder} templating
                tools=toolset,
                before_tool_callback=before,
                before_model_callback=answer_on_last_step,
                after_tool_callback=after,
            )
            tools.append(AgentTool(agent=self.explorer))
        self.analyst = LlmAgent(
            name="analyst",
            model=model,
            description="Answers business questions with the official metrics.",
            instruction=lambda _ctx: PROMPT + "\n\n# Metrics\n\n" + catalog.describe(),
            tools=tools,
            before_model_callback=answer_on_last_step,
        )
        self.sessions = InMemorySessionService()
        self.runners = {"semantic": self._runner(App(name=APP, root_agent=self.analyst))}
        if self.explorer is not None:
            self.runners["bigquery"] = self._runner(App(name=APP + "_explorer", root_agent=self.explorer))

    def _runner(self, app: App) -> Runner:
        return Runner(app=app, session_service=self.sessions, auto_create_session=True)

    @property
    def data_agent(self) -> bool:
        return self.explorer is not None

    async def ask(
        self, question: str, context: str = "", session_id: str = "default", engine: Engine = "semantic"
    ) -> Answer:
        if not question.strip():
            raise ValueError("empty question")
        runner = self.runners.get(engine)
        if runner is None:
            raise ValueError(f"engine {engine} is not configured")
        text = f"Context (what I am looking at): {context}\n\nQuestion: {question}" if context else question
        final = ""
        async for event in runner.run_async(
            user_id="workshop",
            session_id=session_id,
            new_message=types.Content(role="user", parts=[types.Part(text=text)]),
            state_delta={"queries": [], "delegated": False},  # fresh provenance for this question
            run_config=RunConfig(max_llm_calls=3 * MAX_STEPS),  # a hard stop above both agents,
        ):
            if event.is_final_response() and event.content and event.content.parts:
                final = "".join(p.text or "" for p in event.content.parts if not p.thought)
        session = await self.sessions.get_session(
            app_name=runner.app_name, user_id="workshop", session_id=session_id
        )
        state = session.state if session else {}
        queries = [QueryResult.model_validate(q) for q in state.get("queries", [])]
        return Answer(
            text=final,
            model=self.model_name if engine == "semantic" else DATA_AGENT_MODEL,
            queries=queries,
            delegated=bool(state.get("delegated")) or engine == "bigquery",
        )
