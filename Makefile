.PHONY: web sample run dev sql mcp adk-web adk-eval test

# the web app is rebuilt only when its sources change
WEB_SRC := $(shell find web/src -type f) web/index.html web/package.json web/package-lock.json web/vite.config.ts web/tsconfig.json

web: web/dist/index.html  ## build the web app into web/dist

web/dist/index.html: $(WEB_SRC)
	cd web && npm ci && npm run build

sample: web     ## run with made-up numbers: no cloud account needed
	MIRANTE_SOURCE=sample uv run mirante

run: web        ## run against BigQuery (needs GOOGLE_CLOUD_PROJECT and gcloud auth)
	uv run mirante

dev:            ## API on :8080 + Vite on :5173 with hot reload (sample data)
	MIRANTE_SOURCE=sample uv run mirante --web "" & cd web && npm run dev

sql:            ## print the SQL of every chart without running it
	uv run mirante sql

mcp:            ## serve the MCP tools over stdio
	uv run mirante mcp

# WEB_HOST is set by Cloud Shell. ADK refuses hosts it does not know, so allow
# the Web Preview address, and only that one.
adk-web:        ## ADK dev UI on :8000 with the trace of each agent step
	uv run adk web adk $(if $(WEB_HOST),--allow_origins https://8000-$(WEB_HOST))

adk-eval:       ## grade the agents on the warehouse's stories (real Gemini and BigQuery)
	uv run --extra eval adk eval adk/mirante_agent adk/evals/retail_stories.evalset.json \
	  --config_file_path adk/evals/test_config.json --parallelism 2 --print_detailed_results

test:
	uv run ruff check . && uv run pytest -q
	cd web && npx tsc --noEmit -p . && npm test
