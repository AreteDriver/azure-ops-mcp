"""Tests for tool base class."""

from typing import Any

import pytest

from azure_ops_mcp.cost.tracker import CostCategory, CostTracker
from azure_ops_mcp.tools.base import AzureTool, ToolResult


class MockTool(AzureTool):
    name = "mock_tool"
    description = "A mock tool for testing"
    cost_category = CostCategory.AZURE_API

    def __init__(self, cost_tracker: CostTracker, fail: bool = False):
        super().__init__(cost_tracker)
        self._fail = fail

    async def execute(self, **kwargs: Any) -> ToolResult:
        if self._fail:
            raise ValueError("Intentional failure")
        return ToolResult(success=True, data={"mock": True}, cost_usd=0.001, tokens=10)


class TestToolResult:
    def test_to_dict_success(self):
        result = ToolResult(success=True, data={"key": "value"}, cost_usd=0.01, tokens=100)
        d = result.to_dict()
        assert d["success"] is True
        assert d["data"] == {"key": "value"}
        assert d["cost"]["usd"] == 0.01
        assert d["cost"]["tokens"] == 100

    def test_to_dict_error(self):
        result = ToolResult(success=False, error="something broke")
        d = result.to_dict()
        assert d["success"] is False
        assert d["error"] == "something broke"


class TestAzureTool:
    @pytest.mark.asyncio
    async def test_run_success(self):
        tracker = CostTracker()
        tool = MockTool(tracker)
        result = await tool.run()
        assert result.success is True
        assert tracker.session_gate.spent_usd == 0.001

    @pytest.mark.asyncio
    async def test_run_failure_catches_exception(self):
        tracker = CostTracker()
        tool = MockTool(tracker, fail=True)
        result = await tool.run()
        assert result.success is False
        assert "Intentional failure" in result.error

    @pytest.mark.asyncio
    async def test_run_budget_exceeded(self):
        tracker = CostTracker(session_budget=0.0001)
        tool = MockTool(tracker)
        result = await tool.run()
        assert result.success is False
        assert "Budget exceeded" in result.error

    @pytest.mark.asyncio
    async def test_run_tracks_incident(self):
        tracker = CostTracker()
        tool = MockTool(tracker)
        await tool.run(incident_id="inc-1")
        assert "inc-1" in tracker._incident_gates

    def test_estimate_cost_default(self):
        tracker = CostTracker()
        tool = MockTool(tracker)
        assert tool.estimate_cost() == 0.001
