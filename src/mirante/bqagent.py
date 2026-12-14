"""Chat with the BigQuery data agent (Conversational Analytics API).

The data agent is a managed Google Cloud resource created by `mirante dw agent`.
It writes its own SQL, guided by the table descriptions, the glossary and the
verified queries compiled from our semantic layer.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from .agent import Answer, Turn
from .catalog import QueryResult


class DataAgent:
    def __init__(self, name: str):
        from google.cloud import geminidataanalytics_v1 as gda

        self.gda, self.name = gda, name
        self.parent = "/".join(name.split("/")[:4])  # projects/P/locations/L
        self.client = gda.DataChatServiceClient()
        self.model = "bigquery-data-agent"

    async def ask(self, question: str, context: str = "", history: list[Turn] | None = None) -> Answer:
        return await asyncio.to_thread(self._ask, question, context, history or [])

    def _ask(self, question: str, context: str, history: list[Turn]) -> Answer:
        gda = self.gda
        # Stateless chat: earlier questions go along so follow-ups make sense.
        messages = [
            gda.Message(user_message=gda.UserMessage(text=t.text)) for t in history if t.role == "user"
        ]
        text = f"{question}\n\n(Context: {context})" if context else question
        messages.append(gda.Message(user_message=gda.UserMessage(text=text)))
        request = gda.ChatRequest(
            parent=self.parent,
            messages=messages,
            data_agent_context=gda.DataAgentContext(data_agent=self.name),
        )
        answer, queries, sql, rows, columns = [], [], "", [], []
        for msg in self.client.chat(request=request):
            sm = msg.system_message
            if not sm:
                continue
            if sm.text and sm.text.text_type == gda.TextMessage.TextType.FINAL_RESPONSE:
                answer.append("".join(sm.text.parts))
            if sm.data:
                if sm.data.generated_sql:
                    sql = sm.data.generated_sql
                if sm.data.result and sm.data.result.data:
                    rows = [_plain(r) for r in sm.data.result.data]
                    columns = list(rows[0].keys()) if rows else []
            if sm.error and sm.error.text:
                raise RuntimeError(sm.error.text)
        if sql:
            queries.append(
                QueryResult(
                    model="bigquery-data-agent",
                    columns=columns,
                    rows=[list(r.values()) for r in rows][:200],
                    sql=sql,
                    source="bigquery",
                )
            )
        return Answer(text="\n".join(answer).strip() or "(no answer)", model=self.model, queries=queries)


def _plain(row: Any) -> dict:
    """A result row arrives as a protobuf Struct; make it plain JSON."""
    try:
        return dict(row)
    except TypeError:
        return json.loads(type(row).to_json(row))
