"""The one door to the numbers. The dashboard API, the MCP server and the
agent all call `Catalog.query`, so they can never disagree about what
"net revenue" means."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from .dashboard import Dashboard
from .semantic import Model, Request, RequestError
from .warehouse import Runner


class QueryResult(BaseModel):
    """A query's answer with its provenance."""

    model: str
    columns: list[str]
    rows: list[list[Any]]
    sql: str
    source: str
    bytes_processed: int = 0
    verified_query: str = ""  # the data agent reused this verified query (fast path)
    # dashboard filters this chart's model has no dimension for, so they did not apply
    ignored_filters: list[str] = []


def load_models(folder: str | Path, dataset: str) -> dict[str, Model]:
    """Reads models/*.yaml. Metric ids must be unique across models."""
    models: dict[str, Model] = {}
    seen: dict[str, str] = {}
    for f in sorted(Path(folder).glob("*.yaml")):
        m = Model.load(f, dataset)
        if m.name in models:
            raise ValueError(f"{f}: model {m.name!r} is defined twice")
        for metric in m.metrics:
            if metric in seen:
                raise ValueError(f"{f}: metric {metric!r} is already defined in model {seen[metric]!r}")
            seen[metric] = m.name
        models[m.name] = m
    if not models:
        raise ValueError(f"no models found in {folder}")
    return models


@dataclass
class Catalog:
    models: dict[str, Model]
    runner: Runner
    dashboards: dict[str, Dashboard] = field(default_factory=dict)

    def model(self, name: str = "") -> Model:
        if not name:  # the default model is "sales" when there is one
            return self.models.get("sales") or next(iter(self.models.values()))
        m = self.models.get(name)
        if m is None:
            raise RequestError(f"unknown model {name!r}; valid: {', '.join(self.models)}")
        return m

    def model_of_metric(self, metric: str) -> Model | None:
        return next((m for m in self.models.values() if metric in m.metrics), None)

    async def query(self, r: Request) -> QueryResult:
        # A request without a model goes to the model that owns its first metric.
        if not r.model and r.metrics and (owner := self.model_of_metric(r.metrics[0])):
            r = r.model_copy(update={"model": owner.name})
        m = self.model(r.model)
        q = m.compile(r)  # raises RequestError on unknown ids
        res = await self.runner.run(q)
        return QueryResult(
            model=m.name,
            columns=res.columns,
            rows=res.rows,
            sql=q.sql,
            source=self.runner.name,
            bytes_processed=res.bytes_processed,
        )

    def describe(self) -> str:
        """Every model in plain text, for an LLM."""
        return "\n\n".join(m.describe() for m in self.models.values())

    def public(self) -> dict:
        """Labels and formats of every metric and dimension, for the browser. No SQL."""
        out: dict[str, Any] = {"models": {}, "metrics": {}, "dimensions": {}, "questions": []}
        default = self.model()
        for m in [default, *(m for m in self.models.values() if m is not default)]:
            p = m.public()
            out["models"][m.name] = {"description": m.description}
            out["metrics"].update({k: {**v, "model": m.name} for k, v in p["metrics"].items()})
            for k, v in p["dimensions"].items():
                out["dimensions"].setdefault(k, v)
            out["questions"] += m.questions
        return out
