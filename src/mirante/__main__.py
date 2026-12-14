"""Command line.

    mirante            serve the web app, the API and MCP on :8080
    mirante mcp        serve MCP over stdio (desktop assistants, Gemini CLI, IDEs)
    mirante sql        print the SQL of every chart, without running it

Environment:
    MIRANTE_SOURCE        "bigquery" (default) or "sample" (made-up numbers, no cloud)
    GOOGLE_CLOUD_PROJECT  the project that pays for BigQuery queries
    MIRANTE_AGENT_MODEL   Gemini model id; the agent is off when empty
    GEMINI_API_KEY        or GOOGLE_GENAI_USE_VERTEXAI=true + GOOGLE_CLOUD_LOCATION
"""

from __future__ import annotations

import argparse
import os
import sys

from .catalog import Catalog
from .dashboard import load_dir
from .semantic import Model
from .warehouse import BigQuery, Sample


def build_catalog(model_path: str, dash_dir: str, source: str | None = None) -> Catalog:
    model = Model.load(model_path)
    dashboards = load_dir(dash_dir, {model.name: model})
    match source or os.getenv("MIRANTE_SOURCE", "bigquery"):
        case "sample":
            runner = Sample()
        case "bigquery":
            runner = BigQuery(os.getenv("GOOGLE_CLOUD_PROJECT", ""))
        case other:
            raise SystemExit(f"MIRANTE_SOURCE must be bigquery or sample, got {other!r}")
    return Catalog(model=model, runner=runner, dashboards=dashboards)


def main() -> None:
    p = argparse.ArgumentParser(prog="mirante")
    p.add_argument("command", nargs="?", default="serve", choices=["serve", "mcp", "sql"])
    p.add_argument("--model", default="models/sales.yaml")
    p.add_argument("--dashboards", default="dashboards")
    p.add_argument("--web", default="web/dist", help="built web app; empty for API only")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=int(os.getenv("PORT", "8080")))
    a = p.parse_args()

    if a.command == "sql":
        cat = build_catalog(a.model, a.dashboards, source="sample")
        for d in cat.dashboards.values():
            defaults = {f.dimension: f.default for f in d.filters if f.default}
            for c in d.charts:
                print(f"-- {d.id} / {c.id}\n{cat.model.compile(c.request(defaults)).sql};\n")
        return

    cat = build_catalog(a.model, a.dashboards)
    if a.command == "mcp":
        from .mcp_server import build_mcp

        build_mcp(cat).run("stdio")
        return

    import uvicorn

    from .agent import Agent
    from .app import create_app

    model = os.getenv("MIRANTE_AGENT_MODEL")
    agent = Agent.from_env(model, cat) if model else None
    print(
        f"Mirante BI on http://{a.host}:{a.port}  source={cat.runner.name}  agent={model or 'off'}",
        file=sys.stderr,
    )
    uvicorn.run(create_app(cat, agent, a.web or None), host=a.host, port=a.port)


if __name__ == "__main__":
    main()
