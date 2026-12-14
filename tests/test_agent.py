import pytest
from google.genai import types

from mirante.agent import MAX_STEPS, Agent


class Script:
    """A fake model: each call returns the next scripted content."""

    def __init__(self, *steps: types.Content):
        self.steps, self.seen = list(steps), []

    async def generate_content(self, *, model, contents, config):
        self.seen.append(list(contents))
        return types.GenerateContentResponse(candidates=[types.Candidate(content=self.steps.pop(0))])


def call(**args):
    return types.Content(
        role="model",
        parts=[types.Part(function_call=types.FunctionCall(id="1", name="query_metrics", args=args))],
    )


def text(t):
    return types.Content(role="model", parts=[types.Part(text=t)])


async def test_agent_answers_with_the_tools_numbers(catalog):
    llm = Script(
        call(metrics=["net_revenue"], dimensions=["category"], filters={"year": ["2026"]}), text("Jeans.")
    )
    ans = await Agent(llm, "fake", catalog).ask("top category?", "dashboard Store sales")
    assert ans.text == "Jeans." and len(ans.queries) == 1
    assert "p.category AS category" in ans.queries[0].sql  # the answer carries the SQL it ran
    sent = llm.seen[1][-1].parts[0].function_response
    assert sent.response["rows"] and sent.id == "1"


async def test_tool_errors_go_back_to_the_model(catalog):
    llm = Script(call(metrics=["profit"]), text("No profit metric."))
    await Agent(llm, "fake", catalog).ask("profit?")
    assert "valid:" in llm.seen[1][-1].parts[0].function_response.response["error"]


async def test_agent_stops_after_max_steps(catalog):
    llm = Script(*[call(metrics=["orders"]) for _ in range(MAX_STEPS + 1)])
    with pytest.raises(RuntimeError):
        await Agent(llm, "fake", catalog).ask("loop")
