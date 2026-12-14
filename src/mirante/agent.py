"""Answers questions with Gemini, using function calling. Its only tool is
`Catalog.query`, the same door the dashboards use, so an answer can always be
traced back to the SQL that produced it."""

from __future__ import annotations

from importlib.resources import files
from typing import Any, Literal, Protocol

from google.genai import types
from pydantic import BaseModel, ValidationError

from .catalog import Catalog, QueryResult
from .semantic import Request, RequestError

PROMPT = files("mirante").joinpath("prompt.md").read_text()
MAX_STEPS = 6  # model calls per question, so a loop cannot run up a bill


class Turn(BaseModel):
    role: Literal["user", "model"]
    text: str


class Answer(BaseModel):
    text: str
    model: str
    queries: list[QueryResult]
    # True when part of the answer came from the data agent (exploratory, not official metrics).
    delegated: bool = False


class LLM(Protocol):
    """The part of the Gemini client the agent uses (`client.aio.models`, or a fake in tests)."""

    async def generate_content(
        self, *, model: str, contents: list, config: Any
    ) -> types.GenerateContentResponse: ...


class Expert(Protocol):
    """Another agent this one can delegate to (the BigQuery data agent)."""

    async def ask(self, question: str, context: str = "", history: list[Turn] | None = None) -> Answer: ...


class Agent:
    """The semantic agent. With an `expert`, it also orchestrates: official metrics come
    from `query_metrics`, and questions the semantic model cannot answer go to the expert."""

    def __init__(self, llm: LLM, model: str, catalog: Catalog, expert: Expert | None = None):
        self.llm, self.model, self.catalog, self.expert = llm, model, catalog, expert

    @classmethod
    def from_env(cls, model: str, catalog: Catalog, expert: Expert | None = None) -> Agent:
        """Gemini API (GEMINI_API_KEY) or Vertex AI (GOOGLE_GENAI_USE_VERTEXAI=true + project and location)."""
        from google import genai

        return cls(genai.Client().aio.models, model, catalog, expert)

    async def ask(self, question: str, context: str = "", history: list[Turn] | None = None) -> Answer:
        if not question.strip():
            raise ValueError("empty question")
        contents: list[types.Content] = [
            types.Content(role=t.role, parts=[types.Part(text=t.text)]) for t in history or []
        ]
        text = f"Context (what I am looking at): {context}\n\nQuestion: {question}" if context else question
        contents.append(types.Content(role="user", parts=[types.Part(text=text)]))
        config = types.GenerateContentConfig(
            system_instruction=PROMPT,
            tools=[types.Tool(function_declarations=self._tools())],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        answer = Answer(text="", model=self.model, queries=[])
        for _ in range(MAX_STEPS):
            resp = await self.llm.generate_content(model=self.model, contents=contents, config=config)
            if not resp.candidates or resp.candidates[0].content is None:
                raise RuntimeError("model returned no answer")
            calls = resp.function_calls or []
            if not calls:
                answer.text = resp.text or ""
                return answer
            contents.append(resp.candidates[0].content)  # keep it as is: it may carry thought signatures
            parts = []
            for call in calls:
                part = types.Part.from_function_response(
                    name=call.name, response=await self._call(call, answer)
                )
                part.function_response.id = call.id
                parts.append(part)
            contents.append(types.Content(role="user", parts=parts))
        raise RuntimeError(f"no answer after {MAX_STEPS} steps; try a more specific question")

    async def _call(self, call: types.FunctionCall, answer: Answer) -> dict:
        if call.name == "ask_data_agent" and self.expert is not None:
            question = str((call.args or {}).get("question", "")).strip()
            if not question:
                return {"error": "question is required"}
            try:
                delegated = await self.expert.ask(question)
            except Exception as e:  # noqa: BLE001 - the model decides what to say about it
                return {"error": f"the data agent failed: {e}"}
            answer.queries += delegated.queries
            answer.delegated = True
            return {"answer": delegated.text, "sql": [q.sql for q in delegated.queries]}
        if call.name != "query_metrics":
            return {"error": f"unknown tool {call.name}"}
        try:
            res = await self.catalog.query(Request.model_validate(call.args or {}))
        except (RequestError, ValidationError) as e:
            return {"error": str(e)}  # names the valid ids, so the model can try again
        answer.queries.append(res)
        return {"columns": res.columns, "rows": res.rows}

    def _tools(self) -> list[types.FunctionDeclaration]:
        tools = [self._query_tool()]
        if self.expert is not None:
            tools.append(
                types.FunctionDeclaration(
                    name="ask_data_agent",
                    description="Ask the BigQuery data agent, which writes its own SQL over the whole warehouse. "
                    "Use it only for questions query_metrics cannot answer (for example single orders, products "
                    "or customers, or columns that are not metrics). Its numbers are exploratory, not official.",
                    parameters_json_schema={
                        "type": "object",
                        "properties": {
                            "question": {"type": "string", "description": "a self-contained question"}
                        },
                        "required": ["question"],
                    },
                )
            )
        return tools

    def _query_tool(self) -> types.FunctionDeclaration:
        return types.FunctionDeclaration(
            name="query_metrics",
            description="Compute business metrics, optionally grouped and filtered by dimensions. "
            "Pick the model that owns the metrics; one call uses one model. Returns columns and rows.\n\n"
            + self.catalog.describe(),
            parameters_json_schema=Request.model_json_schema(),
        )
