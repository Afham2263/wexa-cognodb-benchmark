"""Orchestrate loading and measuring one database platform."""

from __future__ import annotations

import csv
import json
import logging
import platform as system_platform
import random
import sys
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter_ns
from typing import Any, Callable

from benchmark.adapters import create_adapter
from benchmark.adapters.base import Edge, GraphAdapter, Node
from benchmark.config import BenchmarkConfig, PlatformConfig
from benchmark.metrics import latency_summary
from benchmark.workloads import run_mixed_workload

LOGGER = logging.getLogger(__name__)


def _read_csv(path: Path, fields: tuple[str, ...]) -> list[dict[str, str]]:
    if not path.is_file():
        raise FileNotFoundError(f"Canonical dataset file is missing: {path}")
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != fields:
            raise ValueError(f"{path} must have header {','.join(fields)}")
        rows = [{field: row[field] for field in fields} for row in reader]
    if not rows:
        raise ValueError(f"Canonical dataset file is empty: {path}")
    return rows


def load_canonical_dataset(config: BenchmarkConfig) -> tuple[list[Node], list[Edge]]:
    """Read and validate the canonical CSV graph."""
    nodes = _read_csv(config.nodes_path, ("id",))
    edges = _read_csv(config.edges_path, ("src", "dst"))
    if not 100_000 <= len(edges) <= 500_000:
        raise ValueError(
            f"Dataset has {len(edges)} relationships; benchmark scope requires 100,000 to 500,000"
        )
    node_ids = {node["id"] for node in nodes}
    dangling = next(
        (edge for edge in edges if edge["src"] not in node_ids or edge["dst"] not in node_ids),
        None,
    )
    if dangling:
        raise ValueError(f"Edge references a missing node: {dangling}")
    return nodes, edges


def _measure_many(call: Callable[[str], Any], node_ids: list[str]) -> dict[str, float | int]:
    durations: list[int] = []
    for node_id in node_ids:
        started = perf_counter_ns()
        call(node_id)
        durations.append(perf_counter_ns() - started)
    return latency_summary(durations)


def _measure_no_args(call: Callable[[], Any], iterations: int) -> dict[str, float | int]:
    durations: list[int] = []
    for _ in range(iterations):
        started = perf_counter_ns()
        call()
        durations.append(perf_counter_ns() - started)
    return latency_summary(durations)


def _warm_up(adapter: GraphAdapter, node_ids: list[str], iterations: int) -> None:
    """Exercise every read query shape before collecting measurements."""
    adapter.warmup()
    for index in range(iterations):
        node_id = node_ids[index % len(node_ids)]
        adapter.point_lookup(node_id)
        adapter.indexed_lookup(node_id)
        for depth in (1, 2, 3):
            adapter.traversal(node_id, depth)
        adapter.aggregation()


def _safe_exception_reason(stage: str, exc: Exception) -> str:
    """Describe failure without persisting exception text that may contain a URI."""
    return f"{stage} failed ({type(exc).__name__}); connection details were intentionally omitted"


def _base_result(platform: PlatformConfig, config: BenchmarkConfig) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "platform": platform.name,
        "status": "NOT_RUN",
        "reason": "Run has not started",
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "completed_at_utc": None,
        "benchmark_config": config.public_dict(),
        "client": {
            "python": sys.version.split()[0],
            "implementation": system_platform.python_implementation(),
            "operating_system": system_platform.platform(),
            "machine": system_platform.machine() or "Not observable",
            "processor": system_platform.processor() or "Not observable",
        },
        "dataset": {},
        "metrics": {},
        "resource_info": "Not observable",
    }


def _write_result(result: dict[str, Any], destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".json.tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, sort_keys=True)
        handle.write("\n")
    temporary.replace(destination)


def run_platform(platform: PlatformConfig, config: BenchmarkConfig) -> dict[str, Any]:
    """Run one complete platform benchmark and always emit a JSON status file."""
    destination = config.results_dir / f"{platform.name}.json"
    result = _base_result(platform, config)
    if platform.missing_env:
        result.update(
            status="SKIPPED",
            reason="Missing required environment variables: " + ", ".join(platform.missing_env),
            completed_at_utc=datetime.now(timezone.utc).isoformat(),
        )
        _write_result(result, destination)
        LOGGER.warning("%s: SKIPPED (%s)", platform.name, result["reason"])
        return result

    try:
        nodes, edges = load_canonical_dataset(config)
    except Exception as exc:
        result.update(
            status="NOT_RUN",
            reason=_safe_exception_reason("Dataset validation", exc),
            completed_at_utc=datetime.now(timezone.utc).isoformat(),
        )
        _write_result(result, destination)
        LOGGER.error("%s: dataset validation failed: %s", platform.name, exc)
        return result

    result["dataset"] = {
        "nodes": len(nodes),
        "relationships": len(edges),
        "node_schema": ["id"],
        "edge_schema": ["src", "dst"],
    }
    adapter = create_adapter(platform, config)
    stage = "Connection"
    try:
        LOGGER.info("%s: connecting", platform.name)
        adapter.connect()
        stage = "Clear"
        LOGGER.info("%s: clearing benchmark-owned data", platform.name)
        adapter.clear()
        stage = "Schema setup"
        adapter.setup_schema()

        stage = "Node load"
        total_started = perf_counter_ns()
        node_started = perf_counter_ns()
        adapter.load_nodes(nodes)
        node_seconds = (perf_counter_ns() - node_started) / 1_000_000_000

        stage = "Relationship load"
        edge_started = perf_counter_ns()
        adapter.load_edges(edges)
        edge_seconds = (perf_counter_ns() - edge_started) / 1_000_000_000
        total_seconds = (perf_counter_ns() - total_started) / 1_000_000_000
        result["metrics"]["ingest"] = {
            "nodes": len(nodes),
            "relationships": len(edges),
            "node_load_seconds": node_seconds,
            "relationship_load_seconds": edge_seconds,
            "total_load_seconds": total_seconds,
            "nodes_per_second": len(nodes) / node_seconds if node_seconds else 0.0,
            "relationships_per_second": len(edges) / edge_seconds if edge_seconds else 0.0,
            "method": "client driver batching",
        }

        rng = random.Random(config.random_seed)
        measured_ids = [rng.choice(adapter._node_ids) for _ in range(config.read_iterations)]
        warmup_ids = [rng.choice(adapter._node_ids) for _ in range(config.warmup_iterations)]

        stage = "Warm-up"
        LOGGER.info("%s: warming all query shapes", platform.name)
        _warm_up(adapter, warmup_ids, config.warmup_iterations)

        stage = "Read latency measurements"
        LOGGER.info("%s: measuring read workloads", platform.name)
        result["metrics"]["point_lookup"] = _measure_many(adapter.point_lookup, measured_ids)
        result["metrics"]["indexed_lookup"] = _measure_many(adapter.indexed_lookup, measured_ids)
        result["metrics"]["traversal"] = {
            str(depth): _measure_many(
                lambda node_id, exact_depth=depth: adapter.traversal(node_id, exact_depth),
                measured_ids,
            )
            for depth in (1, 2, 3)
        }
        result["metrics"]["aggregation"] = _measure_no_args(
            adapter.aggregation, config.read_iterations
        )

        stage = "Mixed workload"
        LOGGER.info("%s: running concurrent mixed workload", platform.name)
        result["metrics"]["mixed"] = run_mixed_workload(
            adapter,
            operations=config.mixed_operations,
            concurrency=config.concurrency,
            read_ratio=config.read_ratio,
            random_seed=config.random_seed,
        )

        stage = "Resource information"
        result["resource_info"] = adapter.resource_info()
        result.update(
            status="COMPLETED",
            reason=None,
            completed_at_utc=datetime.now(timezone.utc).isoformat(),
        )
        LOGGER.info("%s: completed", platform.name)
    except Exception as exc:
        status = "SKIPPED" if stage == "Connection" else "FAILED"
        safe_reason = _safe_exception_reason(stage, exc)
        result.update(
            status=status,
            reason=safe_reason,
            completed_at_utc=datetime.now(timezone.utc).isoformat(),
        )
        LOGGER.error("%s: %s", platform.name, safe_reason)
    finally:
        try:
            adapter.close()
        except Exception as exc:
            LOGGER.error("%s: adapter close failed (%s)", platform.name, type(exc).__name__)
        _write_result(result, destination)
    return result
