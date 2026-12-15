# Architecture

Mirante BI is one Python process (FastAPI) that serves a web app, three
agents built with the Agent Development Kit (ADK) and an MCP server. All of
them get numbers through **one semantic layer**, so a number in a chart and
the same number in the chat are always equal. Google Cloud holds the data
(BigQuery), its meaning (Knowledge Catalog) and a managed agent that writes
its own SQL (the BigQuery data agent).

## The big picture

```mermaid
flowchart LR
  subgraph who["Who asks"]
    web["Browser<br/>dashboards + chat"]
    mcpc["MCP client<br/>(IDE, other agent)"]
    adkweb["ADK dev UI<br/>make adk-web"]
  end

  subgraph app["Mirante app: one Python process (FastAPI)"]
    api["JSON API<br/>/api/..."]
    analyst["analyst<br/>ADK LlmAgent"]
    explorer["explorer<br/>ADK LlmAgent"]
    designer["designer<br/>ADK LlmAgent"]
    tools["query_metrics · list_metrics<br/>(function tools)"]
    sem["Semantic layer<br/>models/*.yaml → SQL"]
    mcp["MCP server<br/>/mcp"]
    drafts["Dashboard drafts<br/>dashboards/drafts/"]
  end

  subgraph gcp["Google Cloud"]
    bq[("BigQuery<br/>workshop_dw")]
    kc["Knowledge Catalog<br/>descriptions + glossary"]
    da["BigQuery data agent<br/>(Conversational Analytics API)"]
    gemini["Gemini on Vertex AI<br/>gemini-4-hydrogen"]
  end

  web -- "dashboards" --> api --> sem
  web -- "chat" --> analyst
  adkweb --> analyst
  analyst --> tools --> sem
  analyst -- "sub-agent: questions no metric answers" --> explorer
  analyst -- "sub-agent: 'build a dashboard'" --> designer
  web -- "dashboard buttons" --> designer
  designer -- "check + save" --> drafts
  explorer -- "DataAgentToolset: ask_data_agent" --> da
  mcpc --> mcp --> tools
  sem -- "SQL with parameters" --> bq
  da -- "its own SQL" --> bq
  kc -. "context" .-> da
  analyst & explorer & designer -. "model calls" .-> gemini
```

## The pieces

| Piece | Where | What it does |
|---|---|---|
| Semantic layer | `models/*.yaml`, `src/mirante/semantic.py` | Each metric and dimension is a name with its SQL. A request names metrics and dimensions, never SQL; it compiles to one parameterized query with a byte cap. Errors list the valid names, so an agent can correct itself. |
| Dashboards | `dashboards/*.yaml`, `src/mirante/dashboard.py` | A dashboard is a list of charts; each chart only names metrics and dimensions. `drill` lists the dimensions a click on a bar, a point or a row can split it by, and `ask` the ready questions for the agent (`{member}` is what was clicked). The browser sends only the clicks (member and dimension id); the server checks them against the YAML, compiles the query and writes the context the agent gets. Every chart and every drill is compiled against its model when the app starts. |
| Profiles and lineage | `mirante dw profile`, Data Lineage API | Data profile scans measure every column of the facts (nulls, distinct values, ranges, top values) and publish it on the table's page. Lineage records which tables built each fact. Both optional. |
| `analyst` | `src/mirante/agent.py`, `prompt.md` | The chat's agent. Official numbers come only from `query_metrics`. Calls `explorer` and `designer` as tools. |
| `explorer` | `src/mirante/agent.py`, `explorer.md` | Asks the BigQuery data agent through ADK's `DataAgentToolset`. A callback pins it to our data agent. Its answers are marked **exploratory**. |
| `designer` | `src/mirante/designer.py`, `designer.md` | Writes a dashboard as YAML, checks it (errors name the item, like `charts[2].type`) and saves a **draft**. A person publishes it in the app. |
| MCP server | `src/mirante/mcp_server.py` | The same `list_metrics` and `query_metrics` for any MCP client, over HTTP (`/mcp`) or stdio (`mirante mcp`). |
| Warehouse build | `warehouse/sql/*.sql`, `src/mirante/dw.py` | Generates the tables inside BigQuery, deterministically, and publishes descriptions, glossary and data agent. |

## How a question travels

**An official number** ("Which channel grows the fastest?"):

```mermaid
sequenceDiagram
  participant U as Person
  participant A as analyst (ADK)
  participant G as Gemini
  participant S as Semantic layer
  participant B as BigQuery
  U->>A: question + what is on screen
  A->>G: question, metric list, tools
  G-->>A: call query_metrics(net_revenue by channel, year)
  A->>S: Request (names only)
  S->>B: compiled SQL, parameters, byte cap
  B-->>S: rows
  S-->>A: columns + rows (and the SQL, kept for the answer)
  A->>G: rows
  G-->>A: answer text
  A-->>U: answer + "See the SQL"
```

**An exploratory question** ("At what time of day do people buy in the
stores?" — no metric has the time of sale): the analyst calls the `explorer`
tool; the explorer calls `ask_data_agent`; the BigQuery data agent writes its
own SQL using the table descriptions, the glossary and the verified queries,
runs it and answers. The chat marks the answer **exploratory** and shows the
data agent's SQL.

**A dashboard** ("Build a dashboard about returns"): when it is typed in the
chat, the analyst calls the `designer` tool; the **Build a dashboard** buttons go
straight to the designer, one step less. The designer lists metrics and existing dashboards, writes
YAML, calls `save_draft`, which checks it first and returns what to fix. The draft
opens by itself as a tab, with **Publish** and **Discard**; nothing is published
without a person.

Each chat is an ADK session kept by the server. The tools write what they ran
into the session state, which is how every answer can show its SQL.

## Where the meaning lives

The YAML files in the repository are the single source; the commands publish
them to Google Cloud.

```mermaid
flowchart LR
  schema["warehouse/schema.yaml<br/>table and column descriptions"] -- "dw describe<br/>(runs inside dw build)" --> bqd["BigQuery column descriptions"] --> kc["Knowledge Catalog entries"]
  glossary["warehouse/glossary.yaml<br/>terms, synonyms, links"] -- "dw glossary" --> kcg["Knowledge Catalog glossary<br/>terms linked to columns"]
  models["models/*.yaml<br/>metrics"] -- "query_metrics" --> sql["SQL at question time"]
  models -- "dw agent<br/>(compiled dashboard charts)" --> vq["data agent verified queries"]
  glossary -- "dw agent" --> dat["data agent glossary terms"]
  kc & vq & dat --> da["BigQuery data agent context"]
  kcg -- "explain_term<br/>(live, read only)" --> app["ADK analyst and the app"]
```

* Knowledge Catalog reads BigQuery's descriptions by itself.
* The app reads the glossary back, live (`src/mirante/knowledge.py`): the analyst
  explains a term with `explain_term`, and each metric under an answer opens its
  definition, official formula and owner. An edit in the console shows up in
  seconds. If the catalog's formula is not the one the semantic layer runs, the
  app says so. On made-up data the same terms come from the YAML file.
* The glossary is created through the API. The data agent API does not read
  it from the catalog, so `dw agent` sends the same terms in the agent's
  context.
* Metrics do not go to the catalog. They become SQL when someone asks, and
  `dw agent` compiles the dashboards' charts into **verified queries**, so the
  data agent computes each metric the same way as the dashboards.

After you change a YAML file, run the command on its arrow again.

## The warehouse

A star schema for **Maré**, a fictional retailer with 48 stores, a website
and an app. Data from January 2024 to November 2026, generated inside
BigQuery: the same rows every time.

```mermaid
erDiagram
  dim_date ||--o{ fct_sales : date_key
  dim_store ||--o{ fct_sales : store_id
  dim_product ||--o{ fct_sales : product_id
  dim_customer |o--o{ fct_sales : customer_id
  dim_promotion |o--o{ fct_sales : promotion_id
  dim_store ||--o{ fct_inventory_weekly : store_id
  dim_product ||--o{ fct_inventory_weekly : product_id
  dim_store ||--o{ fct_nps : store_id
  dim_customer ||--o{ fct_nps : customer_id
  fct_sales {
    int order_id
    int line_number
    date date_key
    timestamp sold_at
    int sold_hour_local
    numeric net_amount
    numeric cost_amount
    int returned_quantity
    string return_reason
  }
  fct_inventory_weekly {
    date week_start
    int units_sold
    int stockout_days
    int on_hand_units
  }
  fct_nps {
    int survey_id
    date date_key
    int score
    string main_topic
  }
```

| Table | Rows | Grain |
|---|---|---|
| fct_sales | 18,058,177 | one order line; returns stay on the line |
| fct_inventory_weekly | 1,529,220 | store, top-selling product, week (physical stores) |
| fct_nps | 162,075 | one survey answer, about 3% of identified orders |
| dim_customer | 400,000 | one customer |
| dim_product | 1,500 | one product, 250 per category |
| dim_date | 1,065 | one day, with the season event |
| dim_store | 50 | 48 stores, the website and the app |
| dim_promotion | 18 | one promotion |

Stories planted for the agents to find: seasonality (Black Friday, Christmas,
Mother's Day); online growing much faster than stores; Fashion bought online
returned three times as often; the Home Mega Sale of August 2026 that raised
revenue but turned the margin negative; an Electronics stockout in the Recife
stores from June 2026; an NPS drop for online orders delivered to the South
in Q3 2026.

## Safety rails

* Agents never write SQL against the warehouse themselves: the analyst and
  the designer only name metrics; the data agent is Google's managed service,
  pinned to one agent and capped at 5 GiB per query.
* Every semantic query has a byte cap (2 GiB) and parameterized filters; the
  browser sends filter values, never SQL.
* Agents have a step limit and answer with what they have on the last step.
* The designer can only save drafts; publishing is a person's click.

## Where A2A would fit

The analyst, explorer and designer run in one process and call each other as
single-turn sub-agents (`mode="single_turn"`, the pattern ADK recommends over
wrapping an agent in `AgentTool`): no network, one session, one trace. A2A is for an agent that lives in another
service or team. The natural use here is the other direction: expose the
analyst with ADK's `to_a2a()` so an outside orchestrator can ask it retail
questions. That is a possible bonus module, not part of the lab.
