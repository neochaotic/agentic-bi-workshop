#!/usr/bin/env bash
# Optional: a copy of the analyst on Agent Runtime (formerly Vertex AI Agent
# Engine), to see it in Google's own screens: playground, sessions and traces.
# The app does not use this copy: it keeps its agents on Cloud Run.
#
#   scripts/agent_runtime.sh deploy   publish the copy, or update it (4 to 6 min)
#   scripts/agent_runtime.sh delete   delete it and take its extra roles away
#
# Settings come from ~/mirante.env.

set -euo pipefail

REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
# shellcheck disable=SC1090
source "${MIRANTE_ENV_FILE:-$HOME/mirante.env}"
NAME=${MIRANTE_RUNTIME_NAME:-Mirante analyst}
API="https://$REGION-aiplatform.googleapis.com/v1"
# to write its logs, traces and metrics; the rest it already has (Task 14)
ROLES="roles/logging.logWriter roles/telemetry.writer"

deploy() {
  local agent role
  WORK=$(mktemp -d) # not local: the trap runs after this function
  trap 'rm -rf "$WORK"' EXIT
  agent="$WORK/mirante_agent"
  mkdir -p "$agent/app"
  cp -R "$REPO/src" "$REPO/models" "$REPO/dashboards" "$REPO/warehouse" "$agent/app/"
  rm -rf "$agent/app/dashboards/drafts"
  echo "from . import agent" > "$agent/__init__.py"
  # the same agent as `make adk-web`, after pointing Python at the copied code
  cat > "$agent/agent.py" <<'PY'
import os
import sys
from pathlib import Path

APP = Path(__file__).parent / "app"
sys.path.insert(0, str(APP / "src"))
os.chdir(APP)
os.environ["GOOGLE_CLOUD_LOCATION"] = "global"  # where the Gemini model is served

PY
  cat "$REPO/adk/mirante_agent/agent.py" >> "$agent/agent.py"
  uv run --project "$REPO" python - "$REPO/pyproject.toml" > "$agent/requirements.txt" <<'PY'
import sys
import tomllib

print("\n".join(tomllib.load(open(sys.argv[1], "rb"))["project"]["dependencies"]))
PY
  echo '{"python_version": "3.14"}' > "$agent/.agent_engine_config.json"
  cat > "$agent/.env" <<ENV
GOOGLE_GENAI_USE_VERTEXAI=true
MIRANTE_DATASET=$MIRANTE_DATASET
MIRANTE_AGENT_MODEL=$MIRANTE_AGENT_MODEL
MIRANTE_DATA_AGENT=${MIRANTE_DATA_AGENT:-}
ENV
  for role in $ROLES; do
    gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$RUN_SA" \
      --role="$role" --condition=None --quiet >/dev/null
    echo "ok  $role"
  done
  cd "$REPO"
  uv run --with "google-cloud-agentplatform>=2.2" adk deploy agent_engine \
    --project="$PROJECT_ID" --region="$REGION" --service_account="$RUN_SA" \
    --display_name="$NAME" --otel_to_cloud --update_if_exists "$agent"
}

delete() {
  local token names name role
  token=$(gcloud auth print-access-token)
  names=$(curl -fsS -H "Authorization: Bearer $token" \
    "$API/projects/$PROJECT_ID/locations/$REGION/reasoningEngines?pageSize=100" |
    NAME="$NAME" python3 -c '
import json, os, sys
for e in json.load(sys.stdin).get("reasoningEngines", []):
    if e.get("displayName") == os.environ["NAME"]:
        print(e["name"])')
  [ -n "$names" ] || echo "no agent called $NAME"
  for name in $names; do # force: its sessions go with it
    curl -fsS -X DELETE -H "Authorization: Bearer $token" "$API/$name?force=true" >/dev/null
    echo "deleted $NAME ($name)"
  done
  for role in $ROLES; do
    gcloud projects remove-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$RUN_SA" \
      --role="$role" --condition=None --quiet >/dev/null 2>&1 || true
  done
}

case "${1:-}" in
  deploy) deploy ;;
  delete) delete ;;
  *) sed -n '2,10p' "$0"; exit 1 ;;
esac
