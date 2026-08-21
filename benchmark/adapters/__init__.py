"""Database-specific adapters behind one logical benchmark contract."""

from __future__ import annotations

from benchmark.adapters.base import GraphAdapter
from benchmark.config import BenchmarkConfig, PlatformConfig


def create_adapter(platform: PlatformConfig, benchmark: BenchmarkConfig) -> GraphAdapter:
    """Instantiate an adapter without importing optional drivers until needed."""
    if platform.name == "cognodb":
        from benchmark.adapters.cognodb import CognoDBAdapter

        return CognoDBAdapter(platform, benchmark)
    if platform.name == "neo4j":
        from benchmark.adapters.neo4j import Neo4jAdapter

        return Neo4jAdapter(platform, benchmark)
    if platform.name == "memgraph":
        from benchmark.adapters.memgraph import MemgraphAdapter

        return MemgraphAdapter(platform, benchmark)
    if platform.name == "falkordb":
        from benchmark.adapters.falkordb import FalkorDBAdapter

        return FalkorDBAdapter(platform, benchmark)
    if platform.name == "arangodb":
        from benchmark.adapters.arangodb import ArangoDBAdapter

        return ArangoDBAdapter(platform, benchmark)
    raise ValueError(f"Unsupported platform: {platform.name}")


__all__ = ["GraphAdapter", "create_adapter"]
