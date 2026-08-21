"""ArangoDB adapter using python-arango and AQL."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from benchmark.adapters.base import Edge, GraphAdapter, Node


class ArangoDBAdapter(GraphAdapter):
    """Represent the canonical graph with document and edge collections."""

    node_collection = "benchmark_nodes"
    edge_collection = "benchmark_edges"
    mutation_collection = "benchmark_mutations"

    def __init__(self, platform: Any, benchmark: Any) -> None:
        super().__init__(platform, benchmark)
        self._client: Any = None
        self._db: Any = None

    def connect(self) -> None:
        try:
            from arango import ArangoClient
        except ImportError as exc:
            raise RuntimeError("python-arango is not installed; run 'make install'") from exc
        settings = self.platform.settings
        self._client = ArangoClient(hosts=settings["url"])
        self._db = self._client.db(
            settings["database"],
            username=settings["user"],
            password=settings["password"],
        )
        self._db.version()

    def _aql(self, query: str, bind_vars: Mapping[str, Any] | None = None) -> list[Any]:
        if self._db is None:
            raise RuntimeError("adapter is not connected")
        cursor = self._db.aql.execute(
            query,
            bind_vars=dict(bind_vars or {}),
            max_runtime=self.benchmark.query_timeout_seconds,
        )
        return list(cursor)

    @staticmethod
    def _batches(items: Sequence[Any], size: int) -> Sequence[Sequence[Any]]:
        return [items[index : index + size] for index in range(0, len(items), size)]

    def setup_schema(self) -> None:
        if self._db is None:
            raise RuntimeError("adapter is not connected")
        if not self._db.has_collection(self.node_collection):
            self._db.create_collection(self.node_collection)
        if not self._db.has_collection(self.edge_collection):
            self._db.create_collection(self.edge_collection, edge=True)
        if not self._db.has_collection(self.mutation_collection):
            self._db.create_collection(self.mutation_collection)
        self._db.collection(self.node_collection).add_persistent_index(fields=["id"], unique=True)

    def clear(self) -> None:
        if self._db is None:
            raise RuntimeError("adapter is not connected")
        for name in (self.edge_collection, self.node_collection, self.mutation_collection):
            if self._db.has_collection(name):
                self._db.collection(name).truncate()

    def load_nodes(self, nodes: Sequence[Node]) -> None:
        if self._db is None:
            raise RuntimeError("adapter is not connected")
        self._remember_nodes(nodes)
        collection = self._db.collection(self.node_collection)
        for batch in self._batches(nodes, self.benchmark.batch_size):
            documents = [{"_key": node["id"], "id": node["id"]} for node in batch]
            collection.insert_many(documents, silent=True)

    def load_edges(self, edges: Sequence[Edge]) -> None:
        if self._db is None:
            raise RuntimeError("adapter is not connected")
        collection = self._db.collection(self.edge_collection)
        for batch in self._batches(edges, self.benchmark.batch_size):
            documents = [
                {
                    "_from": f"{self.node_collection}/{edge['src']}",
                    "_to": f"{self.node_collection}/{edge['dst']}",
                    "src": edge["src"],
                    "dst": edge["dst"],
                }
                for edge in batch
            ]
            collection.insert_many(documents, silent=True)

    def warmup(self) -> None:
        self._aql("RETURN 1")

    def point_lookup(self, node_id: str) -> Any:
        if self._db is None:
            raise RuntimeError("adapter is not connected")
        document = self._db.collection(self.node_collection).get(node_id)
        return document.get("id") if document else None

    def indexed_lookup(self, node_id: str) -> list[Any]:
        return self._aql(
            "FOR n IN benchmark_nodes FILTER n.id >= @id "
            "SORT n.id ASC LIMIT 10 RETURN n.id",
            {"id": node_id},
        )

    def traversal(self, node_id: str, depth: int) -> list[Any]:
        if depth not in (1, 2, 3):
            raise ValueError("depth must be 1, 2, or 3")
        return self._aql(
            f"LET reached = UNIQUE(FOR v IN {depth}..{depth} OUTBOUND @start benchmark_edges "
            "RETURN v._key) RETURN LENGTH(reached)",
            {"start": f"{self.node_collection}/{node_id}"},
        )

    def aggregation(self) -> list[Any]:
        return self._aql(
            "FOR edge IN benchmark_edges "
            "COLLECT src = edge.src WITH COUNT INTO outgoing "
            "SORT outgoing DESC, src ASC LIMIT 10 RETURN {id: src, outgoing: outgoing}"
        )

    def mixed_read(self) -> Any:
        return self.point_lookup(self._next_mixed_node())

    def mixed_write(self) -> list[Any]:
        mutation_id, sequence = self._next_mutation()
        return self._aql(
            "UPSERT {_key: @key} INSERT {_key: @key, value: @value} "
            "UPDATE {value: @value} IN benchmark_mutations RETURN NEW._key",
            {"key": mutation_id, "value": sequence},
        )

    def resource_info(self) -> dict[str, Any]:
        if self._db is None:
            return {"resource_metrics": "Unavailable: not connected"}
        info: dict[str, Any] = {"resource_metrics": "Partially observable via database API"}
        try:
            info["server_version"] = self._db.version()
            info["collection_counts"] = {
                name: self._db.collection(name).count()
                for name in (self.node_collection, self.edge_collection, self.mutation_collection)
                if self._db.has_collection(name)
            }
        except Exception as exc:
            info["resource_metrics"] = f"Unavailable: {type(exc).__name__}"
        info["memory_and_cpu"] = "Not observable via python-arango database credentials"
        return info

    def close(self) -> None:
        self._db = None
        self._client = None
