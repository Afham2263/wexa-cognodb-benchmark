"""CognoDB Cloud adapter using its Neo4j-compatible Bolt endpoint."""

from __future__ import annotations

from typing import Any

from benchmark.adapters.neo4j import BoltCypherAdapter


class CognoDBAdapter(BoltCypherAdapter):
    """CognoDB Cloud implementation over the official Neo4j driver."""

    def resource_info(self) -> dict[str, Any]:
        info = super().resource_info()
        info["assignment_tier_specification"] = {
            "vcpu": "0.5 burstable vCPU",
            "ram": "256 MB",
            "disk": "1 GB",
            "enforcement_verified_by_harness": False,
        }
        return info
