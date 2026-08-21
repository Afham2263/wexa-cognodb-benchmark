"""Timing and statistical helpers."""

from __future__ import annotations

import math
import statistics
from collections.abc import Callable, Iterable
from time import perf_counter_ns
from typing import Any, TypeVar


T = TypeVar("T")


def percentile(sorted_values: list[float], quantile: float) -> float:
    """Return a linearly interpolated percentile from sorted values."""
    if not sorted_values:
        raise ValueError("percentile requires at least one value")
    position = (len(sorted_values) - 1) * quantile
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return sorted_values[lower]
    weight = position - lower
    return sorted_values[lower] * (1.0 - weight) + sorted_values[upper] * weight


def latency_summary(durations_ns: Iterable[int]) -> dict[str, float | int]:
    """Summarize nanosecond durations as millisecond latency statistics."""
    values = sorted(duration / 1_000_000 for duration in durations_ns)
    if not values:
        raise ValueError("latency_summary requires at least one duration")
    return {
        "unit": "ms",
        "count": len(values),
        "mean": statistics.fmean(values),
        "median": statistics.median(values),
        "p50": percentile(values, 0.50),
        "p95": percentile(values, 0.95),
        "p99": percentile(values, 0.99),
        "min": values[0],
        "max": values[-1],
        "stdev": statistics.stdev(values) if len(values) > 1 else 0.0,
    }


def timed_call(function: Callable[..., T], *args: Any, **kwargs: Any) -> tuple[T, int]:
    """Call a function and return its result plus elapsed nanoseconds."""
    started = perf_counter_ns()
    result = function(*args, **kwargs)
    return result, perf_counter_ns() - started
