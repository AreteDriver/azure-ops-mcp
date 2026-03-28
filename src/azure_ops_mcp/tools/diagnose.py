"""Azure resource diagnostic tool — the agent's investigation entry point."""

from __future__ import annotations

from typing import Any

from azure_ops_mcp.cost.tracker import CostCategory, CostTracker
from azure_ops_mcp.tools.base import AzureTool, ToolResult


class AzureDiagnose(AzureTool):
    """Deep diagnostic on a specific Azure resource."""

    name = "azure_diagnose"
    description = (
        "Deep diagnostic on a specific Azure resource. Pulls metrics, recent alerts, "
        "activity log changes, and checks incident memory for similar past issues. "
        "The primary investigation tool."
    )
    cost_category = CostCategory.AZURE_API

    def __init__(
        self,
        cost_tracker: CostTracker,
        subscription_id: str = "",
    ) -> None:
        super().__init__(cost_tracker)
        self._subscription_id = subscription_id
        self._monitor_client = None
        self._resource_client = None

    def _get_monitor_client(self):
        if self._monitor_client is None:
            from azure.identity import DefaultAzureCredential
            from azure.mgmt.monitor import MonitorManagementClient

            credential = DefaultAzureCredential()
            self._monitor_client = MonitorManagementClient(credential, self._subscription_id)
        return self._monitor_client

    def _get_resource_client(self):
        if self._resource_client is None:
            from azure.identity import DefaultAzureCredential
            from azure.mgmt.resource import ResourceManagementClient

            credential = DefaultAzureCredential()
            self._resource_client = ResourceManagementClient(credential, self._subscription_id)
        return self._resource_client

    async def execute(
        self,
        resource_id: str = "",
        timespan_hours: int = 6,
        **kwargs: Any,
    ) -> ToolResult:
        if not resource_id:
            return ToolResult(success=False, error="resource_id is required")

        diagnostics: dict[str, Any] = {"resource_id": resource_id, "timespan_hours": timespan_hours}

        # 1. Get resource details
        try:
            rc = self._get_resource_client()
            resource = rc.resources.get_by_id(resource_id, api_version="2023-07-01")
            diagnostics["resource"] = {
                "name": resource.name,
                "type": resource.type,
                "location": resource.location,
                "provisioning_state": getattr(resource, "provisioning_state", "Unknown"),
                "tags": resource.tags or {},
            }
        except Exception as e:
            diagnostics["resource_error"] = str(e)

        # 2. Get recent metrics
        try:
            mc = self._get_monitor_client()
            from datetime import datetime, timedelta, timezone

            now = datetime.now(tz=timezone.utc)
            start = now - timedelta(hours=timespan_hours)
            timespan_str = f"{start.isoformat()}/{now.isoformat()}"

            metrics = mc.metrics.list(
                resource_uri=resource_id,
                timespan=timespan_str,
                interval="PT5M",
            )

            metric_data = []
            for metric in metrics.value[:10]:
                for ts in metric.timeseries:
                    for dp in ts.data[-5:]:  # Last 5 data points
                        metric_data.append(
                            {
                                "metric": metric.name.localized_value,
                                "timestamp": dp.time_stamp.isoformat() if dp.time_stamp else "",
                                "average": dp.average,
                                "maximum": dp.maximum,
                                "total": dp.total,
                            }
                        )
            diagnostics["metrics"] = metric_data
        except Exception as e:
            diagnostics["metrics_error"] = str(e)

        # 3. Get recent alerts
        try:
            mc = self._get_monitor_client()
            alerts = list(mc.alert_rules.list_by_subscription())
            relevant_alerts = [
                {
                    "name": a.name,
                    "description": a.description,
                    "is_enabled": a.is_enabled,
                }
                for a in alerts
                if resource_id in (getattr(a, "scopes", []) or [])
            ]
            diagnostics["alerts"] = relevant_alerts[:10]
        except Exception as e:
            diagnostics["alerts_error"] = str(e)

        # 4. Get recent activity log
        try:
            mc = self._get_monitor_client()
            from datetime import datetime, timedelta, timezone

            now = datetime.now(tz=timezone.utc)
            start = now - timedelta(hours=timespan_hours)
            filter_str = (
                f"eventTimestamp ge '{start.isoformat()}' and resourceUri eq '{resource_id}'"
            )

            activities = list(mc.activity_logs.list(filter=filter_str))
            diagnostics["recent_changes"] = [
                {
                    "operation": a.operation_name.localized_value if a.operation_name else "",
                    "status": a.status.localized_value if a.status else "",
                    "caller": a.caller,
                    "timestamp": a.event_timestamp.isoformat() if a.event_timestamp else "",
                }
                for a in activities[:20]
            ]
        except Exception as e:
            diagnostics["activity_error"] = str(e)

        return ToolResult(
            success=True,
            data=diagnostics,
            cost_usd=0.005,
        )
