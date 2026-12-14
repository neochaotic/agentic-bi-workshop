"""The one door to the numbers. The dashboard API, the MCP server and the
agent all call `Catalog.query`, so they can never disagree about what
"revenue" means."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

from .dashboard import Dashboard
from .semantic import Model, Request
from .warehouse import Runner


class QueryResult(BaseModel):
    """A query's answer with its provenance."""

    columns: list[str]
    rows: list[list[Any]]
    sql: str
    source: str
    bytes_processed: int = 0


@dataclass
class Catalog:
    model: Model
    runner: Runner
    dashboards: dict[str, Dashboard] = field(default_factory=dict)

    async def query(self, r: Request) -> QueryResult:
        q = self.model.compile(r)  # raises RequestError on unknown ids
        res = await self.runner.run(q)
        return QueryResult(
            columns=res.columns,
            rows=res.rows,
            sql=q.sql,
            source=self.runner.name,
            bytes_processed=res.bytes_processed,
        )
