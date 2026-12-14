# Lab: agentic BI on Google Cloud

You will build a retail data warehouse in BigQuery, describe it in Knowledge
Catalog, create a BigQuery data agent, and run a BI app whose agents (built with
the Agent Development Kit) answer questions and write dashboards.

Every step is a block to copy and paste into **Cloud Shell**. Run them in
order and do not skip any. Each block starts from the same place and ends
with a check, so you can tell it worked before you move on.

| Part | What you get |
|---|---|
| 1. Project | a Google Cloud project with billing, the APIs and your sign-in |
| 2. Code | the workshop app, running on made-up data |
| 3. Warehouse | 8 tables and about 17 million sales lines in BigQuery |
| 4. Knowledge | descriptions, a business glossary and a BigQuery data agent |
| 5. Agents | the app on real data, with the ADK agents |
| 6. Clean up | everything deleted |

It takes about **60 minutes** at a relaxed pace. The commands themselves run
for about 12 minutes; half of that is the agents answering in Task 15.

**What it costs:** about 1 GiB of queries to build the warehouse (about
US$ 0.01, and the first TiB each month is free), about 2 GiB of storage (about
US$ 0.04 a month), and a few cents of Gemini calls. Part 6 deletes it all.

---

## Part 1. Project

### Task 1. Open Cloud Shell and pick a project

⏱ 3 min

1. Open [console.cloud.google.com](https://console.cloud.google.com) and sign
   in with the account you use for the workshop.
2. Click **Activate Cloud Shell** (the `>_` icon, top right) and wait for the
   prompt.
3. Use a project where you are **Owner** and billing is on. To create a new
   one instead, see the box below.

Replace `<your-project-id>` and run:

```bash
cat > ~/mirante.env <<'EOF'
export PROJECT_ID=<your-project-id>
export GOOGLE_CLOUD_PROJECT=$PROJECT_ID
export MIRANTE_DATASET=workshop_dw
EOF
source ~/mirante.env
gcloud config set project "$PROJECT_ID"
gcloud projects describe "$PROJECT_ID" --format='value(projectId,lifecycleState)'
```

**Check:** the last line prints your project id and `ACTIVE`.

`~/mirante.env` keeps your settings. Cloud Shell disconnects after about an
hour without use and forgets variables when it restarts; your home folder
(this file and the code) stays. That is why every block below starts with
`source ~/mirante.env`.

> **New project.** Create it and link a billing account (list them with
> `gcloud billing accounts list`):
>
> ```bash
> gcloud projects create <your-project-id>
> gcloud billing projects link <your-project-id> --billing-account=<billing-account-id>
> ```
>
> Then run the block above.

### Task 2. Check that billing is on

⏱ 1 min

```bash
source ~/mirante.env
gcloud billing projects describe "$PROJECT_ID" --format='value(billingEnabled)'
```

**Check:** it prints `True`. If it prints `False`, link a billing account
(see the box in Task 1). BigQuery and Gemini do not work without it.

### Task 3. Turn on the APIs

⏱ 2 min (about 1 min of it enabling the APIs)

```bash
source ~/mirante.env
gcloud services enable \
  bigquery.googleapis.com \
  dataplex.googleapis.com \
  geminidataanalytics.googleapis.com \
  cloudaicompanion.googleapis.com \
  aiplatform.googleapis.com \
  cloudresourcemanager.googleapis.com
gcloud services list --enabled --format='value(config.name)' \
  | grep -E 'bigquery.googleapis|dataplex|geminidataanalytics|cloudaicompanion|aiplatform|cloudresourcemanager' | sort
```

**Check:** six lines, one per API. It can take a minute or two. A newly
enabled API can answer `403` for a few minutes: if a later task fails with
`403` right after this one, wait 2 minutes and run it again.

| API | Used for |
|---|---|
| `bigquery` | the warehouse and every query |
| `dataplex` | Knowledge Catalog: the business glossary and its links to columns |
| `geminidataanalytics` | the BigQuery data agent |
| `cloudaicompanion` | Gemini for Google Cloud, which the data agent runs on |
| `aiplatform` | Gemini on Vertex AI, for the app's agents |
| `cloudresourcemanager` | the project number, which catalog names use |

### Task 4. Check your roles

⏱ 1 min

As project Owner you already have every role the lab needs. Check it:

```bash
source ~/mirante.env
gcloud projects get-iam-policy "$PROJECT_ID" \
  --flatten='bindings[].members' \
  --filter="bindings.members:user:$(gcloud config get-value account 2>/dev/null)" \
  --format='value(bindings.role)'
```

**Check:** the list has `roles/owner`. If it does not, ask the project owner
for the roles in [gcp-setup.md](gcp-setup.md#3-roles).

### Task 5. Sign in for the app

⏱ 2 min

The app and its scripts use Application Default Credentials (ADC). Create them
with your workshop account:

```bash
source ~/mirante.env
gcloud auth application-default login --no-launch-browser
```

Open the link it prints, choose the **same account** as in Task 1, allow
access, copy the code and paste it back into Cloud Shell. Then:

```bash
source ~/mirante.env
gcloud auth application-default set-quota-project "$PROJECT_ID"
gcloud auth application-default print-access-token >/dev/null && echo "ADC ok"
```

**Check:** it prints `ADC ok`, and the quota project line names your project.

---

## Part 2. Code

### Task 6. Get the code and the tools

⏱ 3 min

```bash
source ~/mirante.env
cd ~
if [ -d agentic-bi-workshop ]; then git -C agentic-bi-workshop pull --ff-only; \
else git clone https://github.com/neochaotic/agentic-bi-workshop.git; fi
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
source "$HOME/.local/bin/env"
echo 'source "$HOME/.local/bin/env"' >> ~/mirante.env
node --version
```

**Check:** `node --version` prints `v22` or newer. If it prints an older
version, run `nvm install 22` and `echo 'nvm use 22 >/dev/null' >> ~/mirante.env`.

### Task 7. Install and test

⏱ 3 min (1 to 2 min of downloads on a new Cloud Shell)

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
uv sync
uv run pytest -q
```

`uv sync` downloads Python 3.14 and the pinned packages (`uv.lock`), so
everyone gets the same versions.

**Check:** the last line says `passed`, with no `failed`.

### Task 8. First look, on made-up data

⏱ 4 min

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
make sample
```

When it prints `Uvicorn running on http://127.0.0.1:8080`, click **Web
Preview** (the eye icon in the Cloud Shell toolbar) › **Preview on port 8080**.

**Check:** the dashboard "Maré retail" opens with charts. The numbers are
random: the data is not in BigQuery yet. The chat says the agent is off; that
is expected.

Press `Ctrl+C` in Cloud Shell to stop the app.

---

## Part 3. Warehouse

### Task 9. Build the warehouse in BigQuery

⏱ 3 min (the build itself takes about 1:10)

The tables are generated inside BigQuery by the SQL in `warehouse/sql`, the
same data every time.

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
uv run mirante dw build
```

**Check:** it ends with `== build done`, and the row counts are exactly:

| Table | Rows |
|---|---|
| dim_date | 1,065 |
| dim_store | 50 |
| dim_product | 1,500 |
| dim_customer | 400,000 |
| dim_promotion | 18 |
| fct_sales | 17,504,986 |
| fct_inventory_weekly | 1,529,220 |
| fct_nps | 163,738 |

It also prints what it billed (about 1 GiB) and writes the table and column
descriptions from `warehouse/schema.yaml`.

### Task 10. Look at the warehouse

⏱ 3 min

```bash
source ~/mirante.env
bq ls "$PROJECT_ID:$MIRANTE_DATASET"
bq query --project_id="$PROJECT_ID" --use_legacy_sql=false --format=pretty "
SELECT s.channel,
  ROUND(SUM(IF(EXTRACT(YEAR FROM f.date_key) = 2026, f.net_amount, 0)) /
        SUM(IF(EXTRACT(YEAR FROM f.date_key) = 2025 AND EXTRACT(MONTH FROM f.date_key) <= 11, f.net_amount, 0)) - 1, 3) AS growth
FROM \`$MIRANTE_DATASET.fct_sales\` f
JOIN \`$MIRANTE_DATASET.dim_store\` s USING (store_id)
GROUP BY 1 ORDER BY 2 DESC"
```

**Check:** eight tables, and growth (January to November 2026 against the same
months of 2025) of about 0.38 for App, 0.23 for Website and 0.05 for Store.

Open BigQuery Studio in the console, find `workshop_dw` and open `fct_sales`:
the **Schema** tab shows a description for every column.

---

## Part 4. Knowledge

### Task 11. Create the business glossary in Knowledge Catalog

⏱ 2 min (the command takes about 0:25)

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
uv run mirante dw glossary
```

**Check:** it prints `11 terms in 4 categories` and `linked terms to columns`
(`11 new links` the first time, `0 new links` if you run it again).

In the console, open **Knowledge Catalog** › **Glossaries** › `retail-workshop`:
each term links to the columns it defines (`fct_sales.net_amount` and others).
The terms come from `warehouse/glossary.yaml`.

### Task 12. Create the BigQuery data agent

⏱ 2 min (about 0:20)

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
uv run mirante dw agent
echo "export MIRANTE_DATA_AGENT=$(uv run mirante dw agent-name)" >> ~/mirante.env
tail -1 ~/mirante.env
```

**Check:** it prints `created data agent` (or `updated`, if you run it again)
and `8 verified queries, 11 glossary terms`, and the last line is
`export MIRANTE_DATA_AGENT=projects/.../dataAgents/retail-workshop`.

A deleted data agent keeps its id for 30 days. If you run the lab again after
Task 18, the new agent gets the next free id (`retail-workshop-2`), and
`dw agent-name` prints whichever one is live.

The data agent gets the tables, their descriptions, the glossary terms and
verified queries compiled from the same metrics as the dashboards. In the
console, open **BigQuery** › **Agents** to see it and chat with it there.

### Task 13. Check the cost so far

⏱ 1 min

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
uv run mirante dw cost
```

**Check:** it stores about 2 GiB, a few cents a month.

---

## Part 5. Agents

### Task 14. Run the app on BigQuery, with the agents

⏱ 3 min

```bash
source ~/mirante.env
cat >> ~/mirante.env <<'EOF'
export GOOGLE_GENAI_USE_VERTEXAI=true
export GOOGLE_CLOUD_LOCATION=global
export MIRANTE_AGENT_MODEL=gemini-4-hydrogen
EOF
source ~/mirante.env
cd ~/agentic-bi-workshop
make run
```

**Check:** the first line says `source=bigquery  agent=gemini-4-hydrogen  data_agent=on`.
Open **Web Preview** › **Preview on port 8080** again: the numbers are now the
real ones from BigQuery, and the chat dot is green.

Keep the app running for Tasks 15 and 16.

### Task 15. Ask the agents

⏱ 15 min (each answer takes 20 to 90 s)

In the chat, with **Semantic agent** selected, ask each question and compare
with the expected answer:

| Question | What you should see |
|---|---|
| Which channel grows the fastest? | App, about +38% |
| Did the Home Mega Sale pay off? | No: revenue went up, but the margin turned negative |
| Is Fashion returned more online than in stores? | Yes, about 19% against 6% |
| What is out of stock in Recife? | Electronics, from June 2026 |
| Why did NPS drop in Q3 2026? | Online orders delivered to the South, about Delivery |
| At what time of day do people buy in the physical stores? | Mostly in the afternoon, with a peak around 15h to 16h, marked **exploratory**: no metric has the time of sale, so the analyst asked the data agent. This one takes a minute or two. |

Each browser tab is one conversation: the agent remembers what you asked
before. Reload the page to start a fresh one, so an answer is not taken from
memory. Under each answer, **See the SQL** shows exactly what ran. Then switch to
**BigQuery data agent** and ask the same questions: it writes its own SQL,
guided by the glossary and the verified queries.

### Task 16. Ask the agent for a dashboard

⏱ 6 min (the designer takes 1 to 2 min)

In the chat, with **Semantic agent**, ask:

```
Build a dashboard about returns: where, which categories and why.
```

**Check:** the answer has a button **Open draft**. It opens a dashboard
marked **Draft**. Review the charts, then click **Publish**. It now appears in
the dashboard list at the top, and its file is in `dashboards/`.

Press `Ctrl+C` in Cloud Shell to stop the app.

### Task 17. Watch the agents think (ADK dev UI)

⏱ 6 min

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
make adk-web
```

Open **Web Preview** › **Change port** › `8000`. Pick `mirante_agent`, ask a
question, and open each step: the model call, the tool it chose, the
arguments and the rows that came back.

Press `Ctrl+C` to stop it.

---

## Part 6. Clean up

### Task 18. Delete everything the lab created

⏱ 2 min

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
uv run mirante dw clean --yes
bq ls "$PROJECT_ID:$MIRANTE_DATASET" 2>&1 | tail -1
```

**Check:** it lists what it deleted (data agent, links, terms, categories,
glossary, dataset), and `bq ls` says the dataset was not found.

If you created a project only for this lab, you can delete the whole project
instead: `gcloud projects delete "$PROJECT_ID"`.

---

## When something goes wrong

| You see | Do this |
|---|---|
| `command not found: uv` or `mirante` after Cloud Shell restarted | `source ~/mirante.env`, then `cd ~/agentic-bi-workshop` |
| `403` / `Permission denied` / `PERMISSION_DENIED` | Task 4: check the roles of the account in `gcloud auth list` |
| `quota project` or `API not enabled` | Task 3, then Task 5 (`set-quota-project`) |
| errors with an account that is not your workshop account | Task 5 again: ADC belong to whoever signed in last |
| `Address already in use` on 8080 | an app is still running: press `Ctrl+C` in its tab, or `pkill -f mirante` |
| the chat says the data agent is off | Task 12 again, then `source ~/mirante.env` and `make run` |
