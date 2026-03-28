"""Tests for cost tracking."""

from azure_ops_mcp.cost.tracker import BudgetGate, CostCategory, CostEntry, CostTracker


class TestBudgetGate:
    def test_remaining(self):
        gate = BudgetGate(limit_usd=5.0, spent_usd=2.0)
        assert gate.remaining == 3.0

    def test_remaining_never_negative(self):
        gate = BudgetGate(limit_usd=5.0, spent_usd=10.0)
        assert gate.remaining == 0.0

    def test_at_warning(self):
        gate = BudgetGate(limit_usd=10.0, warn_threshold=0.8, spent_usd=8.0)
        assert gate.at_warning is True

    def test_not_at_warning(self):
        gate = BudgetGate(limit_usd=10.0, warn_threshold=0.8, spent_usd=7.0)
        assert gate.at_warning is False

    def test_exceeded(self):
        gate = BudgetGate(limit_usd=5.0, spent_usd=5.0)
        assert gate.exceeded is True

    def test_not_exceeded(self):
        gate = BudgetGate(limit_usd=5.0, spent_usd=4.99)
        assert gate.exceeded is False


class TestCostEntry:
    def test_creation(self):
        entry = CostEntry(
            category=CostCategory.AZURE_API,
            description="test",
            cost_usd=0.01,
            tokens=100,
        )
        assert entry.cost_usd == 0.01
        assert entry.tokens == 100
        assert entry.timestamp > 0


class TestCostTracker:
    def test_record(self):
        tracker = CostTracker(session_budget=5.0)
        entry = tracker.record(CostCategory.AZURE_API, "test call", 0.01)
        assert entry.cost_usd == 0.01
        assert tracker.session_gate.spent_usd == 0.01

    def test_record_with_incident(self):
        tracker = CostTracker(session_budget=5.0, incident_budget=2.0)
        tracker.record(CostCategory.AZURE_API, "test", 0.5, incident_id="inc-1")
        tracker.record(CostCategory.AZURE_API, "test2", 0.3, incident_id="inc-1")
        assert tracker._incident_gates["inc-1"].spent_usd == 0.8

    def test_can_spend_session_limit(self):
        tracker = CostTracker(session_budget=1.0)
        tracker.record(CostCategory.AZURE_API, "test", 0.9)
        assert tracker.can_spend(0.05) is True
        assert tracker.can_spend(0.2) is False

    def test_can_spend_incident_limit(self):
        tracker = CostTracker(session_budget=10.0, incident_budget=1.0)
        tracker.record(CostCategory.AZURE_API, "test", 0.9, incident_id="inc-1")
        assert tracker.can_spend(0.05, incident_id="inc-1") is True
        assert tracker.can_spend(0.2, incident_id="inc-1") is False

    def test_summary(self):
        tracker = CostTracker(session_budget=5.0)
        tracker.record(CostCategory.AZURE_API, "api call", 0.01, tokens=50)
        tracker.record(CostCategory.LLM_TOKENS, "inference", 0.05, tokens=1000)
        tracker.record(CostCategory.MEMORY_QUERY, "recall", 0.001)

        summary = tracker.summary()
        assert summary["total_cost_usd"] == 0.061
        assert summary["total_tokens"] == 1050
        assert summary["api_calls"] == 3
        assert "azure_api" in summary["by_category"]
        assert "llm_tokens" in summary["by_category"]
        assert "memory_query" in summary["by_category"]

    def test_multiple_incidents(self):
        tracker = CostTracker(session_budget=10.0, incident_budget=2.0)
        tracker.record(CostCategory.AZURE_API, "a", 0.5, incident_id="inc-1")
        tracker.record(CostCategory.AZURE_API, "b", 0.3, incident_id="inc-2")

        summary = tracker.summary()
        assert "inc-1" in summary["incidents"]
        assert "inc-2" in summary["incidents"]
        assert summary["incidents"]["inc-1"]["spent"] == 0.5
        assert summary["incidents"]["inc-2"]["spent"] == 0.3
