"""Memgraph adapter using the Neo4j Bolt driver."""

from __future__ import annotations

from typing import Any

from benchmark.adapters.neo4j import BoltCypherAdapter


class MemgraphAdapter(BoltCypherAdapter):
    """Memgraph implementation with Memgraph-compatible schema syntax."""

    def setup_schema(self) -> None:
        try:
            self._run("CREATE INDEX ON :BenchmarkNode(id)")
        except Exception as exc:
            if "already exists" not in str(exc).lower():
                raise

    def resource_info(self) -> dict[str, Any]:
        info: dict[str, Any] = {"resource_metrics": "Not observable"}
        try:
            rows = self._run("SHOW STORAGE INFO")
            info["storage_info"] = rows or "Not observable"
        except Exception as exc:
            info["storage_info"] = f"Unavailable: {type(exc).__name__}"
        return info
