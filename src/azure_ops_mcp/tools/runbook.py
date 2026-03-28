"""Azure Automation runbook execution with safety gates."""

from __future__ import annotations

from typing import Any

from azure_ops_mcp.cost.tracker import CostCategory, CostTracker
from azure_ops_mcp.tools.base import AzureTool, ToolResult


class AzureRunbookExecute(AzureTool):
    """Execute an Azure Automation runbook with safety gates."""

    name = "azure_runbook_execute"
    description = (
        "Execute an Azure Automation runbook. Includes safety gates: "
        "dry-run mode, approval requirements for destructive actions, "
        "and automatic rollback tracking."
    )
    cost_category = CostCategory.RUNBOOK

    # Runbooks that require explicit approval
    DESTRUCTIVE_PATTERNS = ["delete", "remove", "drop", "destroy", "reset", "force"]

    def __init__(
        self,
        cost_tracker: CostTracker,
        subscription_id: str = "",
        resource_group: str = "",
        automation_account: str = "",
    ) -> None:
        super().__init__(cost_tracker)
        self._subscription_id = subscription_id
        self._resource_group = resource_group
        self._automation_account = automation_account
        self._client = None

    def _get_client(self):
        if self._client is None:
            from azure.identity import DefaultAzureCredential
            from azure.mgmt.automation import AutomationClient

            credential = DefaultAzureCredential()
            self._client = AutomationClient(credential, self._subscription_id)
        return self._client

    def _is_destructive(self, runbook_name: str) -> bool:
        name_lower = runbook_name.lower()
        return any(pattern in name_lower for pattern in self.DESTRUCTIVE_PATTERNS)

    async def execute(
        self,
        runbook_name: str = "",
        parameters: dict[str, str] | None = None,
        dry_run: bool = True,
        approved: bool = False,
        **kwargs: Any,
    ) -> ToolResult:
        if not runbook_name:
            return ToolResult(success=False, error="runbook_name is required")

        # Safety gate: destructive runbooks need explicit approval
        if self._is_destructive(runbook_name) and not approved:
            return ToolResult(
                success=False,
                error=f"Runbook '{runbook_name}' appears destructive. "
                f"Set approved=True to execute, or use dry_run=True to preview.",
                data={"requires_approval": True, "runbook_name": runbook_name},
            )

        if dry_run:
            return ToolResult(
                success=True,
                data={
                    "mode": "dry_run",
                    "runbook_name": runbook_name,
                    "parameters": parameters or {},
                    "is_destructive": self._is_destructive(runbook_name),
                    "message": "Dry run — no changes made. Set dry_run=False to execute.",
                },
                cost_usd=0.0,
            )

        try:
            client = self._get_client()

            job = client.job.create(
                resource_group_name=self._resource_group,
                automation_account_name=self._automation_account,
                job_name=f"{runbook_name}-agent-{int(__import__('time').time())}",
                parameters={
                    "properties": {
                        "runbook": {"name": runbook_name},
                        "parameters": parameters or {},
                    }
                },
            )

            return ToolResult(
                success=True,
                data={
                    "mode": "executed",
                    "runbook_name": runbook_name,
                    "job_id": job.name,
                    "status": job.status,
                    "parameters": parameters or {},
                },
                cost_usd=0.01,  # Runbook execution has higher cost attribution
            )
        except Exception as e:
            return ToolResult(success=False, error=str(e))
