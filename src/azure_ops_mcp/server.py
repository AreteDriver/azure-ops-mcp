"""MCP Server — exposes Azure ops tools to any MCP-compatible AI assistant."""

from __future__ import annotations

import json
import logging
from typing import Any

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent, Tool

from azure_ops_mcp.config import ServerConfig
from azure_ops_mcp.cost import CostTracker
from azure_ops_mcp.memory import IncidentMemory
from azure_ops_mcp.tools.correlate import AzureCorrelate
from azure_ops_mcp.tools.cost_snapshot import AzureCostSnapshot
from azure_ops_mcp.tools.diagnose import AzureDiagnose
from azure_ops_mcp.tools.diff import AzureDiff

# Lazy import to avoid circular — handoff needs memory at init
from azure_ops_mcp.tools.handoff import GetLastHandoff, ShiftHandoff
from azure_ops_mcp.tools.health import AzureHealthCheck
from azure_ops_mcp.tools.logs import AzureQueryLogs
from azure_ops_mcp.tools.ops_cost import OpsCostReport
from azure_ops_mcp.tools.runbook import AzureRunbookExecute
from azure_ops_mcp.tools.runbook_gen import RunbookGenerator, RunbookLibrary
from azure_ops_mcp.tools.security import AzureSecurityPosture

logger = logging.getLogger(__name__)


def build_tools(config: ServerConfig) -> dict[str, Any]:
    """Construct all tools with shared cost tracker and memory."""
    cost_tracker = CostTracker(
        session_budget=config.cost.budget_per_session,
        incident_budget=config.cost.budget_per_incident,
    )
    memory = IncidentMemory(
        data_dir=config.memory.data_dir,
        collection_name=config.memory.collection_name,
    )

    sub_id = config.azure.subscription_id

    return {
        "azure_health_check": AzureHealthCheck(cost_tracker, subscription_id=sub_id),
        "azure_query_logs": AzureQueryLogs(cost_tracker, workspace_id=config.azure.workspace_id),
        "azure_cost_snapshot": AzureCostSnapshot(cost_tracker, subscription_id=sub_id),
        "azure_diagnose": AzureDiagnose(cost_tracker, subscription_id=sub_id),
        "azure_diff": AzureDiff(cost_tracker, subscription_id=sub_id),
        "azure_security_posture": AzureSecurityPosture(cost_tracker, subscription_id=sub_id),
        "azure_runbook_execute": AzureRunbookExecute(
            cost_tracker,
            subscription_id=sub_id,
            resource_group=config.azure.resource_group,
        ),
        "azure_correlate": AzureCorrelate(cost_tracker, incident_memory=memory),
        "ops_cost_report": OpsCostReport(cost_tracker),
        # Pro features
        "shift_handoff": ShiftHandoff(cost_tracker, incident_memory=memory),
        "get_last_handoff": GetLastHandoff(cost_tracker),
        "generate_runbook": RunbookGenerator(cost_tracker),
        "search_runbooks": RunbookLibrary(cost_tracker),
    }


# Tool parameter schemas for MCP
TOOL_SCHEMAS: dict[str, dict] = {
    "azure_health_check": {
        "type": "object",
        "properties": {
            "resource_group": {"type": "string", "description": "Filter by resource group"},
            "resource_type": {"type": "string", "description": "Filter by resource type"},
        },
    },
    "azure_query_logs": {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": (
                    "KQL query or shortcut: errors, slow_requests, "
                    "availability, resource_health, deployments"
                ),
            },
            "timespan_hours": {"type": "integer", "default": 24},
            "threshold_ms": {"type": "integer", "default": 5000},
        },
        "required": ["query"],
    },
    "azure_cost_snapshot": {
        "type": "object",
        "properties": {
            "days": {"type": "integer", "default": 30},
            "group_by": {"type": "string", "default": "ResourceType"},
        },
    },
    "azure_diagnose": {
        "type": "object",
        "properties": {
            "resource_id": {"type": "string", "description": "Full Azure resource ID"},
            "timespan_hours": {"type": "integer", "default": 6},
        },
        "required": ["resource_id"],
    },
    "azure_diff": {
        "type": "object",
        "properties": {
            "hours": {"type": "integer", "default": 6},
            "category": {"type": "string", "description": "Filter: Administrative, Security, etc."},
        },
    },
    "azure_security_posture": {
        "type": "object",
        "properties": {
            "severity": {"type": "string", "description": "Filter: critical, high, medium, low"},
        },
    },
    "azure_runbook_execute": {
        "type": "object",
        "properties": {
            "runbook_name": {"type": "string"},
            "parameters": {"type": "object"},
            "dry_run": {"type": "boolean", "default": True},
            "approved": {"type": "boolean", "default": False},
        },
        "required": ["runbook_name"],
    },
    "azure_correlate": {
        "type": "object",
        "properties": {
            "symptoms": {"type": "string", "description": "Describe current symptoms"},
            "affected_resources": {"type": "array", "items": {"type": "string"}},
            "n_results": {"type": "integer", "default": 5},
            "threshold": {"type": "number", "default": 0.7},
        },
        "required": ["symptoms"],
    },
    "ops_cost_report": {
        "type": "object",
        "properties": {},
    },
    # Pro features
    "shift_handoff": {
        "type": "object",
        "properties": {
            "outgoing_notes": {
                "type": "string",
                "description": "Notes from the outgoing shift",
            },
            "watch_items": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Items the next shift should monitor",
            },
            "pending_actions": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Actions that still need to be completed",
            },
        },
    },
    "get_last_handoff": {
        "type": "object",
        "properties": {},
    },
    "generate_runbook": {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Runbook title"},
            "description": {"type": "string"},
            "trigger_conditions": {
                "type": "array",
                "items": {"type": "string"},
                "description": "When to use this runbook",
            },
            "steps": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Resolution steps in order",
            },
            "rollback_steps": {
                "type": "array",
                "items": {"type": "string"},
                "description": "How to undo if steps fail",
            },
            "source_incident_id": {"type": "string"},
            "tags": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["title", "steps"],
    },
    "search_runbooks": {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Search by keyword"},
            "tag": {"type": "string", "description": "Filter by tag"},
        },
    },
}


async def run_server(config: ServerConfig | None = None) -> None:
    """Run the MCP server over stdio."""
    if config is None:
        config = ServerConfig()

    tools = build_tools(config)
    server = Server("azure-ops-mcp")

    @server.list_tools()
    async def list_tools() -> list[Tool]:
        result = []
        for name, tool in tools.items():
            result.append(
                Tool(
                    name=name,
                    description=tool.description,
                    inputSchema=TOOL_SCHEMAS.get(name, {"type": "object", "properties": {}}),
                )
            )
        return result

    @server.call_tool()
    async def call_tool(name: str, arguments: dict) -> list[TextContent]:
        if name not in tools:
            return [TextContent(type="text", text=json.dumps({"error": f"Unknown tool: {name}"}))]

        tool = tools[name]
        result = await tool.run(**arguments)

        return [TextContent(type="text", text=json.dumps(result.to_dict(), indent=2, default=str))]

    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())
