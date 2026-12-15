# Lab: agentic BI on Google Cloud

You will build a retail data warehouse in BigQuery, describe it in Knowledge
Catalog, create a BigQuery data agent, and run a BI app whose agents (built with
the Agent Development Kit) answer questions and write dashboards.

Every step is a block to copy and paste into **Cloud Shell**. Run them in
order and do not skip any. After you paste a block, press **Enter** so its last
line runs too. Each block starts from the same place and ends
with a check, so you can tell it worked before you move on. If a check does
not match, stop there and look at [When something goes wrong](#when-something-goes-wrong).

Everything is **required** unless it is marked 🔹 **Optional**. Optional
steps only show you something or try a variation; skipping them never breaks
a later task.

How the pieces fit together is in [ARCHITECTURE.md](ARCHITECTURE.md). Read it
before Part 4 if you can.

**Before you start** you need:

* a Google account, and a Google Cloud project where you are **Owner** with
  billing on, or a billing account to create one (your instructor may give
  you either);
* Chrome or another current browser. Nothing is installed on your computer:
  everything runs in Cloud Shell.

| Part | What you get |
|---|---|
| 1. Project | a Google Cloud project with billing, the APIs and your sign-in |
| 2. Code | the workshop app, running on made-up data |
| 3. Warehouse | 8 tables and about 18 million sales lines in BigQuery |
| 4. Knowledge | descriptions, a business glossary and a BigQuery data agent |
| 5. Agents | the app on real data, with the ADK agents |
| 6. Cloud Run | the BI app running on Cloud Run, with its own service account |
| 7. Clean up | everything deleted |

It takes about **75 minutes** at a relaxed pace. The commands themselves run
for about 20 minutes: the agents answering in Task 15 and the Cloud Run build
in Task 20 take most of it.

**What it costs**, per participant: building the warehouse bills about
1.4 GiB of queries and stores about 2.5 GiB (US$ 0.05 a month). Using it reads
more: opening the sales dashboard reads about 2 GB, and each agent answer
0.1 to 4 GB, so the whole lab reads 20 to 50 GB. BigQuery's first TiB each
month is free per billing account, and after that it is US$ 6.25 per TiB, so a
class of 30 sharing one billing account spends a few dollars at most. Gemini
adds a few cents per participant, and Cloud Run and Cloud Build stay within
their free tiers for a lab. Part 7 deletes it all.

> If your billing account only lasts 24 hours (common in workshops), finish
> within that window: when it ends, BigQuery, Gemini and Cloud Run stop
> working. Part 7 is then optional, but it is good practice.

**Times:** each task shows ⏱ the time to read, paste and check it, and how
long its commands run. Commands that run more than a few seconds say so, so
you know it has not hung.

---

## Part 1. Project

### Task 1. Open Cloud Shell and pick a project

⏱ about 3 min · commands: about 30 s for the first gcloud call

1. Open [console.cloud.google.com](https://console.cloud.google.com) and sign
   in with the account you use for the workshop.
2. Click **Activate Cloud Shell** (the `>_` icon, top right) and wait for the
   prompt. The first `gcloud` command may open a window that asks you to
   authorize: click **Authorize**.
3. 🔹 **Optional, only if you do not have a project yet:** this block creates
   one with a new id and links it to the first billing account you can use.
   ⏱ commands: about 30 s

   ```bash
   gcloud billing accounts list --filter=open=true --format='table(name,displayName)'
   BILLING=$(gcloud billing accounts list --filter=open=true --format='value(name)' --limit=1)
   NEW_ID=bi-lab-$(date +%m%d)-$(openssl rand -hex 2)
   gcloud projects create "$NEW_ID" --name="Agentic BI lab" \
     && gcloud billing projects link "$NEW_ID" --billing-account="$BILLING" \
     && gcloud config set project "$NEW_ID"
   ```

   If you have more than one billing account, the first one listed is used;
   to pick another, run the link line again with its id from the table.

4. Look at the prompt: your project id is in parentheses, like
   `you@cloudshell:~ (bi-lab-ana-123)$`. If it is missing or it is another
   project, select yours with `gcloud config set project` and its id.
5. Save your settings. Nothing to replace here: the block uses the project
   Cloud Shell has selected.

```bash
PROJECT_ID=$(env -u CLOUDSDK_CORE_PROJECT gcloud config get-value project 2>/dev/null)
export CLOUDSDK_CORE_PROJECT=$PROJECT_ID
if gcloud projects describe "$PROJECT_ID" --format='value(projectId,lifecycleState)' 2>/dev/null; then
grep -qsx "export CLOUDSDK_CORE_PROJECT=$PROJECT_ID" ~/mirante.env || cat > ~/mirante.env <<EOF
export PROJECT_ID=$PROJECT_ID
export CLOUDSDK_CORE_PROJECT=$PROJECT_ID
export GOOGLE_CLOUD_PROJECT=$PROJECT_ID
export MIRANTE_DATASET=workshop_dw
EOF
source ~/mirante.env
echo "settings saved"
else
unset CLOUDSDK_CORE_PROJECT
echo "NO PROJECT: cannot open '$PROJECT_ID'. Select yours (step 4) and run this block again."
fi
```

**Check:** it prints your project id and `ACTIVE`, then `settings saved`. If
it says `NO PROJECT`, no project is selected, or the id is wrong or belongs to
another account: do step 4, then run the block again.

`~/mirante.env` keeps your settings, and makes every `gcloud` command use this
project. Cloud Shell disconnects after about 40 minutes without use and forgets
variables when it restarts; your home folder (this file and the code) stays.
That is why every block below starts with `source ~/mirante.env`. After a
restart, continue from the task where you stopped; if it complains about
credentials, do Task 5 again.

### Task 2. Check that billing is on

⏱ about 1 min · commands: a few seconds

```bash
source ~/mirante.env
gcloud billing projects describe "$PROJECT_ID" --format='value(billingEnabled)'
```

**Check:** it prints `True`. If it prints `False`, link a billing account
(step 3 of Task 1). BigQuery and Gemini do not work without it.

### Task 3. Turn on the APIs

⏱ about 2 min · commands: 1 to 2 min in a new project

```bash
source ~/mirante.env
gcloud services enable \
  bigquery.googleapis.com \
  dataplex.googleapis.com \
  geminidataanalytics.googleapis.com \
  cloudaicompanion.googleapis.com \
  aiplatform.googleapis.com \
  cloudresourcemanager.googleapis.com \
  datalineage.googleapis.com
gcloud services list --enabled --format='value(config.name)' \
  | grep -E 'bigquery.googleapis|dataplex|geminidataanalytics|cloudaicompanion|aiplatform|cloudresourcemanager|datalineage' | sort
```

**Check:** seven lines, one per API. It can take a minute or two. A newly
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
| `datalineage` | records which query built each table; it must be on a few minutes before the build (Task 9), or the build is not recorded |

### Task 4. Check your roles

⏱ about 1 min · commands: a few seconds

As project Owner you already have every role the lab needs. Check it:

```bash
source ~/mirante.env
gcloud projects get-iam-policy "$PROJECT_ID" \
  --flatten='bindings[].members' \
  --filter="bindings.members:user:$(gcloud config get-value account 2>/dev/null)" \
  --format='value(bindings.role)'
```

**Check:** the list has `roles/owner`. If it is empty but you know you are an
owner, your access may come through a group: ask your instructor. Otherwise,
ask the project owner for the roles in [gcp-setup.md](gcp-setup.md#3-roles).

### Task 5. Sign in for the app

⏱ about 2 min · commands: a few seconds, plus the sign-in in your browser

The app and its scripts use Application Default Credentials (ADC). Create them
with your workshop account:

```bash
source ~/mirante.env
gcloud auth application-default login --no-launch-browser
```

Cloud Shell may warn that it already has credentials and ask whether to
continue: answer `Y`. Open the link it prints, choose the **same account** as
in Task 1, allow access, copy the code and paste it back into Cloud Shell.
Then:

```bash
source ~/mirante.env
gcloud auth application-default set-quota-project "$PROJECT_ID"
gcloud auth application-default print-access-token >/dev/null && echo "ADC ok"
```

**Check:** it prints `ADC ok`, and the quota project line names your project.

**What you just did:** a project with billing, the APIs the lab uses, and the
credentials the app uses to call BigQuery, Knowledge Catalog and Gemini.

---

## Part 2. Code

### Task 6. Get the code and the tools

⏱ about 3 min · commands: about 30 s (clone and uv install)

```bash
source ~/mirante.env
cd ~
if [ -d agentic-bi-workshop ]; then git -C agentic-bi-workshop pull --ff-only; \
else git clone https://github.com/neochaotic/agentic-bi-workshop.git; fi
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
grep -q 'local/bin' ~/mirante.env || echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/mirante.env
source ~/mirante.env
NODE_MAJOR=$(node -v 2>/dev/null | sed 's/^v//; s/\..*//')
if [ "${NODE_MAJOR:-0}" -lt 22 ]; then
  source ~/.nvm/nvm.sh && nvm install 22 >/dev/null && \
  echo 'source ~/.nvm/nvm.sh && nvm use 22 >/dev/null' >> ~/mirante.env
fi
source ~/mirante.env
uv --version
node --version
```

**Check:** `uv --version` prints a version, and `node --version` prints `v22`
or newer (the block installs Node 22 when Cloud Shell has an older one).

### Task 7. Install and test

⏱ about 3 min · commands: 1 to 2 min the first time (Python 3.14 and packages download), then a few seconds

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

⏱ about 4 min · commands: about 1 min to build the web app the first time, then the app starts in seconds

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
make sample
```

It first builds the web app (npm, about a minute the first time), then
starts the server. When it prints `Uvicorn running on http://127.0.0.1:8080`,
click **Web Preview** (the eye icon in the Cloud Shell toolbar) › **Preview on port 8080**.

**Check:** the dashboard "Maré retail" opens with charts. The numbers are
random: the data is not in BigQuery yet. The chat says the agent is off; that
is expected.

Press `Ctrl+C` in Cloud Shell to stop the app.

**What you just did:** installed the app and saw its dashboard on made-up
numbers. The dashboard is `dashboards/sales.yaml`: it only names metrics, and
`models/*.yaml` turns each metric into SQL.

---

## Part 3. Warehouse

### Task 9. Build the warehouse in BigQuery

⏱ about 3 min · commands: about 1:10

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
| fct_sales | 18,058,177 |
| fct_inventory_weekly | 1,529,220 |
| fct_nps | 162,075 |

It also prints what it billed (about 1.4 GiB) and writes the table and column
descriptions from `warehouse/schema.yaml`. Running it again rebuilds exactly
the same tables.

### Task 10. Look at the warehouse

⏱ about 3 min · commands: about 10 s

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

🔹 **Optional:** open BigQuery Studio in the console, find `workshop_dw` and
open `fct_sales`: the **Schema** tab shows a description for every column, and
the **Lineage** tab shows the tables it was built from (`dim_date`,
`dim_store`, `dim_product`, `dim_customer`, `dim_promotion`). Lineage takes a
few minutes to appear after the build.

**What you just did:** a star schema in BigQuery (5 dimensions, 3 facts) with
stories planted in the data for the agents to find, and a description on every
table and column, from `warehouse/schema.yaml`.

---

## Part 4. Knowledge

### Task 11. Create the business glossary in Knowledge Catalog

⏱ about 3 min · commands: about 1:15

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
uv run mirante dw glossary
```

**Check:** it prints `22 terms in 4 categories`, `linked terms to columns`
(`23 new links` the first time) and `linked related terms` (`21 new links`
the first time). If you run it again, both say `0 new links`.

🔹 **Optional:** in the console, open **Knowledge Catalog** › **Glossaries** › `retail-workshop`:
each term links to the columns it defines (`fct_sales.net_amount` and others)
and to its related terms (Net revenue to Gross margin, Store region to
Customer region...).
The terms come from `warehouse/glossary.yaml`.

### Task 12. Create the BigQuery data agent

⏱ about 2 min · commands: about 20 s

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
uv run mirante dw agent
echo "export MIRANTE_DATA_AGENT=$(uv run mirante dw agent-name)" >> ~/mirante.env
tail -1 ~/mirante.env
```

**Check:** it prints `created data agent` (or `updated`, if you run it again)
and `17 verified queries, 22 glossary terms`, and the last line is
`export MIRANTE_DATA_AGENT=projects/.../dataAgents/retail-workshop`.

A deleted data agent keeps its id for 30 days. If you run the lab again after
Task 22, the new agent gets the next free id (`retail-workshop-2`), and
`dw agent-name` prints whichever one is live.

The data agent gets the tables, their descriptions, the glossary terms and
verified queries compiled from the same metrics as the dashboards.

🔹 **Optional:** in the console, open **BigQuery** › **Agents** to see it and
chat with it there.

> 🔹 **Optional: profile the facts.** A data profile scan measures every
> column: share of nulls, distinct values, ranges and the most common values.
> Knowledge Catalog publishes it on the table's page (BigQuery Studio ›
> `fct_sales` › **Data profile**), so people and agents see what the data
> really holds, not only what the descriptions say. It reads a 10% sample of
> `fct_sales` and the whole of the two smaller facts. ⏱ commands: about 1 to 4 min (longer in a new project)
>
> ```bash
> source ~/mirante.env
> cd ~/agentic-bi-workshop
> uv run mirante dw profile
> ```
>
> **Check:** three lines like `fct_sales: succeeded, 20 columns profiled`.

### Task 13. Check the cost so far

⏱ about 1 min · commands: a few seconds

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
uv run mirante dw cost
```

**Check:** it stores about 2.5 GiB, a few cents a month.

**What you just did:** gave the warehouse its business meaning. The glossary
in Knowledge Catalog (from `warehouse/glossary.yaml`) says what each term is
and which column holds it, and the data agent reads the descriptions, the
glossary and verified queries built from the same metrics as the dashboards.

---

## Part 5. Agents

### Task 14. Run the app on BigQuery, with the agents

⏱ about 3 min · commands: about 30 s (web build, then start)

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

It starts in seconds: the web app built in Task 8 is reused. **Check:** the line that starts
with `Mirante BI on` ends with
`source=bigquery  agent=gemini-4-hydrogen  data_agent=on`.
Open **Web Preview** › **Preview on port 8080** again: the numbers are now the
real ones from BigQuery, the header says `data: bigquery`, and the dot next to
**Ask the data** is lit (orange; grey means the agent is off).

Keep the app running for Tasks 15 and 16.

### Task 15. Ask the agents

⏱ about 15 min · commands: 20 to 90 s per answer; the exploratory one 1 to 2 min

The chat has two engines. **Semantic agent** is our ADK `analyst`: official
numbers from the metrics, and it hands off to the data agent when no metric
fits. **BigQuery data agent** talks to Google's data agent directly.

In the chat, with **Semantic agent** selected, ask each question and compare
with the expected answer:

| Question | What you should see |
|---|---|
| Which channel grows the fastest? | App, about +38% |
| Did the Home Mega Sale pay off? | No: revenue went up, but the margin turned negative |
| Is Fashion returned more online than in stores? | Yes, about 18% against 6% |
| What is out of stock in Recife? | Electronics, from June 2026 |
| Why did NPS drop in Q3 2026? | Online orders delivered to the South, about Delivery |
| At what time of day do people buy in the physical stores? | Mostly in the afternoon, with a peak around 15h to 16h, marked **exploratory**: no metric has the time of sale, so the analyst asked the data agent. This one takes a minute or two. |

Each browser tab is one conversation: the agent remembers what you asked
before. Reload the page to start a fresh one, so an answer is not taken from
memory. Under each answer, **See the SQL** shows exactly what ran.

🔹 **Optional:** switch to **BigQuery data agent**, reload the page, and ask
the same questions: it writes its own SQL, guided by the glossary and the
verified queries. Compare its answers and its SQL with the semantic agent's.

> 🔹 **Optional: explore like an analyst.** Reload the page and keep one
> conversation going, each question building on the last. A route that works:
>
> 1. *What stands out in 2026?* The agent finds the planted problems by
>    itself. Pick one and ask *why*, then *since when*, then *where*.
> 2. *How long did the Goiânia store take to reach the older mall stores?*
>    (the ramp-up of a new store)
> 3. *How does the category mix change between the stores, the website and the
>    app?*
> 4. *Which categories are bought together in the same order?* (the data
>    agent writes this one)
> 5. *How does the average ticket change by loyalty tier?* and *Do younger
>    customers pay differently?*
> 6. *Do customers who bought with a promotion return more?* Here the honest
>    answer is "not really": a good agent says so instead of forcing an
>    insight.
> 7. *Go back to the second question: what was the answer?* (the session
>    remembers)
>
> Check one number of each answer with **See the SQL**. More questions, by
> kind, are in `adk/evals/question_bank.yaml`; `uv run python
> adk/evals/run_bank.py` asks them all and writes a report. Keep the app
> running and run it in a second Cloud Shell tab (the **+** button), after
> `source ~/mirante.env && cd ~/agentic-bi-workshop`. It takes a while: each
> question is a full agent answer.

### Task 16. Ask the agent for a dashboard

⏱ about 6 min · commands: the designer takes 1 to 2 min

In the chat, with **Semantic agent**, ask:

```
Build a dashboard about returns: where, which categories and why.
```

**Check:** the answer has a button **Open draft: <id>**; the designer picks
the id, so it changes from run to run (`returns_overview`,
`product_returns`...). It opens a dashboard marked **Draft**. Review the
charts, then click **Publish**. It now appears in the dashboard list at the
top, and a new file `<id>.yaml` is in `dashboards/` (after you stop the app,
see it with `ls ~/agentic-bi-workshop/dashboards`).

> 🔹 **Optional, try it:** the agents' model is one setting. Stop the app, run
> `echo 'export MIRANTE_AGENT_MODEL=gemini-4-neon' >> ~/mirante.env`, then
> `source ~/mirante.env && make run`, and ask for the same dashboard. Neon
> reasons more, takes about twice as long and costs about three times as much.
> Switch back with `gemini-4-hydrogen` the same way.

Press `Ctrl+C` in Cloud Shell to stop the app.

### Task 17. Watch the agents think (ADK dev UI)

⏱ about 6 min · commands: starts in seconds; 30 to 60 s per answer

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
make adk-web
```

Open **Web Preview** › **Change port** › `8000` › **Change and Preview**. Pick `mirante_agent`, ask a
question, and open each step: the model call, the tool it chose, the
arguments and the rows that came back.

Press `Ctrl+C` to stop it.

> 🔹 **Optional: grade the agents.** An agent is only as good as its answers,
> so ADK can grade them: `adk eval` asks the six questions of Task 15 and a
> judge model compares each answer with the expected one
> (`adk/evals/retail_stories.evalset.json`). Change a prompt in
> `src/mirante/*.md`, run it again, and see whether the agents got better or
> worse. ⏱ commands: about 6 min (the first run also installs the evaluation packages)
>
> ```bash
> source ~/mirante.env
> cd ~/agentic-bi-workshop
> make adk-eval
> ```
>
> **Check:** a table with the six cases, each with a score from 0 to 1 and
> `PASSED` or `FAILED`; most pass.

**What you just did:** ran three ADK agents on real data. Official numbers
came from the semantic layer, exploratory ones from the BigQuery data agent,
and a new dashboard came from the designer, as a draft that you published.

---

## Part 6. Cloud Run

Until now the app ran inside your Cloud Shell. Here you deploy it as a
service: Cloud Build turns the repository into a container (the `Dockerfile`),
and Cloud Run runs it with its own service account, which only has the
roles the app needs.

### Task 18. Turn on the deploy APIs and pick a region

⏱ about 2 min · commands: a few seconds (a new project: about 1 min)

```bash
source ~/mirante.env
grep -q 'REGION=' ~/mirante.env || echo 'export REGION=us-central1' >> ~/mirante.env
source ~/mirante.env
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com
gcloud services list --enabled --format='value(config.name)' | grep -E '^(run|cloudbuild|artifactregistry)\.' | sort
```

**Check:** three lines: `artifactregistry.googleapis.com`,
`cloudbuild.googleapis.com` and `run.googleapis.com`. The region is
`us-central1`, next to the `US` dataset.

### Task 19. Create the service accounts

⏱ about 2 min · commands: about 0:45 (it waits 15 s for the new accounts)

Two accounts, each with only what it needs: `mirante-build` builds the
container, `mirante-run` is the identity of the running app.

```bash
source ~/mirante.env
cat >> ~/mirante.env <<'EOF'
export BUILD_SA=mirante-build@$PROJECT_ID.iam.gserviceaccount.com
export RUN_SA=mirante-run@$PROJECT_ID.iam.gserviceaccount.com
EOF
source ~/mirante.env
gcloud iam service-accounts describe "$BUILD_SA" >/dev/null 2>&1 || gcloud iam service-accounts create mirante-build --display-name="Mirante build"
gcloud iam service-accounts describe "$RUN_SA" >/dev/null 2>&1 || gcloud iam service-accounts create mirante-run --display-name="Mirante app"
sleep 15  # a new service account takes a few seconds to be usable
grant() {  # grant <account> <role>, retried while the account settles
  for i in 1 2 3 4 5; do
    gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$1" --role="$2" \
      --condition=None --quiet >/dev/null 2>&1 && echo "ok  $2" && return
    sleep 10
  done
  echo "FAILED  $2"
}
grant "$BUILD_SA" roles/run.builder
for ROLE in roles/bigquery.jobUser roles/geminidataanalytics.dataAgentUser \
            roles/cloudaicompanion.user roles/aiplatform.user; do
  grant "$RUN_SA" "$ROLE"
done
# read access to the warehouse dataset only, not to every dataset in the project
GRANTED=""
for i in 1 2 3 4 5; do
  bq query --project_id="$PROJECT_ID" --use_legacy_sql=false --quiet \
    "GRANT \`roles/bigquery.dataViewer\` ON SCHEMA \`$PROJECT_ID.$MIRANTE_DATASET\` TO 'serviceAccount:$RUN_SA'" \
    >/dev/null 2>&1 && GRANTED=1 && break
  sleep 10
done
[ -n "$GRANTED" ] && echo "ok  bigquery.dataViewer on $MIRANTE_DATASET" || echo "FAILED  bigquery.dataViewer on $MIRANTE_DATASET"
```

**Check:** six lines that start with `ok`, none with `FAILED`.

| Account | Role | Why |
|---|---|---|
| mirante-build | `run.builder` | build the container and store it in Artifact Registry |
| mirante-run | `bigquery.dataViewer`, on the dataset only | read the warehouse, and nothing else in the project |
| mirante-run | `bigquery.jobUser` | run queries |
| mirante-run | `geminidataanalytics.dataAgentUser` | chat with the data agent |
| mirante-run | `cloudaicompanion.user` | Gemini for Google Cloud, which the data agent runs on |
| mirante-run | `aiplatform.user` | Gemini on Vertex AI, for the ADK agents |

### Task 20. Deploy to Cloud Run

⏱ about 5 min · commands: about 2:30 (the image build on Cloud Build is about 1:30); the first deploy in a new project takes up to 8 min, while gcloud creates the image repository and the source bucket

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
gcloud run deploy mirante --source . --region "$REGION" --quiet \
  --build-service-account "projects/$PROJECT_ID/serviceAccounts/$BUILD_SA" \
  --service-account "$RUN_SA" \
  --no-allow-unauthenticated \
  --max-instances 1 --memory 1Gi --cpu 1 --timeout 300 \
  --set-env-vars "GOOGLE_CLOUD_PROJECT=$PROJECT_ID,MIRANTE_DATASET=$MIRANTE_DATASET,GOOGLE_GENAI_USE_VERTEXAI=true,GOOGLE_CLOUD_LOCATION=global,MIRANTE_AGENT_MODEL=$MIRANTE_AGENT_MODEL,MIRANTE_DATA_AGENT=$MIRANTE_DATA_AGENT"
```

It uploads the code, builds the container on Cloud Build (you see the steps:
the web app with Node, then the Python app) and starts the service. The first
time it also creates the Artifact Registry repository `cloud-run-source-deploy`.

**Check:** it ends with `Service [mirante] revision [mirante-00001-...] has
been deployed and is serving 100 percent of traffic` and a `Service URL`.

Why these settings:

* `--no-allow-unauthenticated`: only people you allow can open it, so nobody
  else spends your Gemini and BigQuery budget.
* `--max-instances 1`: chats and dashboard drafts live in the app's memory and
  disk, so everyone must reach the same instance. They are lost when the
  service restarts; dashboards you want to keep go into `dashboards/` in the
  repository before you deploy.
* `--timeout 300`: an agent answer can take more than a minute.

### Task 21. Open the deployed app

⏱ about 4 min · commands: the proxy starts in seconds; answers take 25 to 45 s

The service is private, so open it through a proxy that signs you in:

```bash
source ~/mirante.env
gcloud run services proxy mirante --region "$REGION" --port 8080
```

If it asks to install a component, answer `Y`. If it says the component manager
is disabled, run `sudo apt-get install -y google-cloud-cli-cloud-run-proxy` and
then the block again. When it prints
`Proxying to Cloud Run service [mirante]`, open **Web Preview** › **Preview on
port 8080**.

**Check:** the same dashboard as in Task 14 opens, the header says
`data: bigquery`, and the chat answers "Which channel grows the fastest?" with
App, about +38%. This answer now comes from Cloud Run, as the `mirante-run`
service account.

If a draft you just made answers `Not found`, or the chat forgets the
conversation, Cloud Run started a new instance: chats and drafts live in the
instance's memory (Task 20). It happens most in the first minutes after a
deploy. Reload the page and ask again.

Press `Ctrl+C` to stop the proxy; the service keeps running.

🔹 **Optional:** to let a colleague open it with their own proxy, give them
the invoker role:
`gcloud run services add-iam-policy-binding mirante --region "$REGION" --member=user:their-account@example.com --role=roles/run.invoker`.

🔹 **Optional:** to see the logs of the service:
`gcloud run services logs read mirante --region "$REGION" --limit 20`.

**What you just did:** the same app, built into a container by Cloud Build and
running on Cloud Run as a private service, with a service account that only
has the roles it needs.

---

## Part 7. Clean up

### Task 22. Delete everything the lab created

⏱ about 3 min · commands: about 1 min

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
gcloud run services delete mirante --region "$REGION" --quiet
gcloud artifacts repositories delete cloud-run-source-deploy --location "$REGION" --quiet
# take the roles away first, so no "deleted:serviceAccount" entries stay in the policy
for ROLE in roles/bigquery.jobUser roles/geminidataanalytics.dataAgentUser \
            roles/cloudaicompanion.user roles/aiplatform.user; do
  gcloud projects remove-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$RUN_SA" \
    --role="$ROLE" --condition=None --quiet >/dev/null 2>&1
done
gcloud projects remove-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$BUILD_SA" \
  --role=roles/run.builder --condition=None --quiet >/dev/null 2>&1
gcloud iam service-accounts delete "$RUN_SA" --quiet
gcloud iam service-accounts delete "$BUILD_SA" --quiet
uv run mirante dw clean --yes
bq show "$PROJECT_ID:$MIRANTE_DATASET" >/dev/null 2>&1 && echo "dataset still there" || echo "dataset deleted"
```

**Check:** each command says it deleted its item (or that it was not found,
if you skipped a task), `dw clean` lists the data agent, links, terms,
categories, glossary and dataset, and the last line says `dataset deleted`.
Many lines `related ...: not found` are expected: deleting a term already
removes its links to related terms.

`gcloud run deploy --source` also left the uploaded source in a Cloud Storage
bucket, a few MB. To delete it too (only the buckets the deploy created, named
after your project):

```bash
source ~/mirante.env
for B in "run-sources-$PROJECT_ID-$REGION" "${PROJECT_ID}_cloudbuild"; do
  gcloud storage buckets describe "gs://$B" >/dev/null 2>&1 && gcloud storage rm -r "gs://$B" --quiet
done
gcloud storage buckets list --format='value(name)' | grep -E "^(run-sources-$PROJECT_ID|${PROJECT_ID}_cloudbuild)" || echo "buckets deleted"
```

**Check:** the last line says `buckets deleted`.

🔹 **Optional:** if you created a project only for this lab, you can delete
the whole project too: `gcloud projects delete "$PROJECT_ID"`. To use Cloud
Shell for something else afterwards, also remove your settings:
`rm ~/mirante.env`, then open a new tab.

---

## When something goes wrong

| You see | Do this |
|---|---|
| `command not found: uv` or `mirante` after Cloud Shell restarted | `source ~/mirante.env`, then `cd ~/agentic-bi-workshop` |
| `403` / `Permission denied` / `PERMISSION_DENIED` | Task 4: check the roles of the account in `gcloud auth list` |
| `quota project` or `API not enabled` | Task 3, then Task 5 (`set-quota-project`) |
| `default credentials were not found` or `Reauthentication is needed` | Cloud Shell restarted: Task 5 again |
| `Forbidden: host not allowed` or `origin not allowed` on port 8000 | start the dev UI with `make adk-web`, not with `adk web` |
| errors with an account that is not your workshop account | Task 5 again: ADC belong to whoever signed in last |
| `Address already in use` on 8080 | an app is still running: press `Ctrl+C` in its tab, or `pkill -f mirante` |
| the chat says the data agent is off | Task 12 again, then `source ~/mirante.env` and `make run` |
| `gcloud run deploy` fails with `PERMISSION_DENIED` on the build | Task 19: check the `ok run.builder` line; wait a minute and deploy again |
| the deployed app answers `403` in the chat | Task 19: the `mirante-run` roles; then deploy again (Task 20) |
| the proxy says `port 8080 already in use` | the local app is still running: stop it with `Ctrl+C`, or use `--port 8081` and preview port 8081 |
