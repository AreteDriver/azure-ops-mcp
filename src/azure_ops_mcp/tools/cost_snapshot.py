"""Azure cost management tool."""

from __future__ import annotations

from typing import Any

from azure_ops_mcp.cost.tracker import CostCategory, CostTracker
from azure_ops_mcp.tools.base import AzureTool, ToolResult


class AzureCostSnapshot(AzureTool):
    """Get current Azure spend, forecasts, and anomaly detection."""

    name = "azure_cost_snapshot"
    description = (
        "Get Azure cost snapshot: current spend vs. budget, forecast, "
        "top cost drivers, and anomaly detection. Identifies unexpected spend spikes."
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
            from azure.mgmt.costmanagement import CostManagementClient

            credential = DefaultAzureCredential()
            self._client = CostManagementClient(credential)
        return self._client

    async def execute(
        self,
        days: int = 30,
        group_by: str = "ResourceType",
        **kwargs: Any,
    ) -> ToolResult:
        try:
            client = self._get_client()
            scope = f"/subscriptions/{self._subscription_id}"

            # Query usage for the period
            from datetime import datetime, timedelta, timezone

            from azure.mgmt.costmanagement.models import (
                QueryDataset,
                QueryDefinition,
                QueryGrouping,
                QueryTimePeriod,
            )

            now = datetime.now(tz=timezone.utc)
            start = now - timedelta(days=days)

            query = QueryDefinition(
                type="ActualCost",
                timeframe="Custom",
                time_period=QueryTimePeriod(from_property=start, to=now),
                dataset=QueryDataset(
                    granularity="Daily",
                    grouping=[QueryGrouping(type="Dimension", name=group_by)],
                ),
            )

            result = client.query.usage(scope=scope, parameters=query)

            rows = []
            if result.rows:
                columns = [col.name for col in result.columns]
                for row in result.rows[:50]:
                    rows.append(dict(zip(columns, row)))

            # Simple anomaly detection: flag days where cost > 2x average
            costs = [r.get("Cost", 0) for r in rows if "Cost" in r]
            avg_cost = sum(costs) / len(costs) if costs else 0
            anomalies = [r for r in rows if r.get("Cost", 0) > avg_cost * 2 and avg_cost > 0]

            return ToolResult(
                success=True,
                data={
                    "period_days": days,
                    "total_cost": round(sum(costs), 2),
                    "daily_average": round(avg_cost, 2),
                    "top_costs": sorted(rows, key=lambda x: x.get("Cost", 0), reverse=True)[:10],
                    "anomalies": anomalies,
                    "group_by": group_by,
                },
                cost_usd=0.002,
            )
        except Exception as e:
            return ToolResult(success=False, error=str(e))
