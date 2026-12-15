"""Command line.

    mirante            serve the web app, the API and MCP on :8080
    mirante mcp        serve MCP over stdio (desktop assistants, Gemini CLI, IDEs)
    mirante sql        print the SQL of every chart, without running it
    mirante dw ...     build the warehouse, its descriptions, glossary and data agent (see dw.py)

Environment:
    MIRANTE_SOURCE        "bigquery" (default) or "sample" (made-up numbers, no cloud)
    GOOGLE_CLOUD_PROJECT  the project that pays for BigQuery queries
    MIRANTE_DATASET       BigQuery dataset of the warehouse (default workshop_dw)
    MIRANTE_AGENT_MODEL   Gemini model id; the agent is off when empty
    MIRANTE_DESIGNER_THINKING  how long the designer reasons: low (default), minimal, medium, high, or empty for the model default
    MIRANTE_DATA_AGENT    projects/P/locations/global/dataAgents/ID, printed by `mirante dw agent`
    MIRANTE_DEBUG         set to 1 to see the ADK, HTTP and uvicorn logs (quiet by default)
    GEMINI_API_KEY        or GOOGLE_GENAI_USE_VERTEXAI=true + GOOGLE_CLOUD_LOCATION
"""

from __future__ import annotations

import argparse
import os

from .catalog import Catalog, load_models
from .dashboard import load_dir
from .warehouse import BigQuery, Sample


def build_catalog(models_dir: str, dash_dir: str, source: str | None = None) -> Catalog:
    models = load_models(models_dir, os.getenv("MIRANTE_DATASET", "workshop_dw"))
    dashboards = load_dir(dash_dir, models)
    match source or os.getenv("MIRANTE_SOURCE", "bigquery"):
        case "sample":
            runner = Sample()
        case "bigquery":
            runner = BigQuery(os.getenv("GOOGLE_CLOUD_PROJECT", ""))
        case other:
            raise SystemExit(f"MIRANTE_SOURCE must be bigquery or sample, got {other!r}")
    return Catalog(models=models, runner=runner, dashboards=dashboards)


def build_knowledge(catalog: Catalog):
    """Business terms, read live from Knowledge Catalog when the data is in BigQuery."""
    from . import dw
    from .knowledge import Knowledge, catalog_reader

    live = catalog.runner.name == "bigquery"
    return Knowledge(catalog.models, catalog_reader(dw.Settings()) if live else None)


def main() -> None:
    p = argparse.ArgumentParser(prog="mirante")
    p.add_argument("command", nargs="?", default="serve", choices=["serve", "mcp", "sql", "dw"])
    p.add_argument("--models", default="models")
    p.add_argument("--dashboards", default="dashboards")
    p.add_argument("--web", default="web/dist", help="built web app; empty for API only")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=int(os.getenv("PORT", "8080")))
    a, rest = p.parse_known_args()

    if a.command == "dw":
        from . import dw

        dw.main(rest)
        return

    if a.command == "sql":
        cat = build_catalog(a.models, a.dashboards, source="sample")
        for d in cat.dashboards.values():
            defaults = {f.dimension: f.default for f in d.filters if f.default}
            for c in d.charts:
                m = cat.model(c.model)
                print(f"-- {d.id} / {c.id}\n{m.compile(c.request(defaults, m)).sql};\n")
        return

    cat = build_catalog(a.models, a.dashboards)
    if a.command == "mcp":
        from .mcp_server import build_mcp

        build_mcp(cat).run("stdio")
        return

    from . import console
    from .agent import Agents
    from .app import create_app
    from .designer import Drafts

    console.setup_logging()
    drafts = Drafts(cat, a.dashboards, os.path.join(a.dashboards, "drafts"))
    drafts.load()
    model = os.getenv("MIRANTE_AGENT_MODEL")
    knowledge = build_knowledge(cat)
    data_agent = os.getenv("MIRANTE_DATA_AGENT")
    agents = Agents(model, cat, data_agent, drafts=drafts, knowledge=knowledge) if model else None
    message = console.banner(a.host, a.port, cat.runner.name, model or "", bool(agents and agents.data_agent))
    console.serve(create_app(cat, agents, a.web or None, drafts, knowledge), a.host, a.port, message)


if __name__ == "__main__":
    main()
