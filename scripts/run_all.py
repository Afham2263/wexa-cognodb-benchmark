#!/usr/bin/env python3
"""CLI entry point for one or all platform benchmarks."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmark.config import PLATFORMS, BenchmarkConfig, platform_config  # noqa: E402
from benchmark.runner import run_platform  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the graph database benchmark harness")
    parser.add_argument("--platform", choices=(*PLATFORMS, "all"), default="all")
    parser.add_argument("--warmup-iterations", type=int)
    parser.add_argument("--read-iterations", type=int)
    parser.add_argument("--concurrency", type=int)
    parser.add_argument("--read-ratio", type=float)
    parser.add_argument("--mixed-operations", type=int)
    parser.add_argument("--batch-size", type=int)
    parser.add_argument("--random-seed", type=int)
    parser.add_argument("--query-timeout-seconds", type=float)
    parser.add_argument("--nodes-csv", type=Path)
    parser.add_argument("--edges-csv", type=Path)
    parser.add_argument("--results-dir", type=Path)
    parser.add_argument(
        "--log-level",
        choices=("DEBUG", "INFO", "WARNING", "ERROR"),
        default="INFO",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        config = BenchmarkConfig.from_env().with_overrides(
            warmup_iterations=args.warmup_iterations,
            read_iterations=args.read_iterations,
            concurrency=args.concurrency,
            read_ratio=args.read_ratio,
            mixed_operations=args.mixed_operations,
            batch_size=args.batch_size,
            random_seed=args.random_seed,
            query_timeout_seconds=args.query_timeout_seconds,
            nodes_path=args.nodes_csv,
            edges_path=args.edges_csv,
            results_dir=args.results_dir,
        )
    except ValueError as exc:
        logging.error("Invalid configuration: %s", exc)
        return 2

    selected = PLATFORMS if args.platform == "all" else (args.platform,)
    results = [run_platform(platform_config(name), config) for name in selected]
    failed = [result for result in results if result["status"] in {"FAILED", "NOT_RUN"}]
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
