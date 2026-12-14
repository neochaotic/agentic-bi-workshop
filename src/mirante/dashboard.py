"""Dashboards written as YAML. A dashboard is a list of charts, and each chart
is a semantic Request plus how to draw it."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field

from .semantic import Model, Request

ID = re.compile(r"^[a-z][a-z0-9_-]{0,62}$")


class Filter(BaseModel):
    dimension: str
    label: str = ""
    default: list[str] = Field(default_factory=list)


class Chart(BaseModel):
    id: str
    title: str = ""
    model: str = Field(default="", description="semantic model; default: the dashboard's")
    type: Literal["kpi", "bar", "line", "table"]
    width: int = 12
    metrics: list[str]
    dimensions: list[str] = Field(default_factory=list)
    order_by: str = ""
    limit: int = 0
    ask: list[str] = Field(default_factory=list, description="suggested questions for the agent")

    def request(self, filters: dict[str, list[str]] | None = None, model: Model | None = None) -> Request:
        """The chart's request. Dashboard filters on dimensions its model lacks are dropped."""
        if model is not None and filters:
            filters = {k: v for k, v in filters.items() if k in model.dimensions}
        return Request(
            model=self.model,
            metrics=self.metrics,
            dimensions=self.dimensions,
            filters=filters or {},
            order_by=self.order_by,
            limit=self.limit,
        )


class Dashboard(BaseModel):
    id: str = ""
    title: str
    question: str = ""
    model: str
    filters: list[Filter] = Field(default_factory=list)
    charts: list[Chart] = Field(default_factory=list)
    # Written by the designer agent and not yet published by a person.
    draft: bool = False

    def chart(self, id_: str) -> Chart | None:
        return next((c for c in self.charts if c.id == id_), None)

    def validate_against(self, models: dict[str, Model]) -> None:
        """Every chart must compile against its model."""
        if self.model not in models:
            raise ValueError(f"dashboard {self.id}: unknown model {self.model!r}")
        for f in self.filters:
            d = next(
                (m.dimensions[f.dimension] for m in models.values() if f.dimension in m.dimensions), None
            )
            if d is None:
                raise ValueError(f"dashboard {self.id}: filter on unknown dimension {f.dimension!r}")
            f.label = f.label or d.label
        seen = set()
        for c in self.charts:
            where = f"dashboard {self.id}, chart {c.id!r}"
            if not ID.match(c.id) or c.id in seen:
                raise ValueError(f"{where}: id must be unique and snake_case")
            seen.add(c.id)
            c.model = c.model or self.model
            m = models.get(c.model)
            if m is None:
                raise ValueError(f"{where}: unknown model {c.model!r}")
            if not 1 <= c.width <= 12:
                c.width = 12
            if c.type in ("bar", "line") and len(c.dimensions) != 1:
                raise ValueError(f"{where}: a {c.type} chart needs exactly one dimension")
            if c.type in ("bar", "line"):
                formats = {m.metrics[x].format for x in c.metrics if x in m.metrics}
                if len(formats) > 1:
                    raise ValueError(
                        f"{where}: a {c.type} chart has one axis, so its metrics need one format; "
                        f"got {', '.join(sorted(formats))}: split it into two charts"
                    )
            try:
                m.compile(c.request())
            except ValueError as e:
                raise ValueError(f"{where}: {e}") from None


def load_dir(folder: str | Path, models: dict[str, Model]) -> dict[str, Dashboard]:
    out = {}
    for f in sorted(Path(folder).glob("*.yaml")):
        d = Dashboard.model_validate({**(yaml.safe_load(f.read_text()) or {}), "id": f.stem})
        d.validate_against(models)
        out[d.id] = d
    return out
