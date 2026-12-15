"""The same analyst the app runs, for ADK's own tools: `make adk-web` opens the
ADK dev UI with the trace of every model and tool call. Run from the repo root."""

import os

from mirante.__main__ import build_catalog, build_knowledge
from mirante.agent import Agents
from mirante.designer import Drafts

catalog = build_catalog("models", "dashboards")
drafts = Drafts(catalog, "dashboards", "dashboards/drafts")
drafts.load()
agents = Agents(
    os.getenv("MIRANTE_AGENT_MODEL", "gemini-4-hydrogen"),
    catalog,
    os.getenv("MIRANTE_DATA_AGENT"),
    drafts=drafts,
    knowledge=build_knowledge(catalog),
)
root_agent = agents.analyst
