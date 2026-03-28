"""Cost tracking for agent operations — every action has a receipt."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum


class CostCategory(str, Enum):
    AZURE_API = "azure_api"
    LLM_TOKENS = "llm_tokens"
    MEMORY_QUERY = "memory_query"
    RUNBOOK = "runbook"


@dataclass
class CostEntry:
    category: CostCategory
    description: str
    cost_usd: float
    tokens: int = 0
    timestamp: float = field(default_factory=time.time)


@dataclass
class BudgetGate:
    limit_usd: float
    warn_threshold: float = 0.8
    spent_usd: float = 0.0

    @property
    def remaining(self) -> float:
        return max(0.0, self.limit_usd - self.spent_usd)

    @property
    def at_warning(self) -> bool:
        return self.spent_usd >= (self.limit_usd * self.warn_threshold)

    @property
    def exceeded(self) -> bool:
        return self.spent_usd >= self.limit_usd


class CostTracker:
    """Tracks all costs across a session with per-incident breakdown."""

    def __init__(self, session_budget: float = 5.0, incident_budget: float = 2.0) -> None:
        self.session_gate = BudgetGate(limit_usd=session_budget)
        self.incident_budget = incident_budget
        self._entries: list[CostEntry] = []
        self._incident_gates: dict[str, BudgetGate] = {}
        self._session_start = time.time()

    def record(
        self,
        category: CostCategory,
        description: str,
        cost_usd: float,
        tokens: int = 0,
        incident_id: str | None = None,
    ) -> CostEntry:
        entry = CostEntry(
            category=category,
            description=description,
            cost_usd=cost_usd,
            tokens=tokens,
        )
        self._entries.append(entry)
        self.session_gate.spent_usd += cost_usd

        if incident_id:
            if incident_id not in self._incident_gates:
                self._incident_gates[incident_id] = BudgetGate(limit_usd=self.incident_budget)
            self._incident_gates[incident_id].spent_usd += cost_usd

        return entry

    def can_spend(self, amount: float, incident_id: str | None = None) -> bool:
        if self.session_gate.spent_usd + amount > self.session_gate.limit_usd:
            return False
        if incident_id and incident_id in self._incident_gates:
            gate = self._incident_gates[incident_id]
            if gate.spent_usd + amount > gate.limit_usd:
                return False
        return True

    def summary(self) -> dict:
        by_category: dict[str, float] = {}
        total_tokens = 0
        for entry in self._entries:
            by_category[entry.category.value] = (
                by_category.get(entry.category.value, 0.0) + entry.cost_usd
            )
            total_tokens += entry.tokens

        return {
            "total_cost_usd": round(self.session_gate.spent_usd, 6),
            "total_tokens": total_tokens,
            "api_calls": len(self._entries),
            "by_category": {k: round(v, 6) for k, v in by_category.items()},
            "session_budget_remaining": round(self.session_gate.remaining, 6),
            "session_duration_seconds": round(time.time() - self._session_start, 1),
            "incidents": {
                iid: {
                    "spent": round(g.spent_usd, 6),
                    "remaining": round(g.remaining, 6),
                    "at_warning": g.at_warning,
                }
                for iid, g in self._incident_gates.items()
            },
        }
