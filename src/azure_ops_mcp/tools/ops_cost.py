"""Agent self-cost reporting tool — the agent shows its own receipts."""

from __future__ import annotations

from typing import Any

from azure_ops_mcp.cost.tracker import CostCategory
from azure_ops_mcp.tools.base import AzureTool, ToolResult


class OpsCostReport(AzureTool):
    """Report the agent's own operational costs."""

    name = "ops_cost_report"
    description = (
        "Report the agent's own operational costs for this session. "
        "Shows token usage, Azure API calls, per-incident breakdown, "
        "and budget remaining. The agent's receipt."
    )
    cost_category = CostCategory.AZURE_API

    async def execute(self, **kwargs: Any) -> ToolResult:
        return ToolResult(
            success=True,
            data=self._cost_tracker.summary(),
            cost_usd=0.0,  # Meta-tool is free
        )
