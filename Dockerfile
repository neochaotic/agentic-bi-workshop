# The workshop app as one container: the web app is built with Node, then
# served by the Python app (FastAPI) with the agents. Cloud Run sets PORT.

FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM ghcr.io/astral-sh/uv:python3.14-bookworm-slim
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
# dependencies first, so a code change does not reinstall them
COPY pyproject.toml uv.lock LICENSE ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY models ./models
COPY dashboards ./dashboards
COPY warehouse ./warehouse
RUN uv sync --frozen --no-dev
COPY --from=web /web/dist ./web/dist
# run as a user without root; it may only write dashboards (drafts and publish)
RUN useradd --uid 10001 --create-home mirante && chown -R mirante dashboards
USER mirante
ENV PORT=8080 PATH="/app/.venv/bin:$PATH"
CMD ["mirante", "--host", "0.0.0.0"]
