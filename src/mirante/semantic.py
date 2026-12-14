"""The workshop's tiny semantic layer.

A model is a YAML file that names business metrics and dimensions and gives
each one a plain SQL expression. Dashboards, the HTTP API, the MCP server and
the agent all ask for numbers by NAME ("revenue by category"), and this module
turns that request into one SQL statement. Because there is only one path from
a name to SQL, the number in a chart and the number the agent says are always
the same.

It is deliberately simple: one source (a table or a join), GROUP BY over the
requested dimensions, IN filters, ORDER BY and LIMIT.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field

ID = re.compile(r"^[a-z][a-z0-9_]{0,62}$")
DEFAULT_LIMIT = 100
MAX_LIMIT = 1000


class ModelError(ValueError):
    """A model file is invalid."""


class RequestError(ValueError):
    """A request names something the model does not have."""


@dataclass(frozen=True)
class Dimension:
    label: str
    sql: str
    type: Literal["string", "int"] = "string"
    description: str = ""


@dataclass(frozen=True)
class Metric:
    label: str
    sql: str
    format: Literal["number", "currency", "percent"] = "number"
    description: str = ""


class Request(BaseModel):
    """Asks for metrics, optionally split by dimensions and filtered. Ids only, never SQL."""

    metrics: list[str] = Field(description='metric ids to compute, e.g. ["revenue"]')
    dimensions: list[str] = Field(
        default_factory=list, description='dimension ids to group by, e.g. ["category"]'
    )
    filters: dict[str, list[str]] = Field(
        default_factory=dict, description='dimension id -> allowed values, e.g. {"year": ["2025"]}'
    )
    order_by: str = Field(
        default="", description="a requested metric or dimension id; prefix - for descending"
    )
    limit: int = Field(default=0, description="max rows, default 100, at most 1000")


@dataclass
class Query:
    """A compiled request."""

    sql: str
    params: list[tuple[str, str, list]]  # (name, "STRING" | "INT64", values)
    columns: list[str]
    # Repeated for runners that do not run SQL (the sample runner).
    order_by: str = ""
    desc: bool = False
    limit: int = DEFAULT_LIMIT


@dataclass
class Model:
    name: str
    source: str
    metrics: dict[str, Metric]
    dimensions: dict[str, Dimension] = field(default_factory=dict)
    description: str = ""
    where: str = ""

    @classmethod
    def load(cls, path: str | Path) -> Model:
        return cls.parse(Path(path).read_text())

    @classmethod
    def parse(cls, text: str) -> Model:
        raw = yaml.safe_load(text) or {}
        if not str(raw.get("source", "")).strip():
            raise ModelError("model: source is required")
        if not raw.get("metrics"):
            raise ModelError("model: at least one metric is required")
        dims: dict[str, Dimension] = {}
        for id_, d in (raw.get("dimensions") or {}).items():
            if not ID.match(id_):
                raise ModelError(f"model: dimension id {id_!r} must be snake_case")
            if not str(d.get("sql", "")).strip():
                raise ModelError(f"model: dimension {id_!r} has no sql")
            if d.get("type", "string") not in ("string", "int"):
                raise ModelError(f"model: dimension {id_!r}: type must be string or int")
            dims[id_] = Dimension(
                label=d.get("label", id_),
                sql=d["sql"],
                type=d.get("type", "string"),
                description=d.get("description", ""),
            )
        mets: dict[str, Metric] = {}
        for id_, m in raw["metrics"].items():
            if not ID.match(id_):
                raise ModelError(f"model: metric id {id_!r} must be snake_case")
            if id_ in dims:
                raise ModelError(f"model: {id_!r} is both a metric and a dimension")
            if not str(m.get("sql", "")).strip():
                raise ModelError(f"model: metric {id_!r} has no sql")
            mets[id_] = Metric(
                label=m.get("label", id_),
                sql=m["sql"],
                format=m.get("format", "number"),
                description=m.get("description", ""),
            )
        return cls(
            name=raw.get("name", "model"),
            source=raw["source"].strip(),
            metrics=mets,
            dimensions=dims,
            description=raw.get("description", ""),
            where=str(raw.get("where") or "").strip(),
        )

    def compile(self, r: Request) -> Query:
        """Turns a request into SQL. Errors name the valid choices, so an agent can correct itself."""
        if not r.metrics:
            raise RequestError("ask for at least one metric")
        select, group, cols = [], [], []
        for i, id_ in enumerate(r.dimensions, 1):
            d = self.dimensions.get(id_)
            if d is None:
                raise RequestError(f"unknown dimension {id_!r}; valid: {', '.join(sorted(self.dimensions))}")
            select.append(f"{d.sql} AS {id_}")
            group.append(str(i))
            cols.append(id_)
        for id_ in r.metrics:
            m = self.metrics.get(id_)
            if m is None:
                raise RequestError(f"unknown metric {id_!r}; valid: {', '.join(sorted(self.metrics))}")
            select.append(f"{m.sql} AS {id_}")
            cols.append(id_)

        where = [f"({self.where})"] if self.where else []
        params = []
        for id_ in sorted(r.filters):  # stable SQL text, easier to read and test
            values = r.filters[id_]
            if not values:
                continue
            d = self.dimensions.get(id_)
            if d is None:
                raise RequestError(
                    f"unknown filter dimension {id_!r}; valid: {', '.join(sorted(self.dimensions))}"
                )
            name = f"f_{id_}"
            if d.type == "int":
                try:
                    typed: list = [int(v.strip()) for v in values]
                except ValueError:
                    raise RequestError(f"filter {id_!r} expects whole numbers, got {values}") from None
                params.append((name, "INT64", typed))
            else:
                params.append((name, "STRING", list(values)))
            where.append(f"{d.sql} IN UNNEST(@{name})")

        q = Query(sql="", params=params, columns=cols)
        sql = "SELECT\n  " + ",\n  ".join(select) + f"\nFROM {self.source}"
        if where:
            sql += "\nWHERE " + "\n  AND ".join(where)
        if group:
            sql += "\nGROUP BY " + ", ".join(group)
        if r.order_by:
            id_, desc = r.order_by.removeprefix("-"), r.order_by.startswith("-")
            if id_ not in cols:
                raise RequestError(
                    f"order_by {id_!r} must be one of the requested columns: {', '.join(cols)}"
                )
            sql += f"\nORDER BY {id_} {'DESC' if desc else 'ASC'}"
            q.order_by, q.desc = id_, desc
        elif r.dimensions:
            sql += "\nORDER BY 1"
            q.order_by = cols[0]
        q.limit = min(r.limit if r.limit > 0 else DEFAULT_LIMIT, MAX_LIMIT)
        q.sql = sql + f"\nLIMIT {q.limit}"
        return q

    def describe(self) -> str:
        """The metrics and dimensions in plain text, for an LLM."""
        lines = [f"Model {self.name!r}: {self.description}", "", "Metrics:"]
        for id_ in sorted(self.metrics):
            m = self.metrics[id_]
            lines.append(f"- {id_} ({m.label}, {m.format}): {m.description}")
        lines += ["", "Dimensions (group by or filter by):"]
        for id_ in sorted(self.dimensions):
            d = self.dimensions[id_]
            lines.append(f"- {id_} ({d.label}): {d.description}")
        return "\n".join(lines)

    def public(self) -> dict:
        """What the browser may see: labels and formats, never SQL."""
        return {
            "name": self.name,
            "description": self.description,
            "metrics": {
                k: {"label": m.label, "format": m.format, "description": m.description}
                for k, m in self.metrics.items()
            },
            "dimensions": {
                k: {"label": d.label, "type": d.type, "description": d.description}
                for k, d in self.dimensions.items()
            },
        }
