"""The catalog as an MCP server, so any MCP client (a desktop assistant, Gemini CLI, an IDE)
can ask for the same numbers the dashboards show."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from .catalog import Catalog, QueryResult
from .semantic import Request


def build_mcp(catalog: Catalog) -> MCPServer:
    server = MCPServer(name="mirante-bi", title="Mirante BI", version="0.1.0")

    @server.tool(description="List the metrics and dimensions you can ask query_metrics for.")
    def list_metrics() -> str:
        return catalog.model.describe()

    @server.tool(
        description="Compute business metrics, optionally grouped and filtered by dimensions. "
        "Call list_metrics first to learn the ids."
    )
    async def query_metrics(
        metrics: list[str],
        dimensions: list[str] | None = None,
        filters: dict[str, list[str]] | None = None,
        order_by: str = "",
        limit: int = 0,
    ) -> QueryResult:
        """metrics: metric ids. dimensions: ids to group by. filters: dimension id -> allowed values.
        order_by: a requested id, prefix - for descending. limit: max rows (default 100)."""
        return await catalog.query(
            Request(
                metrics=metrics,
                dimensions=dimensions or [],
                filters=filters or {},
                order_by=order_by,
                limit=limit,
            )
        )

    return server
