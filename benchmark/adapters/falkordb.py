"""FalkorDB adapter using redis-py and Cypher commands."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from benchmark.adapters.base import Edge, GraphAdapter, Node


class FalkorDBAdapter(GraphAdapter):
    """Run Cypher through FalkorDB's GRAPH.QUERY Redis command."""

    def __init__(self, platform: Any, benchmark: Any) -> None:
        super().__init__(platform, benchmark)
        self._client: Any = None
        self._response_error: type[Exception] = Exception
        self._graph = platform.settings.get("graph", "benchmark")

    @staticmethod
    def _quote(value: str) -> str:
        return json.dumps(value, ensure_ascii=True)

    def connect(self) -> None:
        try:
            import redis
        except ImportError as exc:
            raise RuntimeError("redis client is not installed; run 'make install'") from exc
        settings = self.platform.settings
        self._response_error = redis.exceptions.ResponseError
        self._client = redis.Redis(
            host=settings["host"],
            port=int(settings["port"]),
            password=settings.get("password") or None,
            decode_responses=True,
            socket_timeout=self.benchmark.query_timeout_seconds,
            socket_connect_timeout=self.benchmark.query_timeout_seconds,
        )
        self._client.ping()

    def _query(self, query: str) -> Any:
        if self._client is None:
            raise RuntimeError("adapter is not connected")
        return self._client.execute_command("GRAPH.QUERY", self._graph, query, "--compact")

    @staticmethod
    def _batches(items: Sequence[Any], size: int) -> Sequence[Sequence[Any]]:
        return [items[index : index + size] for index in range(0, len(items), size)]

    def setup_schema(self) -> None:
        try:
            self._query("CREATE INDEX FOR (n:BenchmarkNode) ON (n.id)")
        except self._response_error as exc:
            if "already" not in str(exc).lower():
                raise

    def clear(self) -> None:
        if self._client is None:
            raise RuntimeError("adapter is not connected")
        try:
            self._client.execute_command("GRAPH.DELETE", self._graph)
        except self._response_error as exc:
            message = str(exc).lower()
            if "does not exist" not in message and "not found" not in message:
                raise

    def load_nodes(self, nodes: Sequence[Node]) -> None:
        self._remember_nodes(nodes)
        for batch in self._batches(nodes, self.benchmark.batch_size):
            ids = ",".join(self._quote(node["id"]) for node in batch)
            self._query(
                f"UNWIND [{ids}] AS id CREATE (:BenchmarkNode {{id: id}})"
            )

    def load_edges(self, edges: Sequence[Edge]) -> None:
        for batch in self._batches(edges, self.benchmark.batch_size):
            rows = ",".join(
                f"{{src:{self._quote(edge['src'])},"
                f"dst:{self._quote(edge['dst'])}}}"
                for edge in batch
            )
            self._query(
                f"UNWIND [{rows}] AS row "
                "MATCH (src:BenchmarkNode {id: row.src}) "
                "MATCH (dst:BenchmarkNode {id: row.dst}) "
                "CREATE (src)-[:VOTES_FOR]->(dst)"
            )

    def warmup(self) -> None:
        self._query("RETURN 1 AS ready")

    def point_lookup(self, node_id: str) -> Any:
        return self._query(
            f"MATCH (n:BenchmarkNode {{id: {self._quote(node_id)}}}) RETURN n.id AS id LIMIT 1"
        )

    def indexed_lookup(self, node_id: str) -> Any:
        return self._query(
            f"MATCH (n:BenchmarkNode) WHERE n.id >= {self._quote(node_id)} "
            "RETURN n.id AS id ORDER BY n.id LIMIT 10"
        )

    def traversal(self, node_id: str, depth: int) -> Any:
        if depth not in (1, 2, 3):
            raise ValueError("depth must be 1, 2, or 3")
        return self._query(
            f"MATCH (:BenchmarkNode {{id: {self._quote(node_id)}}})"
            f"-[:VOTES_FOR*{depth}]->(reached:BenchmarkNode) "
            "RETURN count(DISTINCT reached) AS reached"
        )

    def aggregation(self) -> Any:
        return self._query(
            "MATCH (src:BenchmarkNode)-[:VOTES_FOR]->(:BenchmarkNode) "
            "RETURN src.id AS id, count(*) AS outgoing "
            "ORDER BY outgoing DESC, id ASC LIMIT 10"
        )

    def mixed_read(self) -> Any:
        return self.point_lookup(self._next_mixed_node())

    def mixed_write(self) -> Any:
        mutation_id, sequence = self._next_mutation()
        return self._query(
            f"MERGE (m:BenchmarkMutation {{id: {self._quote(mutation_id)}}}) "
            f"SET m.value = {sequence} RETURN m.id AS id"
        )

    def resource_info(self) -> dict[str, Any]:
        if self._client is None:
            return {"resource_metrics": "Unavailable: not connected"}
        info: dict[str, Any] = {"resource_metrics": "Not observable"}
        try:
            memory = self._client.info(section="memory")
            info["redis_memory"] = {
                "used_memory_bytes": memory.get("used_memory"),
                "used_memory_peak_bytes": memory.get("used_memory_peak"),
                "maxmemory_bytes": memory.get("maxmemory"),
            }
            info["resource_metrics"] = "Partially observable via Redis INFO"
        except Exception as exc:
            info["redis_memory"] = f"Unavailable: {type(exc).__name__}"
        try:
            info["graph_memory_mb_breakdown"] = self._client.execute_command(
                "GRAPH.MEMORY", "USAGE", self._graph
            )
        except Exception as exc:
            info["graph_memory_mb_breakdown"] = f"Unavailable: {type(exc).__name__}"
        return info

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None
