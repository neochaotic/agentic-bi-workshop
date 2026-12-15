# Lab: agentic BI on Google Cloud

You will build a retail data warehouse in BigQuery, describe it in Knowledge
Catalog, create a BigQuery data agent, deploy a BI app on Cloud Run, and ask
its agents (built with the Agent Development Kit) questions and dashboards.

Every step is a block to copy and paste into **Cloud Shell**. Run them in
order and do not skip any. After you paste a block, press **Enter** so its last
line runs too. If a check does not match, stop there and look at
[When something goes wrong](#when-something-goes-wrong).

**How to read the blocks.** Each block has a label above it:

| Label | What it means |
|---|---|
| ▶ **Run** | creates or changes something. Paste it. |
| 🔍 **Check** | only looks. Paste it too: it changes nothing, so it is safe to run as often as you like. |
| ⚠️ **Only if ...** | a fix, folded away. Open it **only** if the check above it failed, with the message it names. If your check passed, skip it. |
| 🔹 **Optional** | shows you something or tries a variation. Skipping it never breaks a later task. |

**Times.** Each task starts with a line like
`⏱ Task: 3 min · ⚙️ Commands: 15 s`. **Task** is the time to read, paste and
check it; **Commands** is how long the blocks themselves run, so you know a
long command has not hung. The times are averages of up to three full runs; a
command that takes three times longer is probably stuck: press `Ctrl+C` and
paste the block again.

**Two Cloud Shell tabs.** From Task 8 on you keep two tabs: **tab 1** for the
blocks, and an **app tab** for whatever keeps running (the app, the proxy to
Cloud Run, the ADK dev UI). That way tab 1 is always free.

**Which app am I looking at?** You open the app three times, each time for a
different reason:

| Task | Where it runs | Data | Why |
|---|---|---|---|
| 8 | Cloud Shell, app tab, port 8080 | made-up numbers | a first look, before the warehouse exists |
| 16 to 18 | **Cloud Run**, opened through a proxy on port 8080 | BigQuery, as the service account `mirante-run` | the real app: you ask the agents and build a dashboard here |
| 19 | Cloud Shell, app tab, port 8000 (ADK dev UI) | BigQuery, as you | under the hood: each step of the agents |

The banner the app prints when it starts says which one it is
(`in Cloud Shell` or `on Cloud Run`, and `data: made-up sample numbers` or
`data: BigQuery`).

Everything is **required** unless it is marked 🔹 **Optional**. How the pieces
fit together is in [ARCHITECTURE.md](ARCHITECTURE.md). Read it before Part 4 if
you can.

**Before you start** you need:

* a Google account, and a Google Cloud project with **billing on** where you
  are **Owner** (your instructor gives you one, or you create it before the
  lab in the console);
* Chrome or another current browser. Nothing is installed on your computer:
  everything runs in Cloud Shell.

| Part | What you get |
|---|---|
| 1. Project | your project checked, the warm-up started, the app's credentials |
| 2. Code | the workshop app, running on made-up data |
| 3. Warehouse | 8 tables and about 18 million sales lines in BigQuery |
| 4. Knowledge | descriptions, a business glossary and a BigQuery data agent |
| 5. Cloud Run | the BI app on Cloud Run, with its own service account, open in your browser |
| 6. Agents | questions and a new dashboard, asked to the deployed app |
| 7. Under the hood | the ADK dev UI: each step the agents take |
| 8. Clean up | everything deleted |

It takes about **75 minutes** at a relaxed pace. The setup that teaches
nothing by itself (the APIs, the tools, the packages, the web build, the
service accounts and a first Cloud Run deploy) runs as a **warm-up** in the
background from Task 3 on, about 4 to 6 minutes, while you follow the
explanations. The warehouse, the glossary and the data agent you build
yourself, in Parts 3 and 4.

**What it costs**, per participant: building the warehouse bills about
1.4 GiB of queries and stores about 2.5 GiB (US$ 0.05 a month). Using it reads
more: each dashboard page reads up to about 2 GB when it opens, and each agent
answer 0.1 to 4 GB, so the whole lab reads 20 to 50 GB. BigQuery's first TiB
each month is free per billing account, and after that it is US$ 6.25 per TiB,
so a class of 30 sharing one billing account spends a few dollars at most.
Gemini adds a few cents per participant, and Cloud Run and Cloud Build stay
within their free tiers for a lab. Part 8 deletes it all.

> If your billing account only lasts 24 hours (common in workshops), finish
> within that window: when it ends, BigQuery, Gemini and Cloud Run stop
> working. Part 8 is then optional, but it is good practice.

**Pacing**, for the instructor (minutes from the start, at a relaxed pace):

| Part | Tasks | Takes | Clock | The warm-up meanwhile |
|---|---|---|---|---|
| 1. Project | 1 to 5 | 8 min | 0 to 8 | started in Task 3: APIs, packages and web app ready in under 1 min; then the service accounts |
| 2. Code | 6 to 8 | 8 min | 8 to 16 | the deploy runs (about 3 min) |
| 3. Warehouse | 9 to 10 | 6 min | 16 to 22 | done; the warehouse build runs 1:10 |
| 4. Knowledge | 11 to 13 | 6 min | 22 to 28 | glossary 1:10, data agent 10 s |
| 5. Cloud Run | 14 to 16 | 8 min | 28 to 36 | only a 20 s update: the warm-up deployed already |
| 6. Agents | 17 to 18 | 28 min | 36 to 64 | each answer 15 to 60 s; the longest part, keep time here |
| 7. Under the hood | 19 | 6 min | 64 to 70 | |
| 8. Clean up | 20 | 4 min | 70 to 74 | |

**Average time of the commands**, without reading or explaining:

| Task | Command | Average |
|---|---|---|
| 1 to 5 | settings, billing, start of the warm-up, roles, credentials | under 0:30 each |
| 3 | the warm-up, in the background | about 4:00 |
| 6 | check the tools | 0:01 |
| 7 | tests | 0:15 |
| 8 | start the app on made-up data | 0:03 |
| 9 | build the warehouse | 1:10 |
| 9, 11, 12 | `dw status` | 0:02 |
| 10 | look at the warehouse | 0:07 |
| 11 | glossary | 1:10 |
| 12 | data agent | 0:10 |
| 12 | 🔹 data profile | 2:00 |
| 13 | cost | 0:03 |
| 14 | service accounts | 0:45 |
| 15 | connect the data agent to the service | 0:20 |
| 15 | 🔹 build and deploy again | 2:30 |
| 16 | start the proxy | 0:02 |
| 17 | each answer | 0:35; the exploratory one 1:00 |
| 18 | the designer writes a dashboard | 1:20 |
| 19 | start the ADK dev UI; each answer | 0:03; 0:30 |
| 19 | 🔹 grade the agents | 3:30 |
| 20 | clean up, both blocks | 1:40 |

---

## Part 1. Project

### Task 1. Open Cloud Shell and pick a project

⏱ Task: 3 min · ⚙️ Commands: 15 s

1. Open [console.cloud.google.com](https://console.cloud.google.com) and sign
   in with the account you use for the workshop.
2. Click **Activate Cloud Shell** (the `>_` icon, top right) and wait for the
   prompt. The first `gcloud` command may open a window that asks you to
   authorize: click **Authorize**.
3. Save your settings. Paste the block as it is: it finds the project you
   opened Cloud Shell in (shown in parentheses in the prompt, like
   `you@cloudshell:~ (bi-lab-ana-123)$`) and saves it.

▶ **Run**

```bash
PROJECT_ID=""
for P in "$(env -u CLOUDSDK_CORE_PROJECT gcloud config get-value project 2>/dev/null)" \
         "$DEVSHELL_PROJECT_ID" "$GOOGLE_CLOUD_PROJECT"; do
  [ -n "$P" ] && gcloud projects describe "$P" --format='value(projectId)' >/dev/null 2>&1 \
    && PROJECT_ID=$P && break
done
if [ -n "$PROJECT_ID" ]; then
gcloud config set project "$PROJECT_ID" --quiet 2>/dev/null
grep -qsx "export PROJECT_ID=$PROJECT_ID" ~/mirante.env || : > ~/mirante.env  # a new project starts afresh
setting() { grep -q "^export $1=" ~/mirante.env || echo "export $1=$2" >> ~/mirante.env; }
setting PROJECT_ID "$PROJECT_ID"
setting CLOUDSDK_CORE_PROJECT "$PROJECT_ID"
setting GOOGLE_CLOUD_PROJECT "$PROJECT_ID"
setting GOOGLE_CLOUD_QUOTA_PROJECT "$PROJECT_ID"
setting MIRANTE_DATASET workshop_dw
setting REGION us-central1
setting BUILD_SA "mirante-build@$PROJECT_ID.iam.gserviceaccount.com"
setting RUN_SA "mirante-run@$PROJECT_ID.iam.gserviceaccount.com"
setting GOOGLE_GENAI_USE_VERTEXAI true
setting GOOGLE_CLOUD_LOCATION global
setting MIRANTE_AGENT_MODEL gemini-4-hydrogen
setting PATH '"$HOME/.local/bin:$PATH"'
source ~/mirante.env
gcloud projects describe "$PROJECT_ID" --format='value(projectId,lifecycleState)'
echo "settings saved"
else
echo "NO PROJECT: open the console in your lab project (project picker at the top), reopen Cloud Shell and run this block again."
fi
```

**Check:** it prints your project id and `ACTIVE`, then `settings saved`. If
it says `NO PROJECT`, pick your project at the top of the console, close and
reopen Cloud Shell, and run the block again.

`~/mirante.env` keeps your settings, and makes every `gcloud` command use this
project. Cloud Shell disconnects after about 40 minutes without use and forgets
variables when it restarts; your home folder (this file and the code) stays.
That is why every block below starts with `source ~/mirante.env`. After a
restart, continue from the task where you stopped; if it complains about
credentials, do Task 5 again.

### Task 2. Check that billing is on

⏱ Task: 1 min · ⚙️ Commands: 2 s

🔍 **Check**

```bash
source ~/mirante.env
gcloud billing projects describe "$PROJECT_ID" --format='value(billingEnabled)'
```

**Check:** it prints `True`. If it prints `False`, the project has no
billing account: ask your instructor, or link one in the console (**Billing** ›
**Link a billing account**). BigQuery and Gemini do not work without it.

### Task 3. Start the warm-up

⏱ Task: 2 min · ⚙️ Commands: 5 s; the warm-up then runs 4 to 6 min in the background

This block gets the code and starts the **warm-up**: a script
(`scripts/warmup.sh`) that does, in the background, the slow setup you do not
need to watch. While it runs, keep going: the tasks below explain each piece,
and each one waits for its step when it needs it.

▶ **Run**

```bash
source ~/mirante.env
cd ~
if [ -d agentic-bi-workshop ]; then git -C agentic-bi-workshop pull --ff-only; \
else git clone https://github.com/neochaotic/agentic-bi-workshop.git; fi
cd ~/agentic-bi-workshop
scripts/warmup.sh start
```

**Check:** it prints `warm-up started in the background` and a list of steps,
the first ones `running`. The block returns at once: that is expected, the
work goes on in the background.

🔍 **Check** where it is, at any time:

```bash
~/agentic-bi-workshop/scripts/warmup.sh status
```

| Step | What it does | Average | Explained in |
|---|---|---|---|
| `apis` | turns on the Google Cloud APIs (list below) | 0:10 | this task |
| `tools` | installs `uv` and Node 22 in Cloud Shell | 0:01 | Task 6 |
| `deps` | Python 3.14 and the packages, pinned in `uv.lock` (`uv sync`) | 0:05 | Task 6 |
| `web` | builds the web app (`make web`) | 0:10 | Task 8 |
| `accounts` | the two service accounts of the Cloud Run app, and their roles | 0:55 | Task 14 |
| `deploy` | builds the container on Cloud Build and deploys it to Cloud Run (the data agent is added in Task 15) | 2:50 | Task 15 |

`apis`, `accounts` and `deploy` run one after the other, about 4 min in all;
`tools`, `deps` and `web` run at the same time as them. The deploy is the one
that varies: up to 8 min in a new project.

🔹 **Optional:** to watch it, open a second Cloud Shell tab (the **+** next to
the tab name) and run `watch -n 5 ~/agentic-bi-workshop/scripts/warmup.sh status`;
`Ctrl+C` stops watching, not the warm-up.

<details>
<summary>⚠️ <b>Only if a step says <code>FAILED</code></b></summary>

`scripts/warmup.sh log <step>` shows why, and `scripts/warmup.sh run <step>`
runs it again in front of you; then `scripts/warmup.sh start` resumes the
rest. A newly enabled API can answer `403` for a few minutes: if a step fails
with `403` right at the start, wait 2 minutes and run it again.

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
scripts/warmup.sh log apis      # put the step that failed here
```

</details>

The APIs the `apis` step turns on:

| API | Used for |
|---|---|
| `bigquery` | the warehouse and every query |
| `dataplex` | Knowledge Catalog: the business glossary and its links to columns |
| `geminidataanalytics` | the BigQuery data agent |
| `cloudaicompanion` | Gemini for Google Cloud, which the data agent runs on |
| `aiplatform` | Gemini on Vertex AI, for the app's agents |
| `cloudresourcemanager` | the project number, which catalog names use |
| `datalineage` | records which query built each table; it must be on a few minutes before the build (Task 9), which the warm-up gives it |
| `run`, `cloudbuild`, `artifactregistry` | the deploy: Cloud Build builds the container, Artifact Registry stores it, Cloud Run runs it |

### Task 4. Check your roles

⏱ Task: 1 min · ⚙️ Commands: 3 s

As project Owner you already have every role the lab needs.

🔍 **Check**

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

### Task 5. Check the app's credentials

⏱ Task: 1 min · ⚙️ Commands: 2 s

The app and its scripts use Application Default Credentials (ADC). Cloud Shell
already gives them your signed-in account, so there is nothing to sign in
again. Your project pays for the API calls (the quota project, saved in
Task 1).

🔍 **Check**

```bash
source ~/mirante.env
gcloud auth application-default print-access-token >/dev/null 2>&1 \
  && echo "ADC ok, quota project $GOOGLE_CLOUD_QUOTA_PROJECT" \
  || echo "NO ADC: open the fix below"
```

**Check:** it prints `ADC ok, quota project` and your project id. Then go on
to Part 2.

<details>
<summary>⚠️ <b>Only if it said <code>NO ADC</code></b> (or a later task fails with <code>default credentials were not found</code>)</summary>

Sign in, then run the check above again. Open the link it prints, choose the
**same account** as in Task 1, allow access, and paste the code back:

```bash
source ~/mirante.env
gcloud auth application-default login --no-launch-browser
gcloud auth application-default set-quota-project "$PROJECT_ID"
```

</details>

**What you just did:** picked your project and checked its billing and your
roles, started the warm-up (the APIs and the rest of the setup), and checked
the credentials the app uses to call BigQuery, Knowledge Catalog and Gemini.

---

## Part 2. Code

### Task 6. The tools

⏱ Task: 2 min · ⚙️ Commands: 1 s (the warm-up's `deps` step is done by now)

The warm-up installed `uv` (Python's package manager) and Node 22, and
`uv sync` downloaded Python 3.14 and the exact packages pinned in `uv.lock`, so
everyone has the same versions.

`scripts/warmup.sh wait <step>` runs nothing again: it waits until that
warm-up step is done, and returns at once if it already is. You will see it in
a few tasks.

🔍 **Check**

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
scripts/warmup.sh wait deps
uv --version
node --version
```

**Check:** `deps done`, then a `uv` version and `v22` or newer.

<details>
<summary>⚠️ <b>Only if it said <code>FAILED</code></b></summary>

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
scripts/warmup.sh run tools
scripts/warmup.sh run deps
```

</details>

### Task 7. Run the tests

⏱ Task: 2 min · ⚙️ Commands: 15 s

▶ **Run**

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
uv run pytest -q
```

**Check:** the last line says `passed`, with no `failed`.

### Task 8. First look, on made-up data

⏱ Task: 5 min · ⚙️ Commands: 3 s to start (the warm-up built the web app)

The app now runs **inside Cloud Shell**, not on Cloud Run yet (that is
Part 5), on made-up numbers, because the warehouse does not exist yet. A web
server keeps its terminal busy while it runs, so it gets a tab of its own.

1. Open the **app tab**: click the **+** next to the Cloud Shell tab name. A
   new tab opens with a fresh prompt.
2. In the **app tab**, paste:

   ▶ **Run** (app tab)

   ```bash
   source ~/mirante.env
   cd ~/agentic-bi-workshop
   scripts/warmup.sh wait web
   make sample
   ```

3. Wait for the line `✅ Mirante BI is running in Cloud Shell · data: made-up
   sample numbers`. The terminal then stays busy, with no prompt: that is
   expected, the app is running. It never prints "done"; answers appear in the
   browser, and the terminal only prints one short line per question.
4. Click **Web Preview** (the eye icon in the Cloud Shell toolbar) ›
   **Preview on port 8080**. The app opens in a new browser tab.
5. Ask the chat: `What was the net revenue by channel in 2026?`. Remember the
   answer: you will ask the same question on real data in Task 17.
6. Back in the **app tab**, press `Ctrl+C`. It prints `App stopped`. Go back
   to **tab 1** for the next task.

**Check:** the dashboard "Maré retail" opens with its pages as tabs at the
top, and a strip that says **Made-up numbers**. The chat answers: the ADK
agent is on (Task 1 set its model), but its numbers are as made up as the
charts. Only the BigQuery data agent is off: it does not exist yet (Task 12).

<details>
<summary>⚠️ <b>Only if <code>web</code> said <code>FAILED</code></b></summary>

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
scripts/warmup.sh run web
```

Then paste the block of step 2 again, in the app tab.

</details>

**What you just did:** ran the app and saw its dashboard on made-up numbers.
The dashboard is `dashboards/sales.yaml`: it only names metrics, and
`models/*.yaml` turns each metric into SQL.

---

## Part 3. Warehouse

### Task 9. Build the warehouse in BigQuery

⏱ Task: 3 min · ⚙️ Commands: 1:10

The tables are generated inside BigQuery by the SQL in `warehouse/sql`, the
same data every time.

▶ **Run**

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
uv run mirante dw build
```

It ends with `== build done`. It also prints what it billed (about 1.4 GiB)
and writes the table and column descriptions from `warehouse/schema.yaml`.
Running it again rebuilds exactly the same tables.

🔍 **Check** what is in your project now (use it at any time):

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
uv run mirante dw status
```

**Check:** the row counts are exactly these, and the glossary and the data
agent say `not created yet`: they come in Tasks 11 and 12.

| Table | Rows |
|---|---|
| dim_customer | 400,000 |
| dim_date | 1,065 |
| dim_product | 1,500 |
| dim_promotion | 18 |
| dim_store | 50 |
| fct_inventory_weekly | 1,529,220 |
| fct_nps | 162,075 |
| fct_sales | 18,058,177 |

### Task 10. Look at the warehouse

⏱ Task: 3 min · ⚙️ Commands: 7 s

🔍 **Check**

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

If `bq` first prints `RequestsDependencyWarning: urllib3 ... doesn't match a
supported version`, ignore it: it is a harmless warning of the `bq` tool in
Cloud Shell, and the result below it is right.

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

⏱ Task: 3 min · ⚙️ Commands: 1:10

▶ **Run**

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
uv run mirante dw glossary
```

It prints `22 terms in 4 categories`, `linked terms to columns` (`27 new
links` the first time), `linked related terms` (`21 new links` the first
time), `overviews on the glossary, 4 categories and 22 terms`, `calculation
rules on 12 terms, an owner on every term` and `overviews on 8 tables`. If you
run it again, both link lines say `0 new links` and the overviews are written
again.

🔍 **Check**

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
uv run mirante dw status | tail -2
```

**Check:** `glossary retail-workshop: 22 terms`, and the data agent still
`not created yet (Task 12)`.

🔹 **Optional:** in the console, open **Knowledge Catalog** › **Glossaries** ›
**Retail workshop glossary** › **Sales** › **Average ticket**. A good catalog
entry answers the questions people ask before they trust a number:

* **Description** and **Labels**: what it means, its domain and whether it is a
  metric or a dimension.
* **Contacts**: the team that answers for the term (fictional teams here).
* **Overview**: other names people use, the official formula from the semantic
  layer, how to read it and the mistakes to avoid, and an example question with
  the SQL the semantic layer writes for it.
* **Aspects** › **Calculation rule**: the same formula as fields (metric, SQL,
  unit, source file), for programs that read the catalog.
* **Related entries**: the columns that hold it. **Related terms**: where to
  look next.

Then open `fct_sales` in BigQuery (or search it in Knowledge Catalog): its
overview says what a row is, how it joins to each dimension, and which terms
and semantic models use it.

Everything there is generated from `warehouse/glossary.yaml`,
`warehouse/schema.yaml` and `models/*.yaml`, so the catalog cannot drift from
the numbers: **the glossary explains the rule, the semantic layer runs it.**

### Task 12. Create the BigQuery data agent

⏱ Task: 2 min · ⚙️ Commands: 10 s

▶ **Run**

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

🔍 **Check** that everything of Parts 3 and 4 is in place:

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
uv run mirante dw status
```

**Check:** eight tables with their rows, `22 terms`, and `data agent:
projects/.../dataAgents/retail-workshop`. Nothing says `not created yet`.

A deleted data agent keeps its id for 30 days. If you run the lab again after
Task 20, the new agent gets the next free id (`retail-workshop-2`), and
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
> `fct_sales` and the whole of the two smaller facts.
> ⏱ ⚙️ Commands: 1 to 4 min (longer in a new project)
>
> ```bash
> source ~/mirante.env
> cd ~/agentic-bi-workshop
> uv run mirante dw profile
> ```
>
> **Check:** three lines like `fct_sales: succeeded, 20 columns profiled`.

### Task 13. Check the cost so far

⏱ Task: 1 min · ⚙️ Commands: 3 s

🔍 **Check**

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

## Part 5. Cloud Run

The warm-up already deployed the app as a service: Cloud Build turned the
repository into a container (the `Dockerfile`), and Cloud Run runs it with its
own service account, which only has the roles the app needs. Here you give
that account the warehouse, connect the data agent and open the app. From now
on you work in the deployed app, the one your users would open.

### Task 14. The service accounts

⏱ Task: 3 min · ⚙️ Commands: 45 s

Two accounts, each with only what it needs: `mirante-build` builds the
container, `mirante-run` is the identity of the running app. The warm-up's
`accounts` step created them and gave them their project roles. This block
waits for that step, and adds the last role, now that the warehouse exists:
read access to its dataset only, not to every dataset in the project.

▶ **Run**

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
scripts/warmup.sh wait accounts
bq query --project_id="$PROJECT_ID" --use_legacy_sql=false --quiet \
  "GRANT \`roles/bigquery.dataViewer\` ON SCHEMA \`$PROJECT_ID.$MIRANTE_DATASET\` TO 'serviceAccount:$RUN_SA'" \
  && echo "ok  bigquery.dataViewer on $MIRANTE_DATASET"
gcloud projects get-iam-policy "$PROJECT_ID" --flatten='bindings[].members' \
  --filter="bindings.members:serviceAccount:mirante-" --format='value(bindings.role,bindings.members.split(":").slice(1:).join(""))'
bq show --format=prettyjson "$PROJECT_ID:$MIRANTE_DATASET" | grep -B1 -A1 "$RUN_SA"
```

**Check:** `accounts done`, `ok  bigquery.dataViewer`, six lines with a project
role and its account (the table below, without `dataViewer`), and the dataset's
access list shows `mirante-run` as a `READER`. A `RequestsDependencyWarning` from `bq` is
harmless (Task 10).

| Account | Role | Why |
|---|---|---|
| mirante-build | `run.builder` | build the container and store it in Artifact Registry |
| mirante-run | `bigquery.dataViewer`, on the dataset only | read the warehouse, and nothing else in the project |
| mirante-run | `bigquery.jobUser` | run queries |
| mirante-run | `geminidataanalytics.dataAgentUser` | chat with the data agent |
| mirante-run | `cloudaicompanion.user` | Gemini for Google Cloud, which the data agent runs on |
| mirante-run | `aiplatform.user` | Gemini on Vertex AI, for the ADK agents |
| mirante-run | `dataplex.catalogViewer` | read the business terms from Knowledge Catalog |

<details>
<summary>⚠️ <b>Only if <code>accounts</code> said <code>FAILED</code>, or the <code>GRANT</code> said <code>Not found</code></b></summary>

`FAILED`: run the step again in front of you, then the block above again.

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
scripts/warmup.sh run accounts
```

`Not found` on the `GRANT`: the warehouse is missing, do Task 9 first.

</details>

### Task 15. Connect the data agent to the service

⏱ Task: 3 min · ⚙️ Commands: 20 s (the warm-up did the deploy)

📖 **What the warm-up deployed** (nothing to paste): `scripts/warmup.sh`,
function `do_deploy`, ran `gcloud run deploy mirante --source .`. It uploaded
the code, built the container on Cloud Build as `mirante-build` (the web app
with Node, then the Python app), stored it in the Artifact Registry repository
`cloud-run-source-deploy`, and started the service as `mirante-run`, with
these settings:

* `--no-allow-unauthenticated`: only people you allow can open it, so nobody
  else spends your Gemini and BigQuery budget.
* `--max-instances 1`: chats and dashboard drafts live in the app's memory and
  disk, so everyone must reach the same instance.
* `--timeout 600`: a dashboard can take more than two minutes, and the app tries
  again when the model does not answer.

The data agent did not exist yet at that point, so this block adds it to the
service: a new revision with one more setting, without building again.

▶ **Run**

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
scripts/warmup.sh wait deploy
gcloud run services update mirante --region "$REGION" --quiet \
  --update-env-vars "MIRANTE_DATA_AGENT=$MIRANTE_DATA_AGENT"
gcloud run services describe mirante --region "$REGION" \
  --format='value(status.url,spec.template.spec.serviceAccountName,status.latestReadyRevisionName)'
```

**Check:** `deploy done`, then the service URL, `mirante-run@...` and a
revision `mirante-0000...`.

<details>
<summary>⚠️ <b>Only if <code>deploy</code> said <code>FAILED</code></b></summary>

See why, then run the deploy in front of you (about 2:30) and the block above
again:

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
scripts/warmup.sh log deploy
scripts/warmup.sh run deploy
```

</details>

### Task 16. Open the deployed app

⏱ Task: 3 min · ⚙️ Commands: 2 s to start the proxy

The service is private, so you open it through a proxy that signs you in as
you. The proxy keeps running, so it goes in the **app tab** (the second
Cloud Shell tab, from Task 8).

1. In the **app tab**, paste:

   ▶ **Run** (app tab)

   ```bash
   source ~/mirante.env
   gcloud run services proxy mirante --region "$REGION" --port 8080
   ```

2. If it asks to install a component, answer `Y`.
3. Wait for `Proxying to Cloud Run service [mirante]`. The tab then stays
   busy: the proxy is running. Leave it running until Task 19.
4. Click **Web Preview** › **Preview on port 8080**.

**Check:** the dashboard opens with the real numbers from BigQuery, the
header says `data: bigquery`, and there is no **Made-up numbers** strip. The
first page takes a few seconds: Cloud Run starts the instance, then BigQuery
runs the charts. Everything you see now comes from Cloud Run, as the
`mirante-run` service account.

<details>
<summary>⚠️ <b>Only if it said the component manager is disabled</b></summary>

Install the proxy component, then paste the block of step 1 again:

```bash
sudo apt-get install -y google-cloud-cli-cloud-run-proxy
```

</details>

<details>
<summary>⚠️ <b>Only if it said <code>port 8080 already in use</code></b></summary>

The app of Task 8 is still running somewhere: press `Ctrl+C` in its tab. Or
start the proxy with `--port 8081` and open **Web Preview** › **Change port** ›
`8081`.

</details>

🔹 **Optional:** to let a colleague open it with their own proxy, give them
the invoker role:
`gcloud run services add-iam-policy-binding mirante --region "$REGION" --member=user:their-account@example.com --role=roles/run.invoker`.

🔹 **Optional:** to see the logs of the service, in tab 1:
`gcloud run services logs read mirante --region "$REGION" --limit 20`.

**What you just did:** the same app as in Task 8, built into a container by
Cloud Build and running on Cloud Run as a private service, with a service
account that only has the roles it needs, on the real warehouse.

---

## Part 6. Agents

You keep working in the deployed app of Task 16. There is one chat, and
behind it three ADK agents: the `analyst` answers with the official metrics
of the semantic layer, hands exploratory questions to the `explorer` (which
asks the BigQuery data agent), and dashboard requests to the `designer`. Each
answer has a label: **Official** when every number comes from the metrics,
**Exploratory** when part of it comes from SQL the data agent wrote.

### Task 17. Ask the agents

⏱ Task: 20 min · ⚙️ Commands: 15 to 60 s per answer; the exploratory one up to 2 min

**1. Explore with clicks first.** Open the **Categories** page. In *Gross
margin % by category*:

1. Click the **Home** bar. A small menu opens: choose **Month**.
2. One month falls below zero. Click it and choose **Promotion**. Which
   promotion did it?
3. Click **Home** in the path above the chart to go back one step, click the
   same month again and choose the question under **Ask**. While you wait, the
   chat shows each step of the agents and a clock; afterwards, the steps stay
   under the answer, in **How the agents got here**.

> 🔹 **Optional:** click any bar and choose **Ask something else about …**. The
> chat shows what you clicked next to *About*: write your own question, such as
> `Which products sell the most here?`.

**Check:** the month is `2026-08`, the promotion is the *Home Mega Sale 2026*,
and the answer is labelled **Official** and comes with a chart. **SQL** on the
card shows the query that each click compiled: nobody wrote SQL.

**2. Ask what a number means.** Type `What does net revenue mean, and who owns
it?`. The agent reads the answer from Knowledge Catalog. Click **Net revenue**
under the answer: its definition, official formula, owner and column.

**3. Change the meaning, live.** Keep the app open. In tab 1, change the
definition in the catalog:

▶ **Run**

```bash
source ~/mirante.env
gcloud dataplex glossaries terms update net-revenue --quiet \
  --glossary=retail-workshop --location=global \
  --description="What customers really paid, after discounts. Edited live in class."
```

Wait 20 seconds and ask the same question again.

**Check:** the answer uses the new text. You deployed nothing: the catalog is
the source, and the app and the agent read it. If it still shows the old text,
wait a few more seconds and ask again.

Now put the official text back:

▶ **Run**

```bash
source ~/mirante.env
gcloud dataplex glossaries terms update net-revenue --quiet \
  --glossary=retail-workshop --location=global \
  --description="Amount charged to customers after discounts and before returns. The headline sales number. Refunds are not subtracted; for money kept after returns, subtract Refund. Also called: revenue, sales, faturamento, receita, receita líquida."
```

**4. Ask the agents.** First the question of Task 8, now on real data: `What
was the net revenue by channel in 2026?`. Same agent, same metric, different
data.

Then ask each question and compare with the expected answer:

| Question | What you should see |
|---|---|
| Which channel grows the fastest? | App, about +38%, **Official** |
| Did the Home Mega Sale pay off? | No: revenue went up, but the margin turned negative |
| Is Fashion returned more online than in stores? | Yes, about 18% against 6% |
| What is out of stock in Recife? | Electronics, from June 2026 |
| Why did NPS drop in Q3 2026? | Online orders delivered to the South, about Delivery |
| At what time of day do people buy in the physical stores? | Mostly in the afternoon, with a peak around 15h to 16h, labelled **Exploratory**: no metric has the time of sale, so the analyst asked the data agent. This one takes a minute or two. |

Each browser tab is one conversation: the agent remembers what you asked
before. Reload the page to start a fresh one, so an answer is not taken from
memory. Under each answer, **See the SQL** shows exactly what ran and who
wrote it (the semantic layer or the data agent).

If the chat forgets the conversation, Cloud Run started a new instance:
chats live in the instance's memory (Task 15). It happens most in the first
minutes after a deploy, or after about 15 minutes without use. Reload the page
and ask again.

🔹 **Optional:** open **BigQuery** › **Agents** in the console and ask the
data agent the same questions directly: it writes its own SQL, guided by the
glossary and the verified queries. Compare its answers and its SQL with the
app's.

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
> kind, are in `adk/evals/question_bank.yaml`.

### Task 18. Ask the agent for a dashboard

⏱ Task: 8 min · ⚙️ Commands: the designer takes 1 to 3:30 min

Reload the page. The empty chat offers four dashboards to build. Click
**Returns**, which sends this request:

```
Build a dashboard about returns: where, which categories and why.
```

The clock keeps running while it works, and one step can take more than a minute.
When the model does not answer, the app tries again by itself. **Stop** ends the
wait.

**Check:** the chat shows the designer's steps, and when it finishes the
dashboard opens by itself as a new tab marked **Draft**, with its own pages. The
answer keeps a button **Open the draft** to come back to it. The designer chooses the title and the charts, so
they change from run to run.

Review it like a person who signs it:

1. Open each page: every chart must have data and answer its title. A fall in
   returns in November 2026 is not good news: returns come 2 to 22 days after
   the sale, and the data ends on November 30.
2. Click a bar or a row and split it, as in Task 17. The designer chose what
   each chart can be split by, and its ready questions.
3. Click **Publish** (or **Discard**).

🔹 **Optional:** the other three dashboards, one at a time (reload the page to
see the buttons again):

| Button | Who would use it | What to look for |
|---|---|---|
| **Promotion payoff** | marketing | revenue went up and the margin turned negative: would you repeat it? |
| **Stockouts** | operations | Electronics in the Recife stores, since June 2026 |
| **Customer satisfaction** | customer service | NPS fell in Q3 2026, and Delivery is the complaint |

A published dashboard is a YAML file in `dashboards/`, like `sales.yaml`. On
Cloud Run that file lives on the instance's disk: it is gone when Cloud Run
starts a new instance (a new revision, or after about 15 minutes without use).
That is on purpose here: **dashboards are code**. To keep one, you put its
YAML in the repository and deploy a new version, like any other change.

> 🔹 **Optional, try it:** the agents' model is one setting of the service. In
> tab 1, run
> `source ~/mirante.env && gcloud run services update mirante --region "$REGION" --quiet --update-env-vars MIRANTE_AGENT_MODEL=gemini-4-neon`
> (about 20 s), reload the page and ask for the same dashboard. Neon reasons
> more, takes about twice as long and costs about three times as much. Switch
> back with `gemini-4-hydrogen` the same way. Each update starts a new
> instance, so drafts made before it are gone.

**What you just did:** asked three ADK agents on real data, in the deployed
app. Official numbers came from the semantic layer, exploratory ones from the
BigQuery data agent, and a new dashboard came from the designer, as a draft
that you reviewed.

---

## Part 7. Under the hood

### Task 19. Watch the agents think (ADK dev UI)

⏱ Task: 6 min · ⚙️ Commands: 3 s to start; 30 to 60 s per answer

The ADK dev UI is a tool for whoever builds agents: it runs the same agents in
Cloud Shell, as you, and shows every step. It is not for your users, so it is
not deployed.

1. In the **app tab**, press `Ctrl+C` to stop the proxy of Task 16 (the
   Cloud Run service keeps running).
2. In the **app tab**, paste:

   ▶ **Run** (app tab)

   ```bash
   source ~/mirante.env
   cd ~/agentic-bi-workshop
   make adk-web
   ```

3. Click **Web Preview** › **Change port** › `8000` › **Change and Preview**.
4. Pick `mirante_agent` and ask these three questions, one per path through
   the agents. After each answer, open its steps: the model call, the agent or
   tool it chose, the arguments and the rows that came back.

| Question | The path you should see |
|---|---|
| Which channel grows the fastest? | `analyst` only, with the metrics tool |
| At what time of day do people buy in the physical stores? | `analyst`, then `explorer`, which asks the BigQuery data agent |
| Build a dashboard about returns. | `analyst`, then `designer`, which checks each chart and writes a draft |

5. When you are done, press `Ctrl+C` in the **app tab**.

> 🔹 **Optional: grade the agents.** An agent is only as good as its answers,
> so ADK can grade them: `adk eval` asks the six questions of Task 17 and a
> judge model compares each answer with the expected one
> (`adk/evals/retail_stories.evalset.json`). Change a prompt in
> `src/mirante/*.md`, run it again, and see whether the agents got better or
> worse. ⏱ ⚙️ Commands: about 3:30 (the first run also installs the evaluation packages)
>
> ```bash
> source ~/mirante.env
> cd ~/agentic-bi-workshop
> make adk-eval
> ```
>
> **Check:** a table with the six cases, each with a score from 0 to 1 and
> `PASSED` or `FAILED`; most pass.

> 🔹 **Optional: the whole app in Cloud Shell, on BigQuery.** `make run`
> starts the app of Task 16 in the app tab, as you instead of `mirante-run`,
> on port 8080. Useful when you change the code: a dashboard you publish there
> is written to `dashboards/` in your clone, and `scripts/warmup.sh run deploy`
> (about 2:30) ships it to Cloud Run.
>
> `uv run python adk/evals/run_bank.py` asks every question of
> `adk/evals/question_bank.yaml` and writes a report; it takes a while, since
> each question is a full agent answer.

**What you just did:** saw how one question becomes model calls and tool
calls, and how the analyst hands work to the explorer and the designer.

💬 **In production?** Here the screen and the agents share one Cloud Run
service: one deploy, easy to teach. The price is that chats and drafts live in
its memory. With many users, the same ADK agents can run on **Agent Runtime**
(formerly Vertex AI Agent Engine), part of Google's **Gemini Enterprise Agent
Platform** (the new home of Vertex AI), which keeps the sessions for you. The
agents' code stays the same; the deploy, the connection to the screen and the
permissions change.

> 🔹 **Optional: see your agent in Google's agent platform.** This publishes a
> copy of the `analyst` to Agent Runtime. The app does not use it: it is there
> to look at. ⏱ ⚙️ Commands: 4 to 6 min, so start it and go on with something else.
>
> ```bash
> source ~/mirante.env
> cd ~/agentic-bi-workshop
> scripts/agent_runtime.sh deploy
> ```
>
> **Check:** it says `Deployed to Agent Platform` and shows a link. If it says
> `Deploy failed`, paste the block again: it updates the copy instead of making another.
> Open it, ask `What does net revenue mean, and who owns it?` in the playground,
> then look at the trace of the answer: the Gemini calls, the `explain_term`
> tool and, inside it, the read of Knowledge Catalog. A question with numbers
> shows the BigQuery jobs instead. Traces take a minute or two to appear.

---

## Part 8. Clean up

### Task 20. Delete everything the lab created

⏱ Task: 4 min · ⚙️ Commands: 1:40

🔹 **Optional, only if you published the copy to Agent Runtime** (Task 19):
delete it first, while its service account still exists.

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
scripts/agent_runtime.sh delete
```

▶ **Run**

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
gcloud run services delete mirante --region "$REGION" --quiet
gcloud artifacts repositories delete cloud-run-source-deploy --location "$REGION" --quiet
# take the roles away first, so no "deleted:serviceAccount" entries stay in the policy
for ROLE in roles/bigquery.jobUser roles/geminidataanalytics.dataAgentUser \
            roles/cloudaicompanion.user roles/aiplatform.user roles/dataplex.catalogViewer; do
  gcloud projects remove-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$RUN_SA" \
    --role="$ROLE" --condition=None --quiet >/dev/null 2>&1
done
gcloud projects remove-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$BUILD_SA" \
  --role=roles/run.builder --condition=None --quiet >/dev/null 2>&1
gcloud iam service-accounts delete "$RUN_SA" --quiet
gcloud iam service-accounts delete "$BUILD_SA" --quiet
uv run mirante dw clean --yes
rm -rf ~/.mirante-warmup
bq show "$PROJECT_ID:$MIRANTE_DATASET" >/dev/null 2>&1 && echo "dataset still there" || echo "dataset deleted"
```

**Check:** each command says it deleted its item (or that it was not found,
if you skipped a task), `dw clean` lists the data agent, links, terms,
categories, glossary and dataset, and the last line says `dataset deleted`.
Many lines `related ...: not found` are expected: deleting a term already
removes its links to related terms.

`gcloud run deploy --source` also left the uploaded source in Cloud Storage
buckets, a few MB. This deletes them (only the buckets the deploy created,
named after your project):

▶ **Run**

```bash
source ~/mirante.env
for B in "run-sources-$PROJECT_ID-$REGION" "${PROJECT_ID}_cloudbuild"; do
  gcloud storage buckets describe "gs://$B" >/dev/null 2>&1 && gcloud storage rm -r "gs://$B" --quiet
done
gcloud storage buckets list --format='value(name)' | grep -E "^(run-sources-$PROJECT_ID|${PROJECT_ID}_cloudbuild)" || echo "buckets deleted"
```

**Check:** the last line says `buckets deleted`.

🔹 **Optional:** if this project exists only for this lab, you can delete
the whole project too: `gcloud projects delete "$PROJECT_ID"`. To use Cloud
Shell for something else afterwards, also remove your settings:
`rm ~/mirante.env`, then open a new tab.

---

## 🏁 Challenge: move the agents to Agent Runtime

Take-home work, with no step-by-step: here the screen and the agents share one
Cloud Run service, so chats and drafts live in its memory and only one instance
can run. Make the agents a managed service on **Agent Runtime** (Gemini
Enterprise Agent Platform), and the app only the screen.

**Goal:** the app on Cloud Run keeps the dashboards and the chat, but every
question goes to the `analyst` running on Agent Runtime, and a conversation
survives a new Cloud Run instance.

**Warm-up: start with the data agent you already have.** The `explorer` only
wraps the BigQuery data agent from Task 12: no semantic layer, no drafts. As its
own small agent it goes to Agent Runtime as is. For example, in
`challenge/explorer/agent.py` (with an empty `__init__.py` that does
`from . import agent` and a `requirements.txt` with `google-adk`):

```python
import os

import google.auth
from google.adk.agents import LlmAgent
from google.adk.tools.data_agent import DataAgentCredentialsConfig, DataAgentToolset

creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
DATA_AGENT = os.environ["MIRANTE_DATA_AGENT"]  # printed by Task 12

root_agent = LlmAgent(
    name="explorer",
    model="gemini-4-hydrogen",
    instruction=f"Answer questions about the Maré retail data by asking the data agent {DATA_AGENT}. "
    "Say that the numbers are exploratory and show the SQL it ran.",
    tools=[DataAgentToolset(tool_filter=["ask_data_agent"],
                            credentials_config=DataAgentCredentialsConfig(credentials=creds))],
)
```

Put `MIRANTE_DATA_AGENT=...` in a `.env` file in the same folder, and publish
it the way `scripts/agent_runtime.sh` does (`adk deploy agent_engine` with
`--service_account="$RUN_SA"`),
then ask it in the playground: `Which product categories do App customers buy
together most often?`

**Hints for the whole move, in the order you will need them:**

1. Start from the optional step of Task 19: `scripts/agent_runtime.sh deploy`
   already publishes a copy of the `analyst`. Read the script.
2. Sessions: on Agent Runtime the platform keeps them. In ADK that is
   `VertexAiSessionService` instead of `InMemorySessionService`
   (`src/mirante/agent.py`).
3. The screen: `/api/ask/stream` calls `Agents.ask`. Write another class with the
   same `ask`, which sends the question to the deployed agent and turns its events
   into the same live steps.
4. Drafts: the designer saves YAML on the instance's disk. Where should a draft
   live so the screen can show it? (A Cloud Storage bucket is one answer.)
5. Permissions: which service account runs the agent on Agent Runtime, and which
   roles does it need for BigQuery, the data agent and Knowledge Catalog? Give
   it the same ones `mirante-run` has, and no more.
6. Then raise `--max-instances` of the Cloud Run service above 1: nothing should
   break.

**Done when:** you ask a question, deploy a new Cloud Run revision, reload the
page, and the agent still remembers the conversation.

Clean up as in Task 20, plus the Agent Runtime copy.

---

## When something goes wrong

| You see | Do this |
|---|---|
| a warm-up step says `FAILED` | `scripts/warmup.sh log <step>` shows why; `scripts/warmup.sh run <step>` runs it again in front of you; `scripts/warmup.sh start` resumes the rest |
| `command not found: uv` or `mirante` after Cloud Shell restarted | `source ~/mirante.env`, then `cd ~/agentic-bi-workshop` |
| `403` / `Permission denied` / `PERMISSION_DENIED` | Task 4: check the roles of the account in `gcloud auth list` |
| `quota project` or `API not enabled` | Task 3, then Task 5 |
| `default credentials were not found` or `Reauthentication is needed` | Task 5, with the fix at its end |
| errors with an account that is not your workshop account | Task 5 again: ADC belong to whoever signed in last |
| `RequestsDependencyWarning` from `bq` | harmless: ignore it |
| a command runs three times longer than its ⚙️ time with no new output | press `Ctrl+C` and paste the same block again: every block can run twice |
| the next block does nothing, or the prompt `$` is missing | you pasted in the app tab while something runs there: use tab 1, or press `Ctrl+C` in the app tab first |
| `dw status` says `not created yet (Task N)` | do Task N |
| Web Preview opens a blank page or an error | allow third-party cookies for `*.cloudshell.dev` (or try a Chrome window without extensions), then open the preview again |
| `Address already in use` or `port 8080 already in use` | something still runs in the app tab: press `Ctrl+C` there, or `pkill -f mirante` |
| `Forbidden: host not allowed` or `origin not allowed` on port 8000 | start the dev UI with `make adk-web`, not with `adk web` |
| the chat says the data agent is off (Cloud Run) | Task 12, then Task 15 again |
| the deployed app answers `403` in the chat | Task 14: the `mirante-run` roles and the dataset `GRANT` |
| a draft answers `Not found`, or the chat forgot the conversation | Cloud Run started a new instance: reload and ask again (Task 18) |
| the `deploy` step fails with `PERMISSION_DENIED` on the build | `scripts/warmup.sh log accounts` should show `ok  roles/run.builder`; wait a minute, then `scripts/warmup.sh run deploy` |
