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
        try:
            result = job.result(timeout=self.timeout)
        except Exception:
            job.cancel()  # stop waiting and stop the job, so it is not billed further
            raise
        rows = [[_plain(v) for v in row.values()] for row in result]
        return Result(columns=q.columns, rows=rows, bytes_processed=job.total_bytes_processed or 0)


def _plain(v: Any) -> Any:
    if isinstance(v, decimal.Decimal):
        return float(v)
    if isinstance(v, int) and not isinstance(v, bool) and abs(v) > 2**53:
        return str(v)  # ids like order_id: JSON and JavaScript would round them
    return v


MEMBERS = {
    "year": ["2024", "2025", "2026"],
    "quarter": [f"2026-Q{q}" for q in range(1, 5)],
    "season_event": ["Regular day", "Black Friday", "Christmas", "Mother's Day", "Back to School"],
    "channel": ["Store", "Website", "App"],
    "store": [
        "Maré São Paulo Center",
        "Maré Rio de Janeiro Center",
        "Maré Recife Center",
        "Maré Curitiba Mall",
        "Maré Salvador Center",
        "Maré Porto Alegre Mall",
        "Maré Brasília Center",
        "Maré Online",
        "Maré App",
    ],
    "region": ["Southeast", "South", "Northeast", "Center-West", "North", "Online"],
    "customer_region": ["Southeast", "South", "Northeast", "Center-West", "North", "Anonymous"],
    "state": ["SP", "RJ", "MG", "PR", "RS", "BA", "PE", "DF"],
    "category": ["Electronics", "Home", "Fashion", "Beauty", "Sports", "Toys"],
    "loyalty_tier": ["Basic", "Silver", "Gold", "Platinum"],
    "age_band": ["18-24", "25-34", "35-44", "45-59", "60+"],
    "payment_method": ["Credit card", "Pix", "Debit card", "Gift card"],
    "return_reason": ["Wrong size", "Changed mind", "Defective"],
    "topic": ["Delivery", "Returns", "Price", "Product availability", "Store service"],
}


def _noise(key: str, salt: str) -> float:
    return int(hashlib.sha256((key + salt).encode()).hexdigest()[:8], 16) % 1000 / 1000


class Sample:
    """Invents plausible numbers that never change for the same query."""

    name = "sample"

    async def run(self, q: Query) -> Result:
        dims = q.dimensions
        mets = q.columns[len(dims) :]
        filters = {name.removeprefix("f_"): [str(v) for v in values] for name, _, values in q.params}
        year = filters["year"][0] if len(filters.get("year", [])) == 1 else "2025"

        lists = []
        for d in dims:
            if d == "month":
                ms = [f"{year}-{m:02d}" for m in range(1, 13 if year != "2026" else 12)]
            elif d == "week":
                ms = [f"{year}-{m:02d}-01" for m in range(1, 12)]
            else:
                ms = MEMBERS.get(d, [f"{d} {i}" for i in "ABCDEF"])
            if d in filters:
                ms = [m for m in ms if m in filters[d]]
            lists.append(ms)
        salt = repr(sorted(filters.items()))
        res = Result(columns=q.columns)
        for combo in itertools.product(*lists):
            scale = 1.0
            for ms in lists:
                scale /= max(len(ms), 1)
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
    """A plausible value for any metric, guessed from its id."""
    ticket = 180 + 90 * _noise(key, "a")
    n = _noise(key, m)
    if m == "nps":
        return round(35 + 30 * n, 1)
    if m == "average_score":
        return round(7.5 + n, 2)
    if m.endswith(("_rate", "_pct", "_share")):
        return round(
            {"gross_margin_pct": 0.3, "return_rate": 0.05, "stockout_rate": 0.03}.get(m, 0.1) * (0.6 + n), 4
        )
    if m in ("orders", "responses", "customers"):
        return int(orders * (0.05 if m == "responses" else 1))
    if m == "units_per_order":  # before the units totals below
        return round(1.8 + 0.6 * n, 2)
    if m.startswith("units") or m.endswith("_days"):
        return int(orders * 2.1 * (0.8 + 0.4 * n))
    if m == "average_ticket":
        return round(ticket, 2)
    if m == "on_hand_units":
        return round(10 + 20 * n, 1)
    # money: revenue, margin, discounts, refunds...
    share = {"gross_margin": 0.3, "discount_amount": 0.08, "refunds": 0.04, "gross_amount": 1.1}.get(m, 1.0)
    return round(orders * ticket * share, 2)
