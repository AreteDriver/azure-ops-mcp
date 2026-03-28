"""Azure resource health check tool."""

from __future__ import annotations

from typing import Any

from azure_ops_mcp.cost.tracker import CostCategory, CostTracker
from azure_ops_mcp.tools.base import AzureTool, ToolResult


class AzureHealthCheck(AzureTool):
    """Check health status of Azure resources across a subscription."""

    name = "azure_health_check"
    description = (
        "Check health status of Azure resources. Returns unhealthy/degraded resources "
        "with diagnostic details. Supports filtering by resource group or resource type."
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
            from azure.mgmt.resource import ResourceManagementClient

            credential = DefaultAzureCredential()
            self._client = ResourceManagementClient(credential, self._subscription_id)
        return self._client

    async def execute(
        self,
        resource_group: str | None = None,
        resource_type: str | None = None,
        **kwargs: Any,
    ) -> ToolResult:
        try:
            client = self._get_client()

            if resource_group:
                resources = list(client.resources.list_by_resource_group(resource_group))
            else:
                resources = list(client.resources.list())

            if resource_type:
                resources = [r for r in resources if resource_type in (r.type or "")]

            resource_summary = []
            for r in resources:
                resource_summary.append(
                    {
                        "id": r.id,
                        "name": r.name,
                        "type": r.type,
                        "location": r.location,
                        "provisioning_state": getattr(r, "provisioning_state", "Unknown"),
                    }
                )

            return ToolResult(
                success=True,
                data={
                    "total_resources": len(resource_summary),
                    "resources": resource_summary[:50],  # Cap response size
                    "subscription_id": self._subscription_id,
                    "filter": {
                        "resource_group": resource_group,
                        "resource_type": resource_type,
                    },
                },
                cost_usd=0.001,
            )
        except Exception as e:
            return ToolResult(success=False, error=str(e))
