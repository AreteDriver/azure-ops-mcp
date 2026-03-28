"""Shift handoff intelligence — living situation report for seamless transitions.

Pro feature: generates a context-rich handoff document from current operational state,
recent incidents, active alerts, and pending actions. Gets better over time as it
learns what each shift needs to know.
"""

from __future__ import annotations

import json
import time
from typing import Any

from azure_ops_mcp.cost.tracker import CostCategory, CostTracker
from azure_ops_mcp.gates import require_pro_async
from azure_ops_mcp.memory.store import IncidentMemory
from azure_ops_mcp.tools.base import AzureTool, ToolResult


class ShiftHandoff(AzureTool):
    """Generate a shift handoff situation report."""

    name = "shift_handoff"
    description = (
        "Generate a living situation report for shift handoff. Includes: "
        "active/recent incidents, what was tried, what's still being watched, "
        "pending actions for the next shift, and operational context. "
        "Pro feature — builds institutional memory across shifts."
    )
    cost_category = CostCategory.MEMORY_QUERY

    def __init__(
        self,
        cost_tracker: CostTracker,
        incident_memory: IncidentMemory,
        handoff_dir: Any = None,
    ) -> None:
        super().__init__(cost_tracker)
        self._memory = incident_memory
        from pathlib import Path

        self._handoff_dir = handoff_dir or Path.home() / ".azure-ops-mcp" / "handoffs"
        self._handoff_dir.mkdir(parents=True, exist_ok=True)

    @require_pro_async("shift_handoff")
    async def execute(
        self,
        outgoing_notes: str = "",
        watch_items: list[str] | None = None,
        pending_actions: list[str] | None = None,
        **kwargs: Any,
    ) -> ToolResult:
        # Gather recent incidents from memory
        recent_incidents = []
        stats = self._memory.get_stats()

        if self._memory.count() > 0:
            # Get the most recent incidents by querying with a broad term
            matches = self._memory.recall_similar(
                "recent incident alert degradation",
                n_results=10,
                threshold=0.0,  # Get everything
            )
            for record, _score in matches:
                recent_incidents.append(
                    {
                        "incident_id": record.incident_id,
                        "summary": record.summary,
                        "root_cause": record.root_cause,
                        "resolution": record.resolution,
                        "was_noise": record.was_noise,
                        "time_to_resolve": record.time_to_resolve_seconds,
                    }
                )

        # Build the handoff document
        handoff = {
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "outgoing_notes": outgoing_notes,
            "recent_incidents": recent_incidents,
            "watch_items": watch_items or [],
            "pending_actions": pending_actions or [],
            "memory_stats": stats,
            "cost_summary": self._cost_tracker.summary(),
        }

        # Persist the handoff
        filename = f"handoff-{int(time.time())}.json"
        handoff_path = self._handoff_dir / filename
        handoff_path.write_text(json.dumps(handoff, indent=2, default=str))

        return ToolResult(
            success=True,
            data={
                **handoff,
                "saved_to": str(handoff_path),
            },
            cost_usd=0.001,
        )


class GetLastHandoff(AzureTool):
    """Retrieve the most recent shift handoff report."""

    name = "get_last_handoff"
    description = (
        "Retrieve the most recent shift handoff report. "
        "Use at the start of your shift to get context from the previous shift."
    )
    cost_category = CostCategory.MEMORY_QUERY

    def __init__(
        self,
        cost_tracker: CostTracker,
        handoff_dir: Any = None,
    ) -> None:
        super().__init__(cost_tracker)
        from pathlib import Path

        self._handoff_dir = handoff_dir or Path.home() / ".azure-ops-mcp" / "handoffs"

    @require_pro_async("shift_handoff")
    async def execute(self, **kwargs: Any) -> ToolResult:
        if not self._handoff_dir.exists():
            return ToolResult(
                success=True,
                data={"message": "No handoff reports found. This may be the first shift."},
                cost_usd=0.0,
            )

        handoff_files = sorted(self._handoff_dir.glob("handoff-*.json"), reverse=True)
        if not handoff_files:
            return ToolResult(
                success=True,
                data={"message": "No handoff reports found."},
                cost_usd=0.0,
            )

        latest = handoff_files[0]
        data = json.loads(latest.read_text())

        return ToolResult(
            success=True,
            data={
                "handoff": data,
                "file": str(latest),
                "age_seconds": time.time() - latest.stat().st_mtime,
            },
            cost_usd=0.0005,
        )
