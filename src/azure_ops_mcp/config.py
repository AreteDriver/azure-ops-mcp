"""Configuration for Azure Ops MCP Server."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, Field


class AzureConfig(BaseModel):
    """Azure connection settings. Reads from env vars or config file."""

    subscription_id: str = Field(default="", description="Azure subscription ID")
    resource_group: str = Field(default="", description="Default resource group")
    workspace_id: str = Field(default="", description="Log Analytics workspace ID")
    tenant_id: str = Field(default="", description="Azure AD tenant ID")

    @classmethod
    def from_env(cls) -> AzureConfig:
        return cls(
            subscription_id=os.getenv("AZURE_SUBSCRIPTION_ID", ""),
            resource_group=os.getenv("AZURE_RESOURCE_GROUP", ""),
            workspace_id=os.getenv("AZURE_LOG_ANALYTICS_WORKSPACE_ID", ""),
            tenant_id=os.getenv("AZURE_TENANT_ID", ""),
        )


class CostConfig(BaseModel):
    """Cost tracking configuration."""

    budget_per_session: float = Field(default=5.0, description="Max $ per session")
    budget_per_incident: float = Field(default=2.0, description="Max $ per incident")
    warn_threshold: float = Field(default=0.8, description="Warn at this % of budget")


class MemoryConfig(BaseModel):
    """Incident memory configuration."""

    data_dir: Path = Field(
        default_factory=lambda: Path.home() / ".azure-ops-mcp",
        description="Data directory for persistent storage",
    )
    collection_name: str = Field(default="incidents", description="ChromaDB collection name")
    similarity_threshold: float = Field(
        default=0.75, description="Min similarity for incident correlation"
    )


class ServerConfig(BaseModel):
    """Top-level server configuration."""

    azure: AzureConfig = Field(default_factory=AzureConfig.from_env)
    cost: CostConfig = Field(default_factory=CostConfig)
    memory: MemoryConfig = Field(default_factory=MemoryConfig)
    log_level: str = Field(default="INFO")
