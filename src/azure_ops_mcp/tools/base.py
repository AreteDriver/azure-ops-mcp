"""Base class for Azure operations tools with cost tracking."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from azure_ops_mcp.cost.tracker import CostCategory, CostTracker

logger = logging.getLogger(__name__)


@dataclass
class ToolResult:
    """Standardized tool response."""

    success: bool
    data: Any = None
    error: str | None = None
    cost_usd: float = 0.0
    tokens: int = 0

    def to_dict(self) -> dict:
        result = {"success": self.success}
        if self.data is not None:
            result["data"] = self.data
        if self.error:
            result["error"] = self.error
        result["cost"] = {"usd": round(self.cost_usd, 6), "tokens": self.tokens}
        return result


class AzureTool(ABC):
    """Base class for all Azure operations tools."""

    name: str = ""
    description: str = ""
    cost_category: CostCategory = CostCategory.AZURE_API

    def __init__(self, cost_tracker: CostTracker) -> None:
        self._cost_tracker = cost_tracker

    @abstractmethod
    async def execute(self, **kwargs: Any) -> ToolResult:
        """Execute the tool. Subclasses implement this."""

    async def run(self, incident_id: str | None = None, **kwargs: Any) -> ToolResult:
        """Execute with cost tracking and budget gating."""
        estimated_cost = self.estimate_cost(**kwargs)

        if not self._cost_tracker.can_spend(estimated_cost, incident_id):
            return ToolResult(
                success=False,
                error=f"Budget exceeded. Estimated cost: ${estimated_cost:.4f}. "
                f"Session remaining: ${self._cost_tracker.session_gate.remaining:.4f}",
            )

        try:
            result = await self.execute(**kwargs)
        except Exception as e:
            logger.exception("Tool %s failed", self.name)
            result = ToolResult(success=False, error=str(e))

        self._cost_tracker.record(
            category=self.cost_category,
            description=f"{self.name}({kwargs})",
            cost_usd=result.cost_usd,
            tokens=result.tokens,
            incident_id=incident_id,
        )

        return result

    def estimate_cost(self, **kwargs: Any) -> float:
        """Estimate cost before execution. Override for expensive tools."""
        return 0.001  # Default: ~$0.001 per Azure API call
