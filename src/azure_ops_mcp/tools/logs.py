"""Azure Log Analytics query tool."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from azure_ops_mcp.cost.tracker import CostCategory, CostTracker
from azure_ops_mcp.tools.base import AzureTool, ToolResult


class AzureQueryLogs(AzureTool):
    """Query Azure Log Analytics with KQL or natural language."""

    name = "azure_query_logs"
    description = (
        "Query Azure Log Analytics workspace. Accepts KQL queries directly or "
        "natural language descriptions that get translated to KQL. Returns structured results."
    )
    cost_category = CostCategory.AZURE_API

    # Common KQL templates for natural language shortcuts  # noqa: E501
    KQL_TEMPLATES = {
        "errors": (  # noqa: E501
            "AppExceptions | where TimeGenerated > ago({timespan})"
            " | summarize count() by ProblemId, OuterMessage | top 20 by count_"
        ),
        "slow_requests": (
            "AppRequests | where TimeGenerated > ago({timespan})"
            " | where DurationMs > {threshold_ms}"
            " | summarize avg(DurationMs), count() by Name"
            " | top 20 by avg_DurationMs"
        ),
        "availability": (
            "AppAvailabilityResults | where TimeGenerated > ago({timespan})"
            " | summarize Success=countif(Success == true), Total=count() by Name"
            " | extend Rate=round(100.0 * Success / Total, 2)"
        ),
        "resource_health": (
            "AzureActivity | where TimeGenerated > ago({timespan})"
            " | where CategoryValue == 'ResourceHealth'"
            " | project TimeGenerated, ResourceId, OperationNameValue, StatusValue"
        ),
        "deployments": (
            "AzureActivity | where TimeGenerated > ago({timespan})"
            " | where CategoryValue == 'Administrative'"
            " | where OperationNameValue contains 'deploy'"
            " | project TimeGenerated, Caller, ResourceId, StatusValue"
        ),
    }

    def __init__(
        self,
        cost_tracker: CostTracker,
        workspace_id: str = "",
    ) -> None:
        super().__init__(cost_tracker)
        self._workspace_id = workspace_id
        self._client = None

    def _get_client(self):
        if self._client is None:
            from azure.identity import DefaultAzureCredential
            from azure.monitor.query import LogsQueryClient

            credential = DefaultAzureCredential()
            self._client = LogsQueryClient(credential)
        return self._client

    def _resolve_query(self, query: str, timespan_hours: int = 24, threshold_ms: int = 5000) -> str:
        """Resolve a template shortcut or pass through raw KQL."""
        template_key = query.lower().strip()
        if template_key in self.KQL_TEMPLATES:
            return self.KQL_TEMPLATES[template_key].format(
                timespan=f"{timespan_hours}h",
                threshold_ms=threshold_ms,
            )
        return query

    async def execute(
        self,
        query: str = "",
        timespan_hours: int = 24,
        threshold_ms: int = 5000,
        **kwargs: Any,
    ) -> ToolResult:
        if not query:
            return ToolResult(
                success=False,
                error="Query required. Use KQL or shortcuts: " + ", ".join(self.KQL_TEMPLATES),
            )

        kql = self._resolve_query(query, timespan_hours, threshold_ms)

        try:
            client = self._get_client()
            response = client.query_workspace(
                workspace_id=self._workspace_id,
                query=kql,
                timespan=timedelta(hours=timespan_hours),
            )

            rows = []
            if hasattr(response, "tables") and response.tables:
                table = response.tables[0]
                columns = [col.name for col in table.columns]
                for row in table.rows[:100]:  # Cap at 100 rows
                    rows.append(dict(zip(columns, row)))

            return ToolResult(
                success=True,
                data={
                    "query": kql,
                    "row_count": len(rows),
                    "rows": rows,
                    "timespan_hours": timespan_hours,
                },
                cost_usd=0.005,  # Log Analytics queries cost more
            )
        except Exception as e:
            return ToolResult(success=False, error=str(e), cost_usd=0.001)
