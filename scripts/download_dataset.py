#!/usr/bin/env python3
"""Download SNAP Wiki-Vote and convert it to canonical CSV files."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import logging
import shutil
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA_DIR = ROOT / "data"
SOURCE_URL = "https://snap.stanford.edu/data/wiki-Vote.txt.gz"


def download(url: str, destination: Path) -> None:
    """Download a URL atomically without embedding any credentials."""
    request = urllib.request.Request(url, headers={"User-Agent": "cognodb-benchmark/1.0"})
    temporary_path: Path | None = None
    try:
        # The default is a fixed public URL; --url intentionally supports public mirrors.
        with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
            with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as temporary:
                shutil.copyfileobj(response, temporary)
                temporary_path = Path(temporary.name)
    except Exception:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise
    if temporary_path is None:
        raise RuntimeError("Download completed without creating a temporary file")
    temporary_path.replace(destination)


def convert(source: Path, data_dir: Path) -> tuple[int, int, str]:
    """Parse the SNAP edge list and atomically create nodes.csv and edges.csv."""
    nodes: set[str] = set()
    edges: list[tuple[str, str]] = []
    digest = hashlib.sha256()
    with source.open("rb") as raw:
        while chunk := raw.read(1024 * 1024):
            digest.update(chunk)
    with gzip.open(source, "rt", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            columns = stripped.split()
            if len(columns) != 2:
                raise ValueError(f"Unexpected row at source line {line_number}")
            src, dst = columns
            nodes.update((src, dst))
            edges.append((src, dst))
    if not 100_000 <= len(edges) <= 500_000:
        raise ValueError(f"Expected 100,000-500,000 relationships, found {len(edges)}")

    nodes_tmp = data_dir / "nodes.csv.tmp"
    edges_tmp = data_dir / "edges.csv.tmp"
    with nodes_tmp.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["id"])
        writer.writerows((node,) for node in sorted(nodes, key=int))
    with edges_tmp.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["src", "dst"])
        writer.writerows(edges)
    nodes_tmp.replace(data_dir / "nodes.csv")
    edges_tmp.replace(data_dir / "edges.csv")
    return len(nodes), len(edges), digest.hexdigest()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=SOURCE_URL)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--force", action="store_true", help="Redownload the compressed source")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args.data_dir.mkdir(parents=True, exist_ok=True)
    archive = args.data_dir / "wiki-Vote.txt.gz"
    try:
        if args.force or not archive.exists():
            logging.info("Downloading %s", args.url)
            download(args.url, archive)
        else:
            logging.info("Using cached source archive %s", archive)
        nodes, edges, sha256 = convert(archive, args.data_dir)
    except (OSError, ValueError, RuntimeError) as exc:
        logging.error("Dataset preparation failed (%s): %s", type(exc).__name__, exc)
        return 1
    metadata = {
        "source": args.url,
        "dataset": "SNAP Wiki-Vote",
        "nodes": nodes,
        "relationships": edges,
        "source_sha256": sha256,
        "canonical_schema": {"nodes": ["id"], "edges": ["src", "dst"]},
    }
    metadata_path = args.data_dir / "dataset_metadata.json"
    with metadata_path.open("w", encoding="utf-8") as handle:
        json.dump(metadata, handle, indent=2, sort_keys=True)
        handle.write("\n")
    logging.info("Wrote %d nodes and %d relationships", nodes, edges)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
