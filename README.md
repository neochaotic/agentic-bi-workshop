# Mirante BI

A small, hackable **agentic BI** app for a hands-on workshop. Dashboards are
YAML, metrics are YAML, and an AI agent answers questions using the very same
metric definitions, so the number in the chat is the number in the chart.

```
models/sales.yaml        metrics and dimensions, each one a SQL expression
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
BigQuery                 bigquery-public-data.thelook_ecommerce
```

## Run it

You need Python 3.14+ with [uv](https://docs.astral.sh/uv/) and Node 22+. The backend is FastAPI.

**Without a cloud account** (made-up numbers):

```bash
make sample          # http://localhost:8080
```

**On BigQuery** (the public `thelook_ecommerce` dataset; the queries are small
and fit in the BigQuery free tier):

```bash
gcloud auth application-default login
export GOOGLE_CLOUD_PROJECT=<your-project-id>   # the project that pays for the queries
make run
```

**Turn the agent on** with a Gemini API key from Google AI Studio:

```bash
export GEMINI_API_KEY=<your-key>
export MIRANTE_AGENT_MODEL=gemini-3.8-flash
make run             # or: make sample
```

Or use Vertex AI in your project instead of a key:
`GOOGLE_GENAI_USE_VERTEXAI=true GOOGLE_CLOUD_LOCATION=us-central1`.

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
| add or change a metric | `models/sales.yaml` |
| add a chart or a filter | `dashboards/sales.yaml` |
| see the SQL a chart runs | `make sql`, or the **SQL** button on each chart |
| see the API | http://localhost:8080/docs (FastAPI) |
| change the colors (screen and charts) | `web/src/theme.css` |
| change how the agent behaves | `src/mirante/prompt.md` |

## Test

```bash
make test
```
