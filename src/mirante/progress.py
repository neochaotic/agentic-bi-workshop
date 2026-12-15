"""Tells the person what the agents are doing while they wait.

An ADK plugin sees every tool call of every agent in the app, so one place turns
them into short sentences. The chat reads them while the answer is on its way."""

from __future__ import annotations

from collections import OrderedDict
from typing import Any

from google.adk.plugins import BasePlugin
from google.adk.tools import BaseTool, ToolContext

from .catalog import Catalog

MAX_CHATS = 300
FIXED = {
    "explorer": "Asking the BigQuery data agent",
    "designer": "Designing the dashboard",
    "list_dashboards": "Looking at the dashboards that exist",
    "check_dashboard": "Checking that every chart runs",
    "save_draft": "Saving the draft",
}


class Progress(BasePlugin):
    def __init__(self, catalog: Catalog):
        super().__init__(name="progress")
        self._labels = {
            i: x.label
            for m in catalog.models.values()
            for i, x in (*m.dimensions.items(), *m.metrics.items())
        }
        self._steps: OrderedDict[str, list[str]] = OrderedDict()

    def start(self, session_id: str) -> None:
        self._steps[session_id] = []
        self._steps.move_to_end(session_id)
        while len(self._steps) > MAX_CHATS:
            self._steps.popitem(last=False)

    def steps(self, session_id: str) -> list[str]:
        return self._steps.get(session_id, [])

    async def before_tool_callback(
        self, *, tool: BaseTool, tool_args: dict[str, Any], tool_context: ToolContext
    ) -> None:
        steps = self._steps.get(tool_context.session.id)
        text = self.describe(tool.name, tool_args)
        if steps is not None and text and text not in steps:
            steps.append(text)

    def describe(self, tool: str, args: dict[str, Any]) -> str:
        """A short sentence for a tool call, or "" for one that is not worth showing."""
        if tool == "query_metrics":
            names = [self._labels.get(i, str(i)) for i in _list(args.get("metrics"))]
            by = [self._labels.get(i, str(i)) for i in _list(args.get("dimensions"))]
            shown = ", ".join(names[:2]) + (f" and {len(names) - 2} more" if len(names) > 2 else "")
            return f"Querying {shown}" + (f" by {', '.join(by).lower()}" if by else "")
        if tool == "explain_term":
            return f"Reading “{str(args.get('term', ''))[:60]}” in the business glossary"
        return FIXED.get(tool, "")


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []
