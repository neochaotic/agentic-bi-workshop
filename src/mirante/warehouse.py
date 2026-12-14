"""Runs compiled queries. BigQuery is the real one; Sample makes up
deterministic numbers so the app runs with no cloud account."""

from __future__ import annotations

import asyncio
import decimal
import hashlib
import itertools
from dataclasses import dataclass, field
from typing import Any, Protocol

from .semantic import Query


@dataclass
class Result:
    columns: list[str]
    rows: list[list[Any]] = field(default_factory=list)
    bytes_processed: int = 0


class Runner(Protocol):
    name: str

    async def run(self, q: Query) -> Result: ...


class BigQuery:
    """Runs queries in BigQuery, billed to `project`."""

    name = "bigquery"

    def __init__(self, project: str, max_bytes: int = 2 << 30, timeout: float = 30):
        if not project:
            raise ValueError("set GOOGLE_CLOUD_PROJECT to the project that pays for the queries")
        from google.cloud import bigquery

        self._bq = bigquery
        self.client = bigquery.Client(project=project)
        self.max_bytes, self.timeout = max_bytes, timeout

    async def run(self, q: Query) -> Result:
        return await asyncio.to_thread(self._run, q)

    def _run(self, q: Query) -> Result:
        bq = self._bq
        cfg = bq.QueryJobConfig(
            maximum_bytes_billed=self.max_bytes,  # a safety net against an expensive query
            query_parameters=[bq.ArrayQueryParameter(name, typ, values) for name, typ, values in q.params],
        )
        job = self.client.query(q.sql, job_config=cfg)
        rows = [[_plain(v) for v in row.values()] for row in job.result(timeout=self.timeout)]
        return Result(columns=q.columns, rows=rows, bytes_processed=job.total_bytes_processed or 0)


def _plain(v: Any) -> Any:
    return float(v) if isinstance(v, decimal.Decimal) else v


MEMBERS = {
    "year": ["2023", "2024", "2025"],
    "month": [f"{m:02d}" for m in range(1, 13)],
    "category": [
        "Outerwear & Coats",
        "Jeans",
        "Sweaters",
        "Suits & Sport Coats",
        "Swim",
        "Fashion Hoodies & Sweatshirts",
        "Sleep & Lounge",
        "Accessories",
        "Tops & Tees",
        "Active",
    ],
    "department": ["Women", "Men"],
    "brand": [
        "Calvin Klein",
        "Carhartt",
        "Columbia",
        "Diesel",
        "Levi's",
        "Nike",
        "Quiksilver",
        "Tommy Hilfiger",
    ],
    "country": [
        "China",
        "United States",
        "Brasil",
        "South Korea",
        "France",
        "United Kingdom",
        "Germany",
        "Spain",
        "Japan",
        "Australia",
    ],
    "traffic_source": ["Search", "Organic", "Facebook", "Email", "Display"],
}


def _noise(key: str, salt: str) -> float:
    return int(hashlib.sha256((key + salt).encode()).hexdigest()[:8], 16) % 1000 / 1000


class Sample:
    """Invents plausible numbers that never change for the same query."""

    name = "sample"

    async def run(self, q: Query) -> Result:
        dims = [c for c in q.columns if c in MEMBERS]
        mets = [c for c in q.columns if c not in MEMBERS]
        filters = {name.removeprefix("f_"): [str(v) for v in values] for name, _, values in q.params}
        year = filters["year"][0] if len(filters.get("year", [])) == 1 else "2025"

        lists = []
        for d in dims:
            ms = [f"{year}-{m}" for m in MEMBERS["month"]] if d == "month" else MEMBERS[d]
            if d in filters:
                ms = [m for m in ms if m in filters[d]]
            lists.append(ms)
        salt = repr(sorted(filters.items()))
        res = Result(columns=q.columns)
        for combo in itertools.product(*lists):
            scale = 1.0
            for d in dims:
                scale /= len(MEMBERS[d])
            key = "|".join(combo) + salt
            orders = round(120_000 * scale * (0.6 + _noise(key, "o")))
            row: list[Any] = [int(v) if d == "year" else v for d, v in zip(dims, combo)]
            row += [_metric(m, orders, key) for m in mets]
            res.rows.append(row)
        if q.order_by in q.columns:
            i = q.columns.index(q.order_by)
            res.rows.sort(key=lambda r: r[i], reverse=q.desc)
        res.rows = res.rows[: q.limit]
        return res


def _metric(m: str, orders: float, key: str) -> Any:
    aov = 85 + 40 * _noise(key, "a")
    match m:
        case "orders":
            return int(orders)
        case "customers":
            return int(orders * 0.83)
        case "items_sold":
            return int(orders * 1.45)
        case "avg_order_value":
            return round(aov, 2)
        case "return_rate":
            return round(0.08 + 0.05 * _noise(key, "r"), 4)
        case _:  # revenue and any metric added in the workshop
            return round(orders * aov, 2)
