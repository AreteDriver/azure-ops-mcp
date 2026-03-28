"""Azure security posture tool — Defender for Cloud findings."""

from __future__ import annotations

from typing import Any

from azure_ops_mcp.cost.tracker import CostCategory, CostTracker
from azure_ops_mcp.tools.base import AzureTool, ToolResult


class AzureSecurityPosture(AzureTool):
    """Check Azure security posture via Defender for Cloud."""

    name = "azure_security_posture"
    description = (
        "Get security posture from Azure Defender for Cloud. Returns prioritized findings: "
        "critical vulnerabilities, misconfigurations, compliance gaps, and recommendations."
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
            from azure.mgmt.security import SecurityCenter

            credential = DefaultAzureCredential()
            self._client = SecurityCenter(credential, self._subscription_id, "")
        return self._client

    async def execute(
        self,
        severity: str | None = None,
        **kwargs: Any,
    ) -> ToolResult:
        try:
            client = self._get_client()

            # Get security assessments
            scope = f"/subscriptions/{self._subscription_id}"
            assessments = list(client.assessments.list(scope=scope))

            findings = []
            for a in assessments[:50]:
                status = getattr(a.status, "code", "Unknown") if a.status else "Unknown"
                finding_severity = getattr(a, "metadata", None)
                sev = (
                    getattr(finding_severity, "severity", "Unknown")
                    if finding_severity
                    else "Unknown"
                )

                if severity and sev.lower() != severity.lower():
                    continue

                findings.append(
                    {
                        "name": a.display_name or a.name,
                        "status": status,
                        "severity": sev,
                        "resource_id": getattr(a, "resource_details", {}).get("id", ""),
                        "description": getattr(a, "metadata", {}).get("description", "")
                        if isinstance(getattr(a, "metadata", None), dict)
                        else "",
                    }
                )

            # Prioritize: critical > high > medium > low
            severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
            findings.sort(key=lambda x: severity_order.get(x["severity"].lower(), 4))

            by_severity: dict[str, int] = {}
            for f in findings:
                s = f["severity"]
                by_severity[s] = by_severity.get(s, 0) + 1

            unhealthy = [f for f in findings if f["status"].lower() != "healthy"]

            return ToolResult(
                success=True,
                data={
                    "total_assessments": len(findings),
                    "unhealthy": len(unhealthy),
                    "by_severity": by_severity,
                    "findings": unhealthy[:20],
                },
                cost_usd=0.003,
            )
        except Exception as e:
            return ToolResult(success=False, error=str(e))
