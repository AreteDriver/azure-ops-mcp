"""Azure Activity Log diff — what changed recently."""

from __future__ import annotations

from typing import Any

from azure_ops_mcp.cost.tracker import CostCategory, CostTracker
from azure_ops_mcp.tools.base import AzureTool, ToolResult


class AzureDiff(AzureTool):
    """Show what changed in the Azure environment recently."""

    name = "azure_diff"
    description = (
        "Show recent changes in the Azure environment via Activity Log. "
        "Answers 'what changed in the last N hours?' — deployments, config changes, "
        "scaling events, permission changes."
    )
    cost_category = CostCategory.AZURE_API

    def __init__(
        self,
        cost_tracker: CostTracker,
        subscription_id: str = "",
    ) -> None:
        super().__init__(cost_tracker)
        self._subscription_id = subscription_id
        self._client = None

    def _get_client(self):
        if self._client is None:
            from azure.identity import DefaultAzureCredential
            from azure.mgmt.monitor import MonitorManagementClient

            credential = DefaultAzureCredential()
            self._client = MonitorManagementClient(credential, self._subscription_id)
        return self._client

    async def execute(
        self,
        hours: int = 6,
        category: str | None = None,
        **kwargs: Any,
    ) -> ToolResult:
        try:
            client = self._get_client()
            from datetime import datetime, timedelta, timezone

            now = datetime.now(tz=timezone.utc)
            start = now - timedelta(hours=hours)
            filter_str = f"eventTimestamp ge '{start.isoformat()}'"

            if category:
                filter_str += f" and categoryValue eq '{category}'"

            activities = list(client.activity_logs.list(filter=filter_str))

            changes = []
            for a in activities[:100]:
                changes.append(
                    {
                        "timestamp": a.event_timestamp.isoformat() if a.event_timestamp else "",
                        "operation": a.operation_name.localized_value if a.operation_name else "",
                        "status": a.status.localized_value if a.status else "",
                        "caller": a.caller or "",
                        "resource_id": a.resource_id or "",
                        "category": a.category.localized_value if a.category else "",
                        "description": a.description or "",
                    }
                )

            # Group by category for summary
            by_category: dict[str, int] = {}
            for c in changes:
                cat = c.get("category", "Unknown")
                by_category[cat] = by_category.get(cat, 0) + 1

            return ToolResult(
                success=True,
                data={
                    "hours": hours,
                    "total_changes": len(changes),
                    "by_category": by_category,
                    "changes": changes,
                },
                cost_usd=0.002,
            )
        except Exception as e:
            return ToolResult(success=False, error=str(e))
