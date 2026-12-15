# 🏁 Challenge: move the agents to Agent Runtime

Take-home work, after the [lab](LAB.md), with hints instead of step by step.

## Before you start

Your lab project must still have:

- [ ] the BigQuery data agent: [Task 12](LAB.md#task-12-create-the-bigquery-data-agent)
  (`uv run mirante dw status` shows `data agent: ...`, not `not created yet`);
- [ ] the service account `mirante-run` and its roles: [Task 14](LAB.md#task-14-the-service-accounts);
- [ ] the app on Cloud Run, working: [Task 16](LAB.md#task-16-open-the-deployed-app);
- [ ] the settings in `~/mirante.env` (`source ~/mirante.env` in every new tab).

Do not run [Task 20](LAB.md#task-20-delete-everything-the-lab-created) (clean up) before you finish here.

## The goal

Here the screen and the agents share one
Cloud Run service, so chats and drafts live in its memory and only one instance
can run. Make the agents a managed service on **Agent Runtime** (Gemini
Enterprise Agent Platform), and the app only the screen.

**Goal:** the app on Cloud Run keeps the dashboards and the chat, but every
question goes to the `analyst` running on Agent Runtime, and a conversation
survives a new Cloud Run instance.

## 1. See your agent on the platform

This publishes a
copy of the `analyst` to Agent Runtime. The app does not use it: it is there
to look at. ⏱ ⚙️ Commands: 4 to 6 min, so start it and go on with something else.

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
scripts/agent_runtime.sh deploy
```

**Check:** it says `Deployed to Agent Platform` and shows a link. If it says
`Deploy failed`, paste the block again: it updates the copy instead of making another.
Open it, ask `What does net revenue mean, and who owns it?` in the playground,
then look at the trace of the answer: the Gemini calls, the `explain_term`
tool and, inside it, the read of Knowledge Catalog. A question with numbers
shows the BigQuery jobs instead. Traces take a minute or two to appear.

## 2. Warm-up: the data agent you already have

The `explorer` only
wraps the BigQuery data agent from [Task 12](LAB.md#task-12-create-the-bigquery-data-agent): no semantic layer, no drafts. As its
own small agent it goes to Agent Runtime as is. The data agent stays where it is.

Create the folder and its small files:

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
mkdir -p challenge/explorer
echo "from . import agent" > challenge/explorer/__init__.py
echo "google-adk" > challenge/explorer/requirements.txt
printf 'GOOGLE_GENAI_USE_VERTEXAI=true\nMIRANTE_DATA_AGENT=%s\n' "$MIRANTE_DATA_AGENT" > challenge/explorer/.env
```

Create the agent:

```bash
cat > ~/agentic-bi-workshop/challenge/explorer/agent.py <<'PY'
import os

import google.auth
from google.adk.agents import LlmAgent
from google.adk.tools.data_agent import DataAgentCredentialsConfig, DataAgentToolset

os.environ["GOOGLE_CLOUD_LOCATION"] = "global"  # where the Gemini model is served
creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
DATA_AGENT = os.environ["MIRANTE_DATA_AGENT"]  # in ~/mirante.env since Task 12

root_agent = LlmAgent(
    name="explorer",
    model="gemini-4-hydrogen",
    instruction=f"Answer questions about the Maré retail data by asking the data agent {DATA_AGENT}. "
    "Say that the numbers are exploratory and show the SQL it ran.",
    tools=[
        DataAgentToolset(
            tool_filter=["ask_data_agent"], credentials_config=DataAgentCredentialsConfig(credentials=creds)
        )
    ],
)
PY
```

Publish it. ⏱ ⚙️ Commands: about 5 min.

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop/challenge
uv run --with "google-cloud-agentplatform>=2.2" adk deploy agent_engine \
  --project="$PROJECT_ID" --region="$REGION" --service_account="$RUN_SA" \
  --display_name="Explorer (data agent)" --update_if_exists explorer
```

**Check:** it says `Deployed to Agent Platform`. Open it and ask in the playground:
`Which product categories do App customers buy together most often?`
The answer can take up to 2 min.

## 3. The whole move

Hints, in the order you will need them:

1. Start from step 1: `scripts/agent_runtime.sh deploy` already publishes a
   copy of the `analyst`. Read the script.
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

## Clean up

Do this **before** [Task 20](LAB.md#task-20-delete-everything-the-lab-created) of the lab, while the service account still exists:

```bash
source ~/mirante.env
cd ~/agentic-bi-workshop
scripts/agent_runtime.sh delete
```

Delete any other agent you published from the
[Agent Runtime page](https://console.cloud.google.com/vertex-ai/agents/agent-engines), then run
Task 20.
