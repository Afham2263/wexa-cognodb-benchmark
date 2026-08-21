#!/usr/bin/env python3
"""Create summary CSV and refresh the generated README results table."""

from __future__ import annotations

import argparse
import csv
import json
import logging
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PLATFORMS = ("cognodb", "neo4j", "memgraph", "falkordb", "arangodb")
TABLE_START = "<!-- RESULTS_TABLE_START -->"
TABLE_END = "<!-- RESULTS_TABLE_END -->"

FIELDNAMES = (
    "platform",
    "status",
    "reason",
    "nodes",
    "relationships",
    "node_ingest_per_second",
    "relationship_ingest_per_second",
    "total_load_seconds",
    "point_lookup_p50_ms",
    "point_lookup_p95_ms",
    "indexed_lookup_p50_ms",
    "indexed_lookup_p95_ms",
    "traversal_1_hop_p50_ms",
    "traversal_1_hop_p95_ms",
    "traversal_2_hop_p50_ms",
    "traversal_2_hop_p95_ms",
    "traversal_3_hop_p50_ms",
    "traversal_3_hop_p95_ms",
    "aggregation_p50_ms",
    "aggregation_p95_ms",
    "mixed_duration_seconds",
    "mixed_total_operations",
    "mixed_qps",
    "mixed_successful_operations",
    "mixed_failed_operations",
    "mixed_read_operations",
    "mixed_write_operations",
    "mixed_concurrency",
    "mixed_configured_read_ratio",
    "resource_information",
)


def _nested(document: dict[str, Any], *path: str) -> Any:
    current: Any = document
    for key in path:
        if not isinstance(current, dict) or key not in current:
            return None
        current = current[key]
    return current


def _not_run(platform: str, reason: str) -> dict[str, Any]:
    return {"platform": platform, "status": "NOT_RUN", "reason": reason}


def _resource_text(value: Any) -> str:
    if isinstance(value, (dict, list)):
        return json.dumps(value, sort_keys=True)
    return str(value)


def load_result(path: Path, platform: str) -> dict[str, Any]:
    if not path.is_file():
        return _not_run(platform, "Result file not found")
    try:
        with path.open("r", encoding="utf-8") as handle:
            result = json.load(handle)
        if not isinstance(result, dict):
            raise ValueError("result root is not an object")
        return result
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return _not_run(platform, f"Unreadable result ({type(exc).__name__})")


def flatten(result: dict[str, Any], platform: str) -> dict[str, Any]:
    """Flatten one raw result while preserving explicit missing values."""
    status = result.get("status", "NOT_RUN")
    row: dict[str, Any] = {field: "" for field in FIELDNAMES}
    row.update(
        platform=platform,
        status=status,
        reason=result.get("reason") or "",
        nodes=_nested(result, "dataset", "nodes"),
        relationships=_nested(result, "dataset", "relationships"),
        node_ingest_per_second=_nested(result, "metrics", "ingest", "nodes_per_second"),
        relationship_ingest_per_second=_nested(
            result, "metrics", "ingest", "relationships_per_second"
        ),
        total_load_seconds=_nested(result, "metrics", "ingest", "total_load_seconds"),
        point_lookup_p50_ms=_nested(result, "metrics", "point_lookup", "p50"),
        point_lookup_p95_ms=_nested(result, "metrics", "point_lookup", "p95"),
        indexed_lookup_p50_ms=_nested(result, "metrics", "indexed_lookup", "p50"),
        indexed_lookup_p95_ms=_nested(result, "metrics", "indexed_lookup", "p95"),
        traversal_1_hop_p50_ms=_nested(result, "metrics", "traversal", "1", "p50"),
        traversal_1_hop_p95_ms=_nested(result, "metrics", "traversal", "1", "p95"),
        traversal_2_hop_p50_ms=_nested(result, "metrics", "traversal", "2", "p50"),
        traversal_2_hop_p95_ms=_nested(result, "metrics", "traversal", "2", "p95"),
        traversal_3_hop_p50_ms=_nested(result, "metrics", "traversal", "3", "p50"),
        traversal_3_hop_p95_ms=_nested(result, "metrics", "traversal", "3", "p95"),
        aggregation_p50_ms=_nested(result, "metrics", "aggregation", "p50"),
        aggregation_p95_ms=_nested(result, "metrics", "aggregation", "p95"),
        mixed_duration_seconds=_nested(result, "metrics", "mixed", "duration_seconds"),
        mixed_total_operations=_nested(result, "metrics", "mixed", "total_operations"),
        mixed_qps=_nested(result, "metrics", "mixed", "qps"),
        mixed_successful_operations=_nested(
            result, "metrics", "mixed", "successful_operations"
        ),
        mixed_failed_operations=_nested(result, "metrics", "mixed", "failed_operations"),
        mixed_read_operations=_nested(result, "metrics", "mixed", "read_operations"),
        mixed_write_operations=_nested(result, "metrics", "mixed", "write_operations"),
        mixed_concurrency=_nested(result, "metrics", "mixed", "concurrency"),
        mixed_configured_read_ratio=_nested(
            result, "metrics", "mixed", "configured_read_ratio"
        ),
        resource_information=_resource_text(
            result.get("resource_info", "Not observable")
        ),
    )
    return {key: "" if value is None else value for key, value in row.items()}


def _display(value: Any, status: str, decimals: int = 2) -> str:
    if status != "COMPLETED":
        return "Not run"
    if value in (None, ""):
        return "Unavailable"
    if isinstance(value, float):
        return f"{value:.{decimals}f}"
    return str(value)


def markdown_table(rows: list[dict[str, Any]]) -> str:
    columns = (
        ("Platform", "platform"),
        ("Status", "status"),
        ("Load (s)", "total_load_seconds"),
        ("Nodes/s", "node_ingest_per_second"),
        ("Rels/s", "relationship_ingest_per_second"),
        ("Point p50/p95 (ms)", ("point_lookup_p50_ms", "point_lookup_p95_ms")),
        ("Indexed p50/p95 (ms)", ("indexed_lookup_p50_ms", "indexed_lookup_p95_ms")),
        ("1-hop p50/p95 (ms)", ("traversal_1_hop_p50_ms", "traversal_1_hop_p95_ms")),
        ("2-hop p50/p95 (ms)", ("traversal_2_hop_p50_ms", "traversal_2_hop_p95_ms")),
        ("3-hop p50/p95 (ms)", ("traversal_3_hop_p50_ms", "traversal_3_hop_p95_ms")),
        ("Aggregation p50/p95 (ms)", ("aggregation_p50_ms", "aggregation_p95_ms")),
        ("Mixed QPS", "mixed_qps"),
    )
    lines = [
        "| " + " | ".join(label for label, _ in columns) + " |",
        "| " + " | ".join("---" for _ in columns) + " |",
    ]
    for row in rows:
        status = str(row["status"])
        cells: list[str] = []
        for _, key in columns:
            if isinstance(key, tuple):
                cells.append(
                    f"{_display(row[key[0]], status)} / {_display(row[key[1]], status)}"
                )
            elif key in {"platform", "status"}:
                cells.append(str(row[key]))
            else:
                cells.append(_display(row[key], status))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def update_readme(readme: Path, table: str) -> None:
    if not readme.is_file():
        logging.warning("README not found; summary.csv was still generated")
        return
    content = readme.read_text(encoding="utf-8")
    if TABLE_START not in content or TABLE_END not in content:
        logging.warning("README result markers not found; table was not refreshed")
        return
    before, remainder = content.split(TABLE_START, 1)
    _, after = remainder.split(TABLE_END, 1)
    updated = f"{before}{TABLE_START}\n{table}\n{TABLE_END}{after}"
    temporary = readme.with_suffix(".md.tmp")
    temporary.write_text(updated, encoding="utf-8")
    temporary.replace(readme)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-dir", type=Path, default=ROOT / "results")
    parser.add_argument("--readme", type=Path, default=ROOT / "README.md")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args.results_dir.mkdir(parents=True, exist_ok=True)
    rows = [
        flatten(load_result(args.results_dir / f"{platform}.json", platform), platform)
        for platform in PLATFORMS
    ]
    summary_path = args.results_dir / "summary.csv"
    with summary_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    update_readme(args.readme, markdown_table(rows))
    logging.info("Wrote %s", summary_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
