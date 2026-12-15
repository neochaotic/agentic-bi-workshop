"""The HTTP side (FastAPI): the JSON API the web app uses, the agent's chat
endpoint, the MCP endpoint and the built web app."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi import Request as HTTPRequest
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .agent import Agents, Answer
from .catalog import Catalog, QueryResult
from .dashboard import Step
from .designer import DraftError, Drafts
from .knowledge import Knowledge, Term
from .mcp_server import build_mcp
from .semantic import DEFAULT_LIMIT, Request, RequestError

log = logging.getLogger("mirante")


class ChartBody(BaseModel):
    model_config = ConfigDict(extra="forbid")  # the browser sends ids and values, never SQL
    filters: dict[str, list[str]] = Field(default_factory=dict)
    drill: list[Step] = Field(default_factory=list, description="the clicks down, from the chart in the YAML")


class ChartResult(QueryResult):
    """A chart's rows and how to read them: after a drill, a bar chart may come back as a line."""

    type: str
    ignored: list[str]  # page filters this chart cannot use, so the screen says so
    cut: bool  # there may be more rows than the chart's limit


class AskBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    engine: Literal["semantic", "bigquery", "designer"] = "semantic"
    question: str = Field(max_length=2000)
    # One ADK session per chat: the server keeps the conversation, the browser only names it.
    session_id: str = Field(default="default", pattern=r"^[A-Za-z0-9_-]{1,64}$")
    dashboard: str = ""
    chart: str | None = None
    filters: dict[str, list[str]] = Field(default_factory=dict)
    drill: list[Step] = Field(default_factory=list)
    member: str = Field(default="", max_length=300)  # the bar, point or row the question is about


CSRF_HEADER = "X-Mirante"


def create_app(
    catalog: Catalog,
    agents: Agents | None = None,
    web_dir: str | None = "web/dist",
    drafts: Drafts | None = None,
    knowledge: Knowledge | None = None,
) -> FastAPI:
    mcp_app = build_mcp(catalog).streamable_http_app(streamable_http_path="/", stateless_http=True)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        async with mcp_app.router.lifespan_context(mcp_app):
            yield

    app = FastAPI(title="Mirante BI", lifespan=lifespan)

    @app.middleware("http")
    async def same_app_only(request: HTTPRequest, call_next):
        # A page on another site can make the browser POST here (CSRF), but it
        # cannot add a custom header without our CORS consent, which we never give.
        if (
            request.method not in ("GET", "HEAD", "OPTIONS")
            and request.url.path.startswith("/api/")
            and request.headers.get(CSRF_HEADER) != "1"
        ):
            return JSONResponse(
                {"status": 403, "detail": f"missing the {CSRF_HEADER} header"}, status_code=403
            )
        return await call_next(request)

    @app.exception_handler(RequestError)
    async def bad_request(_: HTTPRequest, e: RequestError):
        return JSONResponse({"status": 400, "detail": str(e)}, status_code=400)

    @app.exception_handler(HTTPException)
    async def http_error(_: HTTPRequest, e: HTTPException):
        return JSONResponse({"status": e.status_code, "detail": e.detail}, status_code=e.status_code)

    def dashboard(id_: str):
        d = catalog.dashboards.get(id_)
        if d is None:
            raise HTTPException(404, "no such dashboard")
        return d

    @app.get("/api/info")
    def info():
        return {
            "source": catalog.runner.name,
            "agent": agents is not None,
            "agent_model": agents.model_name if agents else "",
            "data_agent": bool(agents and agents.data_agent),
            "explained": knowledge.explained() if knowledge else [],  # ids with a business term
        }

    @app.get("/api/model")
    def model():
        return catalog.public()

    @app.get("/api/terms/{name}")
    def term(name: str) -> Term:  # not async: the catalog client blocks, so it runs in a thread
        t = knowledge.term(name) if knowledge else None
        if t is None:
            raise HTTPException(404, "no such term")
        return t

    @app.get("/api/dashboards")
    def list_dashboards():
        return sorted(
            ({"id": k, "title": d.title, "draft": d.draft} for k, d in catalog.dashboards.items()),
            key=lambda x: (x["draft"], x["title"]),
        )

    def draft_action(id_: str, action: str):
        if drafts is None:
            raise HTTPException(503, "drafts are off")
        try:
            if action == "publish":
                drafts.publish(id_)
            else:
                drafts.discard(id_)
        except DraftError as e:
            raise HTTPException(409, str(e)) from None
        return {"id": id_, "status": "published" if action == "publish" else "discarded"}

    # A person publishes what the designer agent drafted. The workshop app has no
    # sign-in: in a real product this is where the reviewer's role is checked.
    @app.post("/api/dashboards/{id_}/publish")
    def publish(id_: str):
        return draft_action(id_, "publish")

    @app.delete("/api/dashboards/{id_}")
    def discard(id_: str):
        return draft_action(id_, "discard")

    @app.get("/api/dashboards/{id_}")
    def get_dashboard(id_: str):
        return dashboard(id_)

    @app.post("/api/dashboards/{id_}/charts/{chart_id}")
    async def query_chart(id_: str, chart_id: str, body: ChartBody) -> ChartResult:
        c = dashboard(id_).chart(chart_id)
        if c is None:
            raise HTTPException(404, "no such chart")
        try:
            if unknown := [
                k for k in body.filters if not any(k in m.dimensions for m in catalog.models.values())
            ]:
                raise RequestError(f"unknown filter dimension(s): {', '.join(unknown)}")
            m = catalog.model(c.model)
            view, members = c.drilled(body.drill, m)
            req = view.request(body.filters | members, m)
            res = await catalog.query(req)
            return ChartResult(
                **res.model_dump(),
                type=view.type,
                ignored=[k for k, v in body.filters.items() if v and k not in req.filters],
                cut=len(res.rows) >= (req.limit or DEFAULT_LIMIT),
            )
        except RequestError:
            raise
        except Exception as e:  # noqa: BLE001 - the warehouse failed
            log.warning("chart query failed: %s/%s: %s", id_, chart_id, e)
            raise HTTPException(502, f"query failed: {e}") from None

    values_cache: dict[str, list] = {}  # the warehouse does not change while the app runs

    @app.get("/api/dimensions/{dim}/values")
    async def dimension_values(dim: str):
        if dim in values_cache:
            return values_cache[dim]
        # the main model first, like the labels: it has members the others lack (Online, Anonymous)
        models = [catalog.model(), *catalog.models.values()]
        m = next((m for m in models if dim in m.dimensions), None)
        if m is None:
            raise HTTPException(404, "no such dimension")
        d = m.dimensions[dim]
        metric = d.only_with[0] if d.only_with else next(iter(m.metrics))
        res = await catalog.query(
            Request(model=m.name, metrics=[metric], dimensions=[dim], order_by=dim, limit=200)
        )
        values_cache[dim] = [row[0] for row in res.rows if row[0] is not None]
        return values_cache[dim]

    def agent_on(body: AskBody) -> Agents:
        off = (
            agents is None
            or {
                "semantic": False,
                "bigquery": not agents.data_agent,
                "designer": getattr(agents, "designer", None) is None,
            }[body.engine]
        )
        if off:
            hint = (
                "MIRANTE_DATA_AGENT"
                if body.engine == "bigquery"
                else "MIRANTE_AGENT_MODEL and a Gemini API key (GEMINI_API_KEY) or Vertex AI (GOOGLE_GENAI_USE_VERTEXAI=true)"
            )
            raise HTTPException(503, f"this agent is off: set {hint}, then restart")
        return agents

    @app.post("/api/ask")
    async def ask(body: AskBody) -> Answer:
        return await run(body, screen_context(catalog, body))

    streaming: dict[str, asyncio.Task] = {}  # the question each chat is waiting for

    @app.post("/api/ask/stream")
    async def ask_stream(body: AskBody):
        """The same answer as server-sent events: a `step` for each tool call while
        the agents work, then `answer` (or `error`), so the person sees progress."""
        # fail fast, as a plain HTTP error: an agent that is off, a drill that is not in the YAML
        agent_on(body)
        context = screen_context(catalog, body)
        queue: asyncio.Queue[tuple[str, object]] = asyncio.Queue()

        async def work() -> None:
            try:
                answer = await run(body, context, on_step=lambda step: queue.put_nowait(("step", step)))
                queue.put_nowait(("answer", answer.model_dump(mode="json")))
            except asyncio.CancelledError:  # a newer question took its place: close this stream too
                queue.put_nowait(("error", {"detail": "A newer question took its place."}))
                raise
            except HTTPException as e:
                queue.put_nowait(("error", {"detail": e.detail}))
            except Exception as e:  # noqa: BLE001
                queue.put_nowait(("error", {"detail": str(e)}))

        async def events():
            # a chat asks one thing at a time: if the last question is still running, its
            # connection was lost and nobody waits for it
            key = f"{body.engine}-{body.session_id}"
            if last := streaming.pop(key, None):
                last.cancel()
            task = streaming[key] = asyncio.create_task(work())
            try:
                while True:
                    try:
                        kind, data = await asyncio.wait_for(queue.get(), timeout=5)
                    except TimeoutError:
                        yield ": still working\n\n"  # keeps proxies from closing a quiet stream
                        continue
                    yield f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
                    if kind != "step":
                        return
            finally:
                task.cancel()  # no effect when it is done
                if streaming.get(key) is task:
                    del streaming[key]

        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
        )

    async def run(body: AskBody, context: str, on_step=None) -> Answer:
        a = agent_on(body)
        start = time.monotonic()
        try:
            answer = await a.ask(
                body.question,
                context,
                f"{body.engine}-{body.session_id}",
                body.engine,
                on_step=on_step,
            )
        except Exception as e:  # noqa: BLE001 - report any model failure to the screen
            log.warning("⚠️ question failed after %.1f s: %s", time.monotonic() - start, str(e)[:300])
            raise HTTPException(502, plain_error(e)) from None
        log.info(
            "💬 question answered in %.1f s (%s)", time.monotonic() - start, who_answered(body.engine, answer)
        )
        return answer

    app.mount("/mcp", mcp_app)

    if web_dir and Path(web_dir).is_dir():
        dist = Path(web_dir)
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):  # client routes fall back to index.html
            f = (dist / path).resolve()
            if path and f.is_file() and f.is_relative_to(dist.resolve()):
                return FileResponse(f)
            return FileResponse(dist / "index.html")
    elif web_dir:
        log.warning("web app not built in %s; serving the API only (run: make web)", web_dir)

    return app


def who_answered(engine: str, answer: Answer) -> str:
    """For the terminal line: which agents took part, e.g. "analyst + designer"."""
    if engine == "bigquery":
        return "data agent"
    if engine == "designer":
        return "designer"
    who = ["analyst"]
    if answer.delegated:
        who.append("explorer")
    if answer.drafts:
        who.append("designer")
    return " + ".join(who)


def plain_error(e: Exception) -> str:
    """A model failure in one sentence for the chat; the log has the rest."""
    text = str(e)
    if "RESOURCE_EXHAUSTED" in text or text.startswith("429"):
        return "The model is busy now. Wait a few seconds and ask again."
    return text.split(". {")[0][:300] or type(e).__name__


def screen_context(catalog: Catalog, b: AskBody) -> str:
    """Tells the model what the person is looking at. Written here from checked
    ids, so the browser cannot slip text into the prompt. Members and filter values
    come from the data: they go quoted and cut short."""
    d = catalog.dashboards.get(b.dashboard)
    if d is None:
        return ""
    parts = [f"dashboard {d.title}"]
    applies = None
    if b.chart and (c := d.chart(b.chart)):
        m = catalog.model(c.model)
        view, members = c.drilled(b.drill, m)
        parts.append(f"chart {c.title} (metrics {', '.join(view.metrics)}; by {', '.join(view.dimensions)})")
        parts += [f"inside {k} = {_quoted(v[0])}" for k, v in members.items()]
        if b.member and view.dimensions:
            parts.append(f"clicked {view.dimensions[0]} = {_quoted(b.member)}")
        applies = view.request(b.filters, m).filters
    for k in sorted(b.filters):
        if any(k in m.dimensions for m in catalog.models.values()) and b.filters[k]:
            note = "" if applies is None or k in applies else " (not applied to this chart)"
            parts.append(f"filter {k} = [{', '.join(_quoted(v) for v in b.filters[k][:20])}]{note}")
    return "; ".join(parts)


def _quoted(value: str) -> str:
    return json.dumps(value[:80], ensure_ascii=False)
