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
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, field_validator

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
    synonyms: tuple[str, ...] = ()
    # When set, the dimension only makes sense with these metrics (a return reason
    # exists only on returned lines, so a return rate by reason is always 100%).
    only_with: tuple[str, ...] = ()
    # A calendar dimension: charts split by it are drawn as a line, oldest first.
    time: bool = False
    # A DATE partition column that a filter on this dimension also bounds, so
    # BigQuery reads only those partitions: "year" or "month" (YYYY-MM) values.
    prune: str = ""
    prune_by: Literal["", "year", "month"] = ""


def prune_range(by: str, values: list) -> tuple[str, str] | None:
    """First and last day covered by year or YYYY-MM values, or None if a value
    does not parse (then the query still runs, only without pruning)."""
    days = []
    for v in values:
        m = re.fullmatch(r"(\d{4})(?:-(\d{2}))?", str(v).strip())
        if not m or (by == "month") != bool(m.group(2)):
            return None
        y = int(m.group(1))
        if not 1 <= y <= 9998:  # date() would fail; the query still runs, without pruning
            return None
        if by == "year":
            days += [date(y, 1, 1), date(y, 12, 31)]
        else:
            mo = int(m.group(2))
            if not 1 <= mo <= 12:
                return None
            nxt = date(y + mo // 12, mo % 12 + 1, 1)
            days += [date(y, mo, 1), nxt - timedelta(days=1)]
    return (min(days).isoformat(), max(days).isoformat()) if days else None


def _prune(id_: str, raw: Any) -> dict:
    if not raw:
        return {}
    if not isinstance(raw, dict) or raw.get("by") not in ("year", "month") or not raw.get("column"):
        raise ModelError(f"model: dimension {id_!r}: prune needs column and by (year or month)")
    return {"prune": str(raw["column"]), "prune_by": raw["by"]}


@dataclass(frozen=True)
class Metric:
    label: str
    sql: str
    format: Literal["number", "currency", "percent"] = "number"
    description: str = ""
    synonyms: tuple[str, ...] = ()
    # Business context for people and agents: how to read the number, caveats.
    notes: str = ""


class Request(BaseModel):
    """Asks for metrics, optionally split by dimensions and filtered. Ids only, never SQL."""

    model: str = Field(default="", description="model id (sales, inventory, nps); default: the first model")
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

    @field_validator("filters", mode="before")
    @classmethod
    def _values_as_text(cls, v: Any) -> Any:
        """A model often writes {"year": [2026]} or {"year": 2026}: read both as text."""
        if not isinstance(v, dict):
            return v
        return {k: [str(x) for x in (vals if isinstance(vals, list) else [vals])] for k, vals in v.items()}


@dataclass
class Query:
    """A compiled request."""

    sql: str
    params: list[tuple[str, str, list]]  # (name, "STRING" | "INT64", values)
    columns: list[str]
    dimensions: list[str] = field(default_factory=list)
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
    # Example business questions this model answers (shown as suggestions, sent to agents).
    questions: list[str] = field(default_factory=list)
    # Dashboards worth asking for, one click away in an empty chat: title and request.
    starters: list[dict[str, str]] = field(default_factory=list)
    # (question, request) pairs: verified queries for the data agent.
    examples: list[tuple[str, Request]] = field(default_factory=list)

    @classmethod
    def load(cls, path: str | Path, dataset: str = "workshop_dw") -> Model:
        return cls.parse(Path(path).read_text(), dataset)

    @classmethod
    def parse(cls, text: str, dataset: str = "workshop_dw") -> Model:
        """Parses a model. `{dataset}` in the source is replaced by the dataset name."""
        raw = yaml.safe_load(text) or {}
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", dataset):
            raise ModelError(f"invalid dataset name {dataset!r}")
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
                synonyms=tuple(d.get("synonyms", ())),
                only_with=tuple(d.get("only_with", ())),
                time=bool(d.get("time", False)),
                **_prune(id_, d.get("prune")),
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
                synonyms=tuple(m.get("synonyms", ())),
                notes=m.get("notes", ""),
            )
        model = cls(
            name=raw.get("name", "model"),
            source=raw["source"].strip().replace("{dataset}", dataset),
            metrics=mets,
            dimensions=dims,
            description=raw.get("description", ""),
            where=str(raw.get("where") or "").strip(),
            questions=list(raw.get("questions") or []),
            starters=[{"title": s["title"], "ask": s["ask"]} for s in raw.get("starters") or []],
        )
        for i, ex in enumerate(raw.get("examples") or []):
            try:
                req = Request(**{k: v for k, v in ex.items() if k != "question"})
                model.compile(req)  # an example that does not compile is a model error
            except (TypeError, ValueError, RequestError) as e:
                raise ModelError(f"model: examples[{i}]: {e}") from None
            model.examples.append((str(ex.get("question") or ""), req))
        return model

    def can_filter(self, id_: str, metrics: list[str]) -> bool:
        """Whether these metrics can be filtered by this dimension."""
        d = self.dimensions.get(id_)
        return d is not None and (not d.only_with or set(metrics) <= set(d.only_with))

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

        for id_ in [*r.dimensions, *(k for k, v in r.filters.items() if v)]:
            d = self.dimensions.get(id_)
            if d is not None and d.only_with and (bad := [m for m in r.metrics if m not in d.only_with]):
                raise RequestError(
                    f"dimension {id_!r} only works with metrics {', '.join(d.only_with)}; "
                    f"{', '.join(bad)} would be meaningless by it"
                )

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
            if d.prune and (span := prune_range(d.prune_by, params[-1][2])):
                # literal dates (built from parsed numbers, never from raw text) so BigQuery prunes partitions
                where.append(f"{d.prune} BETWEEN DATE '{span[0]}' AND DATE '{span[1]}'")

        q = Query(sql="", params=params, columns=cols, dimensions=list(r.dimensions))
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
            extra = f" Also called: {', '.join(m.synonyms)}." if m.synonyms else ""
            extra += f" Note: {m.notes}" if m.notes else ""
            lines.append(f"- {id_} ({m.label}, {m.format}): {m.description}{extra}")
        lines += ["", "Dimensions (group by or filter by):"]
        for id_ in sorted(self.dimensions):
            d = self.dimensions[id_]
            extra = f" Also called: {', '.join(d.synonyms)}." if d.synonyms else ""
            if d.only_with:
                extra += f" Only with metrics: {', '.join(d.only_with)}."
            lines.append(f"- {id_} ({d.label}, {d.type}): {d.description}{extra}")
        if self.questions:
            lines += ["", "Questions it answers, for example:", *[f"- {q}" for q in self.questions]]
        return "\n".join(lines)

    def public(self) -> dict:
        """What the browser may see: labels and formats, never SQL."""
        return {
            "name": self.name,
            "description": self.description,
            "questions": self.questions,
            "starters": self.starters,
            "metrics": {
                k: {"label": m.label, "format": m.format, "description": m.description}
                for k, m in self.metrics.items()
            },
            "dimensions": {
                k: {"label": d.label, "type": d.type, "description": d.description, "time": d.time}
                for k, d in self.dimensions.items()
            },
        }
