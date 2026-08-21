"""Shared workload definitions and concurrent mixed-workload execution."""

from __future__ import annotations

import random
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from time import perf_counter_ns

from benchmark.adapters.base import GraphAdapter


@dataclass(frozen=True)
class MixedOperation:
    """A deterministic read/write decision prepared before execution."""

    is_read: bool


def run_mixed_workload(
    adapter: GraphAdapter,
    *,
    operations: int,
    concurrency: int,
    read_ratio: float,
    random_seed: int,
) -> dict[str, float | int]:
    """Run the same deterministic operation mix using a fixed-size client pool."""
    rng = random.Random(random_seed)
    plan = [MixedOperation(is_read=rng.random() < read_ratio) for _ in range(operations)]

    def execute(operation: MixedOperation) -> tuple[bool, bool]:
        try:
            if operation.is_read:
                adapter.mixed_read()
            else:
                adapter.mixed_write()
            return operation.is_read, True
        except Exception:  # Each failure is counted; the run continues.
            return operation.is_read, False

    started = perf_counter_ns()
    outcomes: list[tuple[bool, bool]] = []
    with ThreadPoolExecutor(max_workers=concurrency, thread_name_prefix="benchmark") as executor:
        futures = [executor.submit(execute, operation) for operation in plan]
        for future in as_completed(futures):
            outcomes.append(future.result())
    duration_seconds = (perf_counter_ns() - started) / 1_000_000_000
    successful = sum(success for _, success in outcomes)
    reads = sum(is_read for is_read, _ in outcomes)
    return {
        "duration_seconds": duration_seconds,
        "total_operations": len(outcomes),
        "successful_operations": successful,
        "failed_operations": len(outcomes) - successful,
        "read_operations": reads,
        "write_operations": len(outcomes) - reads,
        "qps": successful / duration_seconds if duration_seconds else 0.0,
        "concurrency": concurrency,
        "configured_read_ratio": read_ratio,
    }
