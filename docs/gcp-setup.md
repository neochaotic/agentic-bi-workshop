# Google Cloud setup

Copy and paste these commands in Cloud Shell or a terminal with `gcloud`.
There are two ways to run the workshop:

* **Shared project** (recommended for a class): the instructor sets up one
  project and builds the warehouse once; participants only get read and chat
  access.
* **Own project**: each participant does every step in their own project.

## 1. Variables

```bash
export PROJECT_ID=<your-project-id>
export DATASET=workshop_dw
# Who gets access: a single account (user:ana@example.com) or a group
# (group:workshop@example.com). For your own project, use your own account.
export MEMBER=user:<your-email>
gcloud config set project "$PROJECT_ID"
```

## 2. Turn on the APIs (once per project)

```bash
gcloud services enable \
  bigquery.googleapis.com \
  dataplex.googleapis.com \
  geminidataanalytics.googleapis.com \
  cloudaicompanion.googleapis.com \
  aiplatform.googleapis.com \
  cloudresourcemanager.googleapis.com
```

| API | Used for |
|---|---|
| `bigquery` | the warehouse and every query |
| `dataplex` | Knowledge Catalog: the business glossary and its links to columns |
| `geminidataanalytics` | the BigQuery data agent (Conversational Analytics API) |
| `cloudaicompanion` | Gemini for Google Cloud, which the data agent runs on |
| `aiplatform` | Gemini on Vertex AI for the semantic agent (not needed with a Gemini API key) |
| `cloudresourcemanager` | looking up the project number for catalog names |

## 3. Roles

**Instructor, or each participant in their own project** (builds the warehouse,
the glossary and the data agent):

```bash
for ROLE in \
  roles/bigquery.dataEditor \
  roles/bigquery.jobUser \
  roles/dataplex.catalogEditor \
  roles/geminidataanalytics.dataAgentCreator \
  roles/cloudaicompanion.user \
  roles/aiplatform.user
do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="$MEMBER" --role="$ROLE" --condition=None
done
```

A project owner already has all of these.

**Participants in a shared project** (use the app and chat with both agents,
change nothing):

```bash
for ROLE in \
  roles/bigquery.dataViewer \
  roles/bigquery.jobUser \
  roles/dataplex.catalogViewer \
  roles/geminidataanalytics.dataAgentUser \
  roles/cloudaicompanion.user \
  roles/aiplatform.user
do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="$MEMBER" --role="$ROLE" --condition=None
done
```

| Role | Why |
|---|---|
| `bigquery.dataEditor` / `dataViewer` | create / read the warehouse tables |
| `bigquery.jobUser` | run queries (billed to the project) |
| `dataplex.catalogEditor` / `catalogViewer` | create / read glossary terms and their links to columns |
| `geminidataanalytics.dataAgentCreator` | create and update the data agent |
| `geminidataanalytics.dataAgentUser` | chat with the data agent |
| `cloudaicompanion.user` | use Gemini for Google Cloud, which the data agent needs |
| `aiplatform.user` | call Gemini on Vertex AI from the semantic agent |

To give access to one dataset only instead of the whole project, grant
`roles/bigquery.dataViewer` on the dataset in the BigQuery console
(Sharing › Permissions) and keep `bigquery.jobUser` on the project.

## 4. Sign in for the app

The app uses Application Default Credentials. Sign in with the account that has
the roles above:

```bash
gcloud auth application-default login
gcloud auth application-default set-quota-project "$PROJECT_ID"
```

If you also use gcloud for other clients or companies, check which account the
credentials belong to before you run anything:

```bash
gcloud auth application-default print-access-token >/dev/null && gcloud auth list
```

## 5. Build the warehouse (instructor, once)

```bash
export GOOGLE_CLOUD_PROJECT="$PROJECT_ID"
uv run mirante dw all
```

It creates the dataset, the tables, their descriptions, the glossary in
Knowledge Catalog and the data agent, and prints the line to turn the data
agent on in the app (`export MIRANTE_DATA_AGENT=...`). Run it again at any
time: it rebuilds the same data.

## 6. Cost

* The build bills a few GiB of queries and stores a few GiB: cents per month.
* Each dashboard query reads tens of MB; the first TiB of queries each month is free.
* `uv run mirante dw cost` shows what the dataset stores.
* To remove everything: `bq rm -r -f "$PROJECT_ID:$DATASET"`, delete the
  glossary in Knowledge Catalog and the data agent in BigQuery Studio
  (Agents), or delete the project.

Sources: [Create data agents](https://docs.cloud.google.com/bigquery/docs/create-data-agents),
[Manage a business glossary](https://docs.cloud.google.com/knowledge-catalog/docs/manage-glossaries).
