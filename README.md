# Mirante BI

A small, hackable **agentic BI** app for a hands-on workshop. Dashboards are
YAML, metrics are YAML, and an AI agent answers questions using the very same
metric definitions, so the number in the chat is the number in the chart.

The data is a generated retail warehouse in BigQuery: **Maré**, a fictional
omnichannel retailer (48 stores in Brazil, a website and an app), with about
15 million order lines from January 2024 to November 2026.

```
warehouse/sql            star schema, generated inside BigQuery (deterministic)
warehouse/schema.yaml    every table and column described  ─┐
warehouse/glossary.yaml  business terms, linked to columns  ─┼─▶ BigQuery, Knowledge Catalog,
models/*.yaml            metrics (SQL), synonyms, questions ─┘   BigQuery data agent
dashboards/sales.yaml    charts that only name metrics and dimensions
        │
        ▼
src/mirante/semantic.py  name → SQL (one path, used by everything below)
        │
        ├── web app      /api/dashboards/...   (React + ECharts)
        ├── agent        /api/ask              (Gemini, function calling)
        └── MCP server   /mcp and `mirante mcp` (any MCP client)
        │
        ▼
BigQuery                 dataset workshop_dw
```

## Run it

You need Python 3.14+ with [uv](https://docs.astral.sh/uv/) and Node 22+. The backend is FastAPI.

**Without a cloud account** (made-up numbers):

```bash
make sample          # http://localhost:8080
```

**On BigQuery**, build the warehouse once (a few minutes; it stores a few GB
and the build bills a few GB of queries):

```bash
gcloud auth application-default login
export GOOGLE_CLOUD_PROJECT=<your-project-id>
uv run mirante dw all     # tables, descriptions, glossary, data agent; prints MIRANTE_DATA_AGENT
make run
```

`mirante dw build | describe | glossary | agent | cost` run one step at a time.
The APIs and roles it needs, with the commands to turn them on, are in
[docs/gcp-setup.md](docs/gcp-setup.md).

### The stories hidden in the data

The generator plants a few things for the agents to find: Black Friday and
Christmas peaks, online growing much faster than stores, Fashion returned far
more often online, a Home promotion in August 2026 that sold below cost, an
Electronics stockout in the Recife stores from June 2026, and an NPS drop for
online orders delivered to the South in Q3 2026.

**Two agents** can answer in the chat. The *semantic agent* is ours: Gemini
calling the metrics in `models/`. The *BigQuery data agent* is Google's managed
agent; it writes its own SQL, guided by the descriptions, the glossary and the
verified queries compiled from the same metrics. Compare them side by side.

With both on, the semantic agent also **orchestrates**: official numbers come
from `query_metrics`, and questions the metrics cannot answer (a single product,
order or customer, a column that is not a metric) go to the data agent through
a second tool, `ask_data_agent`. The chat marks those answers *exploratory* and
shows the SQL each agent ran.

Turn the semantic agent on with a Gemini API key from Google AI Studio:

```bash
export GEMINI_API_KEY=<your-key>
export MIRANTE_AGENT_MODEL=gemini-3.8-flash
make run             # or: make sample
```

Or use Vertex AI in your project instead of a key:
`GOOGLE_GENAI_USE_VERTEXAI=true GOOGLE_CLOUD_LOCATION=global`.
Turn the data agent on with the name `mirante dw agent` printed:
`export MIRANTE_DATA_AGENT=projects/<project>/locations/global/dataAgents/retail-workshop`.

## Use the metrics from another agent (MCP)

The same two tools the agent uses (`list_metrics`, `query_metrics`) are an MCP
server. Over HTTP at `http://localhost:8080/mcp` while the app runs, or over
stdio for desktop clients:

```json
{
  "mcpServers": {
    "mirante": {
      "command": "uv",
      "args": ["--directory", "/path/to/this/repo", "run", "mirante", "mcp"],
      "env": { "MIRANTE_SOURCE": "sample" }
    }
  }
}
```

## Where to change things

| You want to | Edit |
|---|---|
| add or change a metric | `models/*.yaml` |
| describe a table or column | `warehouse/schema.yaml`, then `mirante dw describe` |
| add a business term | `warehouse/glossary.yaml`, then `mirante dw glossary` |
| add a chart or a filter | `dashboards/sales.yaml` |
| see the SQL a chart runs | `make sql`, or the **SQL** button on each chart |
| see the API | http://localhost:8080/docs (FastAPI) |
| change the colors (screen and charts) | `web/src/theme.css` |
| change how the agent behaves | `src/mirante/prompt.md` |

## Test

```bash
make test
```
