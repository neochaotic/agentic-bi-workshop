"""The same analyst the app runs, for ADK's own tools: `make adk-web` opens the
ADK dev UI with the trace of every model and tool call. Run from the repo root."""

import os

from mirante.__main__ import build_catalog
from mirante.agent import Agents

agents = Agents(
    os.getenv("MIRANTE_AGENT_MODEL", "gemini-4-hydrogen"),
    build_catalog("models", "dashboards"),
    os.getenv("MIRANTE_DATA_AGENT"),
)
root_agent = agents.analyst
