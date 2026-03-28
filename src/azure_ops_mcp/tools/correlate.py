"""Incident correlation tool — matches current symptoms against memory."""

from __future__ import annotations

from typing import Any

from azure_ops_mcp.cost.tracker import CostCategory, CostTracker
from azure_ops_mcp.memory.store import IncidentMemory
from azure_ops_mcp.tools.base import AzureTool, ToolResult


class AzureCorrelate(AzureTool):
    """Correlate current symptoms with past incidents."""

    name = "azure_correlate"
    description = (
        "Search incident memory for past incidents similar to current symptoms. "
        "Returns matching incidents with resolution steps and confidence scores. "
        "The agent's institutional memory — gets smarter with every incident."
    )
    cost_category = CostCategory.MEMORY_QUERY

    def __init__(
        self,
        cost_tracker: CostTracker,
        incident_memory: IncidentMemory,
    ) -> None:
        super().__init__(cost_tracker)
        self._memory = incident_memory

    async def execute(
        self,
        symptoms: str = "",
        affected_resources: list[str] | None = None,
        n_results: int = 5,
        threshold: float = 0.7,
        **kwargs: Any,
    ) -> ToolResult:
        if not symptoms:
            return ToolResult(success=False, error="symptoms description is required")

        # Build query from symptoms and affected resources
        query_parts = [symptoms]
        if affected_resources:
            query_parts.append(f"Resources: {', '.join(affected_resources)}")
        query = "\n".join(query_parts)

        matches = self._memory.recall_similar(
            query=query,
            n_results=n_results,
            threshold=threshold,
        )

        if not matches:
            return ToolResult(
                success=True,
                data={
                    "matches": [],
                    "message": "No similar past incidents found. This may be a new issue type.",
                    "memory_size": self._memory.count(),
                },
                cost_usd=0.0005,
            )

        results = []
        for record, similarity in matches:
            results.append(
                {
                    "incident_id": record.incident_id,
                    "summary": record.summary,
                    "root_cause": record.root_cause,
                    "resolution": record.resolution,
                    "resolution_steps": record.resolution_steps,
                    "affected_resources": record.affected_resources,
                    "was_noise": record.was_noise,
                    "similarity": round(similarity, 3),
                    "time_to_resolve_seconds": record.time_to_resolve_seconds,
                    "cost_usd": record.cost_usd,
                }
            )

        return ToolResult(
            success=True,
            data={
                "matches": results,
                "best_match_similarity": results[0]["similarity"],
                "memory_size": self._memory.count(),
            },
            cost_usd=0.001,
        )
