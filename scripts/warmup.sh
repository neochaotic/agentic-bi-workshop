#!/usr/bin/env bash
# The lab's warm-up: the slow setup that teaches nothing by itself (APIs,
# tools, packages, the web build, service accounts, a first Cloud Run deploy)
# runs in the background while the class listens. The warehouse, the glossary
# and the data agent stay as tasks of their own: they are the content.
#
#   scripts/warmup.sh start     start it in the background (safe to run again:
#                               it skips what is done and retries what failed)
#   scripts/warmup.sh status    what is done, running, waiting or failed
#   scripts/warmup.sh wait STEP block until STEP is done (or failed)
#   scripts/warmup.sh log STEP  the output of one step
#   scripts/warmup.sh run STEP  run one step now, in the foreground (when it
#                               failed in the background, or to see it work)
#
# Steps, and what they wait for:
#   apis        turn on the Google Cloud APIs
#   tools       uv and Node 22 in Cloud Shell
#   deps        Python 3.14 and the packages (uv sync)            after tools
#   web         the web app (make web)                            after deps
#   accounts    the two service accounts of Cloud Run and roles   after apis
#   deploy      the app on Cloud Run, without the data agent yet  after accounts
#               (Task 15 adds it with a quick update, no rebuild)
#
# Settings come from ~/mirante.env (Task 1). State and logs: ~/.mirante-warmup.

set -uo pipefail

REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
STATE=${MIRANTE_WARMUP_DIR:-$HOME/.mirante-warmup}
ENV_FILE=${MIRANTE_ENV_FILE:-$HOME/mirante.env}
STEPS="apis tools deps web accounts deploy"

load_env() {
  # shellcheck disable=SC1090
  [ -f "$ENV_FILE" ] && source "$ENV_FILE"
  export PATH="$HOME/.local/bin:$PATH"
}

clock() { printf '%d:%02d' $(($1 / 60)) $(($1 % 60)); }
now() { date +%s; }

# --- the steps ---------------------------------------------------------------

do_apis() {
  gcloud services enable \
    bigquery.googleapis.com dataplex.googleapis.com geminidataanalytics.googleapis.com \
    cloudaicompanion.googleapis.com aiplatform.googleapis.com cloudresourcemanager.googleapis.com \
    datalineage.googleapis.com run.googleapis.com cloudbuild.googleapis.com \
    artifactregistry.googleapis.com
}

do_tools() {
  command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
  local major
  major=$(node -v 2>/dev/null | sed 's/^v//; s/\..*//')
  if [ "${major:-0}" -lt 22 ]; then
    # Cloud Shell keeps nvm in /usr/local/nvm and does not export NVM_DIR. That
    # folder is lost when Cloud Shell restarts, so ~/mirante.env installs again.
    local nvm_dir
    for nvm_dir in "${NVM_DIR:-}" /usr/local/nvm "$HOME/.nvm"; do
      [ -s "$nvm_dir/nvm.sh" ] && break
    done
    # shellcheck disable=SC1091
    source "$nvm_dir/nvm.sh" && nvm install 22 >/dev/null || return 1
    # shellcheck disable=SC2016 # expands later, when mirante.env is sourced
    grep -q 'nvm use 22' "$ENV_FILE" \
      || echo "source $nvm_dir/nvm.sh && { nvm use 22 || nvm install 22; } >/dev/null" >>"$ENV_FILE"
  fi
  load_env
  uv --version && node --version
}

do_deps() { cd "$REPO" && uv sync; }

do_web() { cd "$REPO" && make web; }

grant_role() { # grant_role <account> <role>, retried while a new account settles

  for _ in 1 2 3 4 5 6; do
    gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$1" --role="$2" \
      --condition=None --quiet >/dev/null && echo "ok  $2" && return 0
    sleep 10
  done
  echo "FAILED  $2"
  return 1
}

do_accounts() {
  gcloud iam service-accounts describe "$BUILD_SA" >/dev/null 2>&1 \
    || gcloud iam service-accounts create mirante-build --display-name="Mirante build" || return 1
  gcloud iam service-accounts describe "$RUN_SA" >/dev/null 2>&1 \
    || gcloud iam service-accounts create mirante-run --display-name="Mirante app" || return 1
  local ok=0 role
  grant_role "$BUILD_SA" roles/run.builder || ok=1
  for role in roles/bigquery.jobUser roles/geminidataanalytics.dataAgentUser \
    roles/cloudaicompanion.user roles/aiplatform.user roles/dataplex.catalogViewer; do
    grant_role "$RUN_SA" "$role" || ok=1
  done
  return $ok
}

do_deploy() {
  load_env
  cd "$REPO" && gcloud run deploy mirante --source . --region "$REGION" --quiet \
    --build-service-account "projects/$PROJECT_ID/serviceAccounts/$BUILD_SA" \
    --service-account "$RUN_SA" \
    --no-allow-unauthenticated \
    --max-instances 1 --memory 1Gi --cpu 1 --timeout 600 \
    --set-env-vars "GOOGLE_CLOUD_PROJECT=$PROJECT_ID,MIRANTE_DATASET=$MIRANTE_DATASET,GOOGLE_GENAI_USE_VERTEXAI=true,GOOGLE_CLOUD_LOCATION=global,MIRANTE_AGENT_MODEL=$MIRANTE_AGENT_MODEL${MIRANTE_DATA_AGENT:+,MIRANTE_DATA_AGENT=$MIRANTE_DATA_AGENT}"
}

# --- running steps -----------------------------------------------------------

# one NAME: run do_NAME now, in the foreground, and record it like step does.
one() {
  local name=$1 t0
  case " $STEPS " in *" $name "*) ;; *) echo "no step $name (steps: $STEPS)"; return 2 ;; esac
  rm -f "$STATE/$name.failed" "$STATE/$name.done" "$STATE/$name.blocked"
  t0=$(now)
  echo "$t0" >"$STATE/$name.running"
  if (load_env && "do_$name") 2>&1 | tee "$STATE/$name.log"; then
    echo $(($(now) - t0)) >"$STATE/$name.done"
    rm -f "$STATE/$name.running"
    echo "$name done ($(clock $(($(now) - t0))))"
  else
    mv "$STATE/$name.running" "$STATE/$name.failed"
    echo "$name FAILED"
    return 1
  fi
}

# step NAME: run do_NAME once. Markers: NAME.running (start time), NAME.done
# (seconds it took), NAME.failed (start time); output in NAME.log.
step() {
  local name=$1 t0
  [ -f "$STATE/$name.done" ] && return 0
  rm -f "$STATE/$name.failed" "$STATE/$name.blocked"
  t0=$(now)
  echo "$t0" >"$STATE/$name.running"
  if (load_env && "do_$name") >"$STATE/$name.log" 2>&1; then
    echo $(($(now) - t0)) >"$STATE/$name.done"
    rm -f "$STATE/$name.running"
  else
    mv "$STATE/$name.running" "$STATE/$name.failed"
    return 1
  fi
}

# block STEP...: mark the steps of a chain that did not run because an earlier
# one failed, so nothing waits for them forever.
block() {
  local s
  for s in "$@"; do
    [ -f "$STATE/$s.done" ] || [ -f "$STATE/$s.failed" ] || touch "$STATE/$s.blocked"
  done
}

# A && B || block C is meant: block skips the steps that already ran.
# shellcheck disable=SC2015
run_all() {
  echo $$ >"$STATE/pid"
  rm -f "$STATE"/*.blocked
  (step apis && step accounts && step deploy || block accounts deploy) &
  (step tools && step deps && step web || block deps web) &
  wait
  rm -f "$STATE/pid"
}

running() { [ -f "$STATE/pid" ] && kill -0 "$(cat "$STATE/pid")" 2>/dev/null; }

status() {
  local s state extra t
  for s in $STEPS; do
    extra=""
    if [ -f "$STATE/$s.done" ]; then
      state="done"
      extra=$(clock "$(cat "$STATE/$s.done")")
    elif [ -f "$STATE/$s.failed" ]; then
      state="FAILED"
      extra="see: scripts/warmup.sh log $s, then: scripts/warmup.sh run $s"
    elif [ -f "$STATE/$s.blocked" ]; then
      state="blocked"
      extra="an earlier step failed"
    elif [ -f "$STATE/$s.running" ]; then
      state="running"
      t=$(($(now) - $(cat "$STATE/$s.running")))
      extra="$(clock "$t") so far"
    else
      state="waiting"
    fi
    printf '  %-10s %-8s %s\n' "$s" "$state" "$extra"
  done
  if running; then
    echo "warm-up running"
  elif ls "$STATE"/*.failed >/dev/null 2>&1; then
    echo "warm-up stopped: a step FAILED. Run it again with: scripts/warmup.sh run <step>, then: scripts/warmup.sh start"
  elif [ -f "$STATE/deploy.done" ]; then
    echo "warm-up done"
  else
    echo "warm-up not running: start it with: scripts/warmup.sh start"
  fi
}

wait_for() {
  local s=$1 shown=""
  case " $STEPS " in *" $s "*) ;; *) echo "no step $s (steps: $STEPS)"; return 2 ;; esac
  until [ -f "$STATE/$s.done" ]; do
    if [ -f "$STATE/$s.failed" ]; then
      echo "$s FAILED. Its last lines:"
      tail -n 15 "$STATE/$s.log"
      echo "Run it again with: scripts/warmup.sh run $s"
      return 1
    fi
    if [ -f "$STATE/$s.blocked" ]; then
      echo "$s did not run: an earlier step failed. See: scripts/warmup.sh status"
      return 1
    fi
    if ! running; then
      echo "the warm-up is not running: start it with: scripts/warmup.sh start"
      return 1
    fi
    [ -z "$shown" ] && echo "waiting for $s..." && shown=1
    sleep 5
  done
  echo "$s done ($(clock "$(cat "$STATE/$s.done")"))"
}

mkdir -p "$STATE"
case "${1:-status}" in
  start)
    if running; then
      echo "the warm-up is already running"
    else
      load_env
      if [ -z "${PROJECT_ID:-}" ]; then
        echo "no PROJECT_ID: run Task 1 first"
        exit 1
      fi
      # the steps that are done belong to one project: a new project starts afresh
      if [ "$(cat "$STATE/project" 2>/dev/null)" != "$PROJECT_ID" ]; then
        rm -f "$STATE"/*.done "$STATE"/*.failed "$STATE"/*.blocked "$STATE"/*.running
        echo "$PROJECT_ID" >"$STATE/project"
      fi
      nohup setsid bash "$0" run >"$STATE/warmup.log" 2>&1 </dev/null &
      sleep 1
      echo "warm-up started in the background"
    fi
    status
    ;;
  run)
    if [ -n "${2:-}" ]; then
      load_env
      one "$2"
    else
      run_all
    fi
    ;;
  status) status ;;
  wait) wait_for "${2:?which step}" ;;
  log) cat "$STATE/${2:?which step}.log" ;;
  *) sed -n '2,12p' "$0"; exit 2 ;;
esac
