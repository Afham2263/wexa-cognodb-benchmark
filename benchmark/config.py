"""Environment-backed configuration for benchmark runs."""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Mapping


ROOT_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT_DIR / "data"
RESULTS_DIR = ROOT_DIR / "results"
PLATFORMS = ("cognodb", "neo4j", "memgraph", "falkordb", "arangodb")


def _env_int(name: str, default: int) -> int:
    value = int(os.getenv(name, str(default)))
    if value < 1:
        raise ValueError(f"{name} must be at least 1")
    return value


def _env_float(name: str, default: float) -> float:
    return float(os.getenv(name, str(default)))


@dataclass(frozen=True)
class BenchmarkConfig:
    """Non-secret settings shared by every platform."""

    warmup_iterations: int = 20
    read_iterations: int = 100
    concurrency: int = 10
    read_ratio: float = 0.8
    mixed_operations: int = 1_000
    batch_size: int = 1_000
    random_seed: int = 2025
    query_timeout_seconds: float = 60.0
    nodes_path: Path = DATA_DIR / "nodes.csv"
    edges_path: Path = DATA_DIR / "edges.csv"
    results_dir: Path = RESULTS_DIR

    @classmethod
    def from_env(cls) -> "BenchmarkConfig":
        """Build settings from environment variables without reading a dotenv file."""
        config = cls(
            warmup_iterations=_env_int("WARMUP_ITERATIONS", 20),
            read_iterations=_env_int("READ_ITERATIONS", 100),
            concurrency=_env_int("CONCURRENCY", 10),
            read_ratio=_env_float("READ_RATIO", 0.8),
            mixed_operations=_env_int("MIXED_OPERATIONS", 1_000),
            batch_size=_env_int("BATCH_SIZE", 1_000),
            random_seed=int(os.getenv("RANDOM_SEED", "2025")),
            query_timeout_seconds=_env_float("QUERY_TIMEOUT_SECONDS", 60.0),
            nodes_path=Path(os.getenv("NODES_CSV", str(DATA_DIR / "nodes.csv"))),
            edges_path=Path(os.getenv("EDGES_CSV", str(DATA_DIR / "edges.csv"))),
            results_dir=Path(os.getenv("RESULTS_DIR", str(RESULTS_DIR))),
        )
        config.validate()
        return config

    def with_overrides(self, **overrides: Any) -> "BenchmarkConfig":
        """Return a validated copy with non-None CLI overrides applied."""
        provided = {key: value for key, value in overrides.items() if value is not None}
        updated = replace(self, **provided)
        updated.validate()
        return updated

    def validate(self) -> None:
        if not math.isfinite(self.read_ratio) or not 0.0 <= self.read_ratio <= 1.0:
            raise ValueError("READ_RATIO must be between 0 and 1")
        positive_integer_fields = (
            "warmup_iterations",
            "read_iterations",
            "concurrency",
            "mixed_operations",
            "batch_size",
        )
        for name in positive_integer_fields:
            if getattr(self, name) < 1:
                raise ValueError(f"{name} must be at least 1")
        if not math.isfinite(self.query_timeout_seconds) or self.query_timeout_seconds <= 0:
            raise ValueError("QUERY_TIMEOUT_SECONDS must be positive")

    def public_dict(self) -> dict[str, Any]:
        """Return settings safe to persist in result files."""
        return {
            "warmup_iterations": self.warmup_iterations,
            "read_iterations": self.read_iterations,
            "concurrency": self.concurrency,
            "read_ratio": self.read_ratio,
            "mixed_operations": self.mixed_operations,
            "batch_size": self.batch_size,
            "random_seed": self.random_seed,
            "query_timeout_seconds": self.query_timeout_seconds,
            "nodes_path": str(self.nodes_path),
            "edges_path": str(self.edges_path),
        }


@dataclass(frozen=True)
class PlatformConfig:
    """A platform's credentials and connection settings, sourced only from env."""

    name: str
    settings: Mapping[str, str]
    required_env: tuple[str, ...]

    @property
    def missing_env(self) -> list[str]:
        return [name for name in self.required_env if not os.getenv(name)]


def platform_config(name: str) -> PlatformConfig:
    """Load one platform configuration directly from the process environment."""
    definitions: dict[str, tuple[tuple[str, ...], dict[str, str]]] = {
        "cognodb": (
            ("COGNODB_URI", "COGNODB_PASSWORD"),
            {
                "uri": os.getenv("COGNODB_URI", ""),
                "user": os.getenv("COGNODB_USER", "cognodb"),
                "password": os.getenv("COGNODB_PASSWORD", ""),
            },
        ),
        "neo4j": (
            ("NEO4J_URI", "NEO4J_USER", "NEO4J_PASSWORD"),
            {
                "uri": os.getenv("NEO4J_URI", ""),
                "user": os.getenv("NEO4J_USER", ""),
                "password": os.getenv("NEO4J_PASSWORD", ""),
            },
        ),
        "memgraph": (
            ("MEMGRAPH_URI",),
            {
                "uri": os.getenv("MEMGRAPH_URI", ""),
                "user": os.getenv("MEMGRAPH_USER", ""),
                "password": os.getenv("MEMGRAPH_PASSWORD", ""),
            },
        ),
        "falkordb": (
            ("FALKORDB_HOST",),
            {
                "host": os.getenv("FALKORDB_HOST", ""),
                "port": os.getenv("FALKORDB_PORT", "6379"),
                "password": os.getenv("FALKORDB_PASSWORD", ""),
                "graph": os.getenv("FALKORDB_GRAPH", "benchmark"),
            },
        ),
        "arangodb": (
            ("ARANGO_URL", "ARANGO_USER", "ARANGO_PASSWORD", "ARANGO_DATABASE"),
            {
                "url": os.getenv("ARANGO_URL", ""),
                "user": os.getenv("ARANGO_USER", ""),
                "password": os.getenv("ARANGO_PASSWORD", ""),
                "database": os.getenv("ARANGO_DATABASE", ""),
            },
        ),
    }
    if name not in definitions:
        raise ValueError(f"Unknown platform {name!r}; choose from {', '.join(PLATFORMS)}")
    required, settings = definitions[name]
    return PlatformConfig(name=name, settings=settings, required_env=required)
