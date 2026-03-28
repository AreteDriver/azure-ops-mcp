"""Automatic runbook generation from resolved incidents.

Pro feature: after an incident is resolved manually, the agent records the
resolution steps and generates a reusable runbook. Over time, the library of
runbooks grows — turning tribal knowledge into automated playbooks.
"""

from __future__ import annotations

import itertools
import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from azure_ops_mcp.cost.tracker import CostCategory, CostTracker
from azure_ops_mcp.gates import require_pro_async
from azure_ops_mcp.tools.base import AzureTool, ToolResult

_counter = itertools.count()


@dataclass
class Runbook:
    """A reusable runbook generated from incident resolution."""

    runbook_id: str
    title: str
    description: str
    trigger_conditions: list[str] = field(default_factory=list)
    steps: list[str] = field(default_factory=list)
    rollback_steps: list[str] = field(default_factory=list)
    source_incident_id: str = ""
    times_used: int = 0
    last_used: float | None = None
    created_at: float = field(default_factory=time.time)
    tags: list[str] = field(default_factory=list)


class RunbookGenerator(AzureTool):
    """Generate a runbook from a resolved incident."""

    name = "generate_runbook"
    description = (
        "Generate a reusable runbook from a resolved incident. Captures the "
        "symptoms, diagnosis steps, resolution actions, and rollback plan. "
        "Pro feature — builds a library of automated playbooks over time."
    )
    cost_category = CostCategory.MEMORY_QUERY

    def __init__(
        self,
        cost_tracker: CostTracker,
        runbook_dir: Path | None = None,
    ) -> None:
        super().__init__(cost_tracker)
        self._runbook_dir = runbook_dir or Path.home() / ".azure-ops-mcp" / "runbooks"
        self._runbook_dir.mkdir(parents=True, exist_ok=True)

    def _load_index(self) -> dict[str, dict]:
        index_file = self._runbook_dir / "index.json"
        if index_file.exists():
            return json.loads(index_file.read_text())
        return {}

    def _save_index(self, index: dict[str, dict]) -> None:
        index_file = self._runbook_dir / "index.json"
        index_file.write_text(json.dumps(index, indent=2, default=str))

    @require_pro_async("runbook_generation")
    async def execute(
        self,
        title: str = "",
        description: str = "",
        trigger_conditions: list[str] | None = None,
        steps: list[str] | None = None,
        rollback_steps: list[str] | None = None,
        source_incident_id: str = "",
        tags: list[str] | None = None,
        **kwargs: Any,
    ) -> ToolResult:
        if not title or not steps:
            return ToolResult(
                success=False,
                error="title and steps are required to generate a runbook.",
            )

        runbook_id = f"rb-{int(time.time())}-{next(_counter)}"
        runbook = Runbook(
            runbook_id=runbook_id,
            title=title,
            description=description,
            trigger_conditions=trigger_conditions or [],
            steps=steps,
            rollback_steps=rollback_steps or [],
            source_incident_id=source_incident_id,
            tags=tags or [],
        )

        # Save individual runbook file
        rb_file = self._runbook_dir / f"{runbook_id}.json"
        rb_file.write_text(json.dumps(asdict(runbook), indent=2, default=str))

        # Update index
        index = self._load_index()
        index[runbook_id] = {
            "title": title,
            "tags": tags or [],
            "source_incident_id": source_incident_id,
            "created_at": runbook.created_at,
        }
        self._save_index(index)

        return ToolResult(
            success=True,
            data={
                "runbook_id": runbook_id,
                "title": title,
                "steps_count": len(steps),
                "saved_to": str(rb_file),
                "total_runbooks": len(index),
            },
            cost_usd=0.001,
        )


class RunbookLibrary(AzureTool):
    """Search and retrieve runbooks from the library."""

    name = "search_runbooks"
    description = (
        "Search the runbook library by keyword or tag. Returns matching runbooks "
        "with their resolution steps. Use when investigating an incident to find "
        "if a playbook already exists."
    )
    cost_category = CostCategory.MEMORY_QUERY

    def __init__(
        self,
        cost_tracker: CostTracker,
        runbook_dir: Path | None = None,
    ) -> None:
        super().__init__(cost_tracker)
        self._runbook_dir = runbook_dir or Path.home() / ".azure-ops-mcp" / "runbooks"

    @require_pro_async("runbook_generation")
    async def execute(
        self,
        query: str = "",
        tag: str = "",
        **kwargs: Any,
    ) -> ToolResult:
        if not self._runbook_dir.exists():
            return ToolResult(
                success=True,
                data={
                    "runbooks": [],
                    "message": "No runbooks yet. Resolve incidents to build your library.",
                },
                cost_usd=0.0,
            )

        index_file = self._runbook_dir / "index.json"
        if not index_file.exists():
            return ToolResult(
                success=True,
                data={"runbooks": [], "total": 0},
                cost_usd=0.0,
            )

        index = json.loads(index_file.read_text())
        results = []

        for rb_id, meta in index.items():
            # Filter by tag
            if tag and tag.lower() not in [t.lower() for t in meta.get("tags", [])]:
                continue

            # Filter by keyword in title
            if query and query.lower() not in meta.get("title", "").lower():
                continue

            # Load full runbook
            rb_file = self._runbook_dir / f"{rb_id}.json"
            if rb_file.exists():
                rb_data = json.loads(rb_file.read_text())
                results.append(rb_data)

        return ToolResult(
            success=True,
            data={
                "runbooks": results,
                "total": len(results),
                "query": query,
                "tag": tag,
            },
            cost_usd=0.0005,
        )
