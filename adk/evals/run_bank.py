"""Asks every question of question_bank.yaml to a running Mirante app and writes
a Markdown report: the answer, how long it took, which engine answered, and
the SQL count. A person (or a judge) then compares each answer with `expect`.

    uv run python adk/evals/run_bank.py                       # http://localhost:8080
    uv run python adk/evals/run_bank.py --url http://localhost:8090 --engine bigquery
"""

from __future__ import annotations

import argparse
import time
import uuid
from pathlib import Path

import httpx
import yaml

HERE = Path(__file__).parent


def ask(client: httpx.Client, question: str, session: str, engine: str, context: dict) -> tuple[dict, float]:
    t0 = time.monotonic()
    body = {"question": question, "session_id": session, "engine": engine, "dashboard": "", "filters": {}}
    body.update(context)  # dashboard, chart and filters, as if asked from a chart
    try:
        r = client.post("/api/ask", json=body, headers={"X-Mirante": "1"})
    except httpx.HTTPError as e:  # a timeout or a dropped connection: note it and go on
        return {"text": f"no answer: {type(e).__name__}", "queries": []}, time.monotonic() - t0
    took = time.monotonic() - t0
    body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if r.status_code != 200:
        body = {"text": f"HTTP {r.status_code}: {body.get('detail', r.text[:300])}", "queries": []}
    return body, took


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--url", default="http://localhost:8080")
    p.add_argument("--engine", default="semantic", choices=["semantic", "bigquery"])
    p.add_argument("--only", default="", help="comma-separated kinds, e.g. why,exploratory")
    p.add_argument("--out", default="bank-report.md")
    args = p.parse_args()

    bank = yaml.safe_load((HERE / "question_bank.yaml").read_text())
    kinds = set(filter(None, args.only.split(",")))
    lines = [f"# Question bank, engine {args.engine}", ""]
    with httpx.Client(base_url=args.url, timeout=300) as client:
        for i, item in enumerate(bank, 1):
            if kinds and item["kind"] not in kinds:
                continue
            session = uuid.uuid4().hex  # each item starts a fresh conversation
            for n, question in enumerate([item["question"], *item.get("then", [])]):
                body, took = ask(client, question, session, args.engine, item.get("context") or {})
                tag = "exploratory" if body.get("delegated") else "official"
                sqls = len(body.get("queries") or [])
                head = f"## {i}. [{item['kind']}] {question}" if n == 0 else f"### then: {question}"
                lines += [
                    head,
                    "",
                    f"*{took:.0f} s, {tag}, {sqls} queries*",
                    "",
                    body.get("text", "").strip(),
                    "",
                ]
                if body.get("drafts"):
                    lines += [f"Drafts: {', '.join(body['drafts'])}", ""]
                print(f"{i:>2} {took:5.0f}s {tag:<11} {question[:70]}")
            lines += [f"**Expect:** {item['expect']}", ""]
            Path(args.out).write_text("\n".join(lines))  # keep what we have, question by question
    Path(args.out).write_text("\n".join(lines))
    print(f"report: {args.out}")


if __name__ == "__main__":
    main()
