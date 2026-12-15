# Mirante BI

A small, hackable **agentic BI** app for a hands-on workshop. Dashboards are
YAML, metrics are YAML, and an AI agent answers questions using the very same
metric definitions, so the number in the chat is the number in the chart.

The data is a generated retail warehouse in BigQuery: **Maré**, a fictional
omnichannel retailer (48 stores in Brazil, a website and an app), with about
18 million order lines from January 2024 to November 2026.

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
        ├── agents       /api/ask              (ADK: analyst, explorer, designer; Gemini)
        └── MCP server   /mcp and `mirante mcp` (any MCP client)
        │
        ▼
BigQuery                 dataset workshop_dw
```

![Mirante BI architecture: the browser, three ADK agents on Cloud Run, the semantic layer, BigQuery, the BigQuery data agent and Knowledge Catalog](docs/architecture.png)

The chat in the browser is only a window: the agents run on the server. The
analyst answers with the official metrics, the explorer asks the BigQuery data
agent when no metric answers, and the designer writes dashboard drafts that a
person publishes.

The diagrams (big picture, one question step by step, how the YAML reaches
Google Cloud, the star schema) are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Run it

**Workshop participants:** follow [docs/LAB.md](docs/LAB.md), a step-by-step lab
for Cloud Shell, from an empty Google Cloud project to the agents, a deploy on
Cloud Run, and the clean up.

You need Python 3.14+ with [uv](https://docs.astral.sh/uv/) and Node 22+. The backend is FastAPI.

**Without a cloud account** (made-up numbers):

```bash
make sample          # http://localhost:8080
```

**On BigQuery**, build the warehouse once (a few minutes; it stores a few GB
and the build bills a few GB of queries):

```bash
gcloud auth application-default login
export GOOGLE_CLOUD_PROJECT=your-project-id
uv run mirante dw all     # tables, descriptions, glossary, data agent; prints MIRANTE_DATA_AGENT
make run
```

`mirante dw build | describe | glossary | agent | cost` run one step at a time,
`mirante dw agent-name` prints the data agent's name, and `mirante dw clean --yes`
deletes the dataset, the glossary and the data agent.
The APIs and roles it needs, with the commands to turn them on, are in
[docs/gcp-setup.md](docs/gcp-setup.md).

### The stories hidden in the data

The generator plants a few things for the agents to find: Black Friday and
Christmas peaks, online growing much faster than stores, Fashion returned far
more often online, a Home promotion in August 2026 that sold below cost, an
Electronics stockout in the Recife stores from June 2026, and an NPS drop for
online orders delivered to the South in Q3 2026.

**The agents are built with the Agent Development Kit (ADK)**, in
`src/mirante/agent.py`:

- `analyst` answers in the chat. Official numbers come from its tools
  `query_metrics` and `list_metrics`, the same functions as the dashboards.
- `explorer` talks to the *BigQuery data agent*, Google's managed agent that
  writes its own SQL, guided by the descriptions, the glossary and the verified
  queries compiled from the same metrics. It uses ADK's own `DataAgentToolset`,
  pinned to the one data agent `mirante dw agent` created.
- With the data agent on, the analyst calls the explorer (a single-turn sub-agent, which ADK exposes as a tool)
  only for questions the metrics cannot answer: a single product, order or
  customer, a column that is not a metric. The chat marks those answers
  *Exploratory* and the ones from the metrics *Official*, and shows the SQL each agent ran.
- `designer` writes dashboards. Ask the chat for one ("a dashboard about
  returns"); the analyst hands the brief to the designer, which writes YAML that
  only names metrics, checks that every chart compiles (errors name the item,
  like `charts[2].type`, so it fixes them itself) and saves a **draft** in
  `dashboards/drafts/`. A person opens the draft in a tab, then publishes or discards it.
- Each chat is an ADK session, so the server keeps the conversation.
- `make adk-web` opens the ADK dev UI with a trace of every model and tool call.
- `make adk-eval` grades the agents with `adk eval`: the six stories of the
  warehouse, each answer compared with the expected one by a judge model.

Turn the semantic agent on with a Gemini API key from Google AI Studio:

```bash
export GEMINI_API_KEY=your-gemini-api-key
export MIRANTE_AGENT_MODEL=gemini-4-hydrogen
make run             # or: make sample
```

Or use Vertex AI in your project instead of a key:
`GOOGLE_GENAI_USE_VERTEXAI=true GOOGLE_CLOUD_LOCATION=global`.
Turn the data agent on with the name `mirante dw agent` created:
`export MIRANTE_DATA_AGENT=$(uv run mirante dw agent-name)`.

## Deploy on Cloud Run

The `Dockerfile` builds the web app and the backend into one image. Tasks 14
to 16 of [docs/LAB.md](docs/LAB.md) deploy it with `gcloud run deploy --source .`
as a private service with its own service account, and open it through
`gcloud run services proxy`. Sessions and drafts live in the instance, so it
runs with `--max-instances 1`.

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
| change how the agents behave | `src/mirante/prompt.md`, `explorer.md`, `designer.md` |

## Test

```bash
make test
```

## License

Apache 2.0, see [LICENSE](LICENSE).
