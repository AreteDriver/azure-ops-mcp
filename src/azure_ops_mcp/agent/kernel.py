"""Semantic Kernel setup — wraps Azure ops tools as SK plugins."""

from __future__ import annotations

import json
from typing import Annotated, Any

from semantic_kernel import Kernel
from semantic_kernel.functions import kernel_function

from azure_ops_mcp.config import ServerConfig
from azure_ops_mcp.server import build_tools


class AzureOpsPlugin:
    """Semantic Kernel plugin that wraps all Azure ops tools."""

    def __init__(self, config: ServerConfig | None = None) -> None:
        if config is None:
            config = ServerConfig()
        self._tools = build_tools(config)

    async def _call(self, tool_name: str, **kwargs: Any) -> str:
        tool = self._tools.get(tool_name)
        if not tool:
            return json.dumps({"error": f"Unknown tool: {tool_name}"})
        result = await tool.run(**kwargs)
        return json.dumps(result.to_dict(), indent=2, default=str)

    @kernel_function(name="health_check", description="Check Azure resource health")
    async def health_check(
        self,
        resource_group: Annotated[str, "Resource group to filter"] = "",
        resource_type: Annotated[str, "Resource type to filter"] = "",
    ) -> str:
        return await self._call(
            "azure_health_check",
            resource_group=resource_group or None,
            resource_type=resource_type or None,
        )

    @kernel_function(name="query_logs", description="Query Log Analytics with KQL")
    async def query_logs(
        self,
        query: Annotated[str, "KQL query or shortcut"],
        timespan_hours: Annotated[int, "Hours to look back"] = 24,
    ) -> str:
        return await self._call("azure_query_logs", query=query, timespan_hours=timespan_hours)

    @kernel_function(name="cost_snapshot", description="Get Azure cost overview and anomalies")
    async def cost_snapshot(
        self,
        days: Annotated[int, "Number of days"] = 30,
        group_by: Annotated[str, "Group by dimension"] = "ResourceType",
    ) -> str:
        return await self._call("azure_cost_snapshot", days=days, group_by=group_by)

    @kernel_function(name="diagnose", description="Deep diagnostic on an Azure resource")
    async def diagnose(
        self,
        resource_id: Annotated[str, "Full Azure resource ID"],
        timespan_hours: Annotated[int, "Hours to look back"] = 6,
    ) -> str:
        return await self._call(
            "azure_diagnose", resource_id=resource_id, timespan_hours=timespan_hours
        )

    @kernel_function(name="diff", description="What changed in Azure recently")
    async def diff(
        self,
        hours: Annotated[int, "Hours to look back"] = 6,
        category: Annotated[str, "Filter by category"] = "",
    ) -> str:
        return await self._call("azure_diff", hours=hours, category=category or None)

    @kernel_function(name="security_posture", description="Azure Defender findings")
    async def security_posture(
        self,
        severity: Annotated[str, "Filter by severity"] = "",
    ) -> str:
        return await self._call("azure_security_posture", severity=severity or None)

    @kernel_function(name="run_runbook", description="Execute Azure Automation runbook")
    async def run_runbook(
        self,
        runbook_name: Annotated[str, "Runbook to execute"],
        dry_run: Annotated[bool, "Preview without executing"] = True,
        approved: Annotated[bool, "Approve destructive actions"] = False,
    ) -> str:
        return await self._call(
            "azure_runbook_execute",
            runbook_name=runbook_name,
            dry_run=dry_run,
            approved=approved,
        )

    @kernel_function(
        name="correlate",
        description="Find similar past incidents from memory",
    )
    async def correlate(
        self,
        symptoms: Annotated[str, "Current symptoms to match"],
        n_results: Annotated[int, "Number of results"] = 5,
    ) -> str:
        return await self._call("azure_correlate", symptoms=symptoms, n_results=n_results)

    @kernel_function(name="cost_report", description="Agent's own cost report")
    async def cost_report(self) -> str:
        return await self._call("ops_cost_report")


def create_kernel(config: ServerConfig | None = None) -> Kernel:
    """Create a Semantic Kernel with the Azure Ops plugin loaded."""
    kernel = Kernel()
    plugin = AzureOpsPlugin(config)
    kernel.add_plugin(plugin, plugin_name="azure_ops")
    return kernel
