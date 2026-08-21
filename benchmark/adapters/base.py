"""Adapter interface shared by all databases."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from itertools import cycle
from threading import Lock
from typing import Any

from benchmark.config import BenchmarkConfig, PlatformConfig

Node = dict[str, str]
Edge = dict[str, str]


class GraphAdapter(ABC):
    """Translate canonical graph operations to a database's native API."""

    def __init__(self, platform: PlatformConfig, benchmark: BenchmarkConfig) -> None:
        self.platform = platform
        self.benchmark = benchmark
        self._node_ids: list[str] = []
        self._mixed_ids = cycle(["0"])
        self._mixed_sequence = 0
        self._mixed_lock = Lock()

    def _remember_nodes(self, nodes: Sequence[Node]) -> None:
        self._node_ids = [node["id"] for node in nodes]
        self._mixed_ids = cycle(self._node_ids or ["0"])

    def _next_mixed_node(self) -> str:
        with self._mixed_lock:
            return next(self._mixed_ids)

    def _next_mutation(self) -> tuple[str, int]:
        with self._mixed_lock:
            sequence = self._mixed_sequence
            self._mixed_sequence += 1
        return f"mutation-{sequence % 1000}", sequence

    @abstractmethod
    def connect(self) -> None: ...

    @abstractmethod
    def setup_schema(self) -> None: ...

    @abstractmethod
    def clear(self) -> None: ...

    @abstractmethod
    def load_nodes(self, nodes: Sequence[Node]) -> None: ...

    @abstractmethod
    def load_edges(self, edges: Sequence[Edge]) -> None: ...

    @abstractmethod
    def warmup(self) -> None: ...

    @abstractmethod
    def point_lookup(self, node_id: str) -> Any: ...

    @abstractmethod
    def indexed_lookup(self, node_id: str) -> Any: ...

    @abstractmethod
    def traversal(self, node_id: str, depth: int) -> Any: ...

    @abstractmethod
    def aggregation(self) -> Any: ...

    @abstractmethod
    def mixed_read(self) -> Any: ...

    @abstractmethod
    def mixed_write(self) -> Any: ...

    @abstractmethod
    def resource_info(self) -> dict[str, Any]: ...

    @abstractmethod
    def close(self) -> None: ...
