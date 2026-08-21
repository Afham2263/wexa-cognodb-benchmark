"""Neo4j Bolt adapter and reusable Bolt/Cypher implementation."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from benchmark.adapters.base import Edge, GraphAdapter, Node


class BoltCypherAdapter(GraphAdapter):
    """Common implementation for Neo4j-protocol databases."""

    database: str | None = None

    def __init__(self, platform: Any, benchmark: Any) -> None:
        super().__init__(platform, benchmark)
        self._driver: Any = None
        self._query_type: Any = None

    def connect(self) -> None:
        try:
            from neo4j import GraphDatabase, Query
        except ImportError as exc:
            raise RuntimeError("neo4j driver is not installed; run 'make install'") from exc
        settings = self.platform.settings
        auth = (settings["user"], settings["password"]) if settings.get("user") else None
        self._driver = GraphDatabase.driver(settings["uri"], auth=auth)
        self._query_type = Query
        self._driver.verify_connectivity()

    def _run(self, query: str, parameters: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
        if self._driver is None:
            raise RuntimeError("adapter is not connected")
        timed_query = self._query_type(query, timeout=self.benchmark.query_timeout_seconds)
        session_kwargs = {"database": self.database} if self.database else {}
        with self._driver.session(**session_kwargs) as session:
            result = session.run(timed_query, parameters or {})
            return [record.data() for record in result]

    @staticmethod
    def _batches(items: Sequence[Any], size: int) -> Sequence[Sequence[Any]]:
        return [items[index : index + size] for index in range(0, len(items), size)]

    def setup_schema(self) -> None:
        self._run(
            "CREATE CONSTRAINT benchmark_node_id IF NOT EXISTS "
            "FOR (n:BenchmarkNode) REQUIRE n.id IS UNIQUE"
        )

    def clear(self) -> None:
        self._run("MATCH (n:BenchmarkNode) DETACH DELETE n")
        self._run("MATCH (m:BenchmarkMutation) DETACH DELETE m")

    def load_nodes(self, nodes: Sequence[Node]) -> None:
        self._remember_nodes(nodes)
        for batch in self._batches(nodes, self.benchmark.batch_size):
            self._run(
                "UNWIND $rows AS row CREATE (:BenchmarkNode {id: row.id})",
                {"rows": list(batch)},
            )

    def load_edges(self, edges: Sequence[Edge]) -> None:
        for batch in self._batches(edges, self.benchmark.batch_size):
            self._run(
                "UNWIND $rows AS row "
                "MATCH (src:BenchmarkNode {id: row.src}) "
                "MATCH (dst:BenchmarkNode {id: row.dst}) "
                "CREATE (src)-[:VOTES_FOR]->(dst)",
                {"rows": list(batch)},
            )

    def warmup(self) -> None:
        self._run("RETURN 1 AS ready")

    def point_lookup(self, node_id: str) -> list[dict[str, Any]]:
        return self._run(
            "MATCH (n:BenchmarkNode {id: $id}) RETURN n.id AS id LIMIT 1",
            {"id": node_id},
        )

    def indexed_lookup(self, node_id: str) -> list[dict[str, Any]]:
        return self._run(
            "MATCH (n:BenchmarkNode) WHERE n.id >= $id "
            "RETURN n.id AS id ORDER BY n.id LIMIT 10",
            {"id": node_id},
        )

    def traversal(self, node_id: str, depth: int) -> list[dict[str, Any]]:
        if depth not in (1, 2, 3):
            raise ValueError("depth must be 1, 2, or 3")
        return self._run(
            f"MATCH (start:BenchmarkNode {{id: $id}})"
            f"-[:VOTES_FOR*{depth}]->(reached:BenchmarkNode) "
            "RETURN count(DISTINCT reached) AS reached",
            {"id": node_id},
        )

    def aggregation(self) -> list[dict[str, Any]]:
        return self._run(
            "MATCH (src:BenchmarkNode)-[:VOTES_FOR]->(:BenchmarkNode) "
            "RETURN src.id AS id, count(*) AS outgoing "
            "ORDER BY outgoing DESC, id ASC LIMIT 10"
        )

    def mixed_read(self) -> list[dict[str, Any]]:
        return self.point_lookup(self._next_mixed_node())

    def mixed_write(self) -> list[dict[str, Any]]:
        mutation_id, sequence = self._next_mutation()
        return self._run(
            "MERGE (m:BenchmarkMutation {id: $id}) SET m.value = $value RETURN m.id AS id",
            {"id": mutation_id, "value": sequence},
        )

    def resource_info(self) -> dict[str, Any]:
        info: dict[str, Any] = {
            "resource_metrics": "Not observable via the configured Bolt account"
        }
        try:
            components = self._run(
                "CALL dbms.components() YIELD name, versions RETURN name, versions"
            )
            if components:
                info["server_components"] = components
        except Exception as exc:
            info["server_components"] = f"Unavailable: {type(exc).__name__}"
        return info

    def close(self) -> None:
        if self._driver is not None:
            self._driver.close()
            self._driver = None


class Neo4jAdapter(BoltCypherAdapter):
    """Neo4j implementation using the official Bolt driver."""
