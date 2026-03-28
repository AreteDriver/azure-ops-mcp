"""Tests for runbook generation tool."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from azure_ops_mcp.cost.tracker import CostTracker
from azure_ops_mcp.licensing import LicenseInfo, Tier
from azure_ops_mcp.tools.runbook_gen import RunbookGenerator, RunbookLibrary


def _mock_pro():
    return patch(
        "azure_ops_mcp.licensing.get_license_info",
        return_value=LicenseInfo(tier=Tier.PRO, valid=True),
    )


def _mock_free():
    return patch(
        "azure_ops_mcp.licensing.get_license_info",
        return_value=LicenseInfo(tier=Tier.FREE),
    )


class TestRunbookGenerator:
    @pytest.mark.asyncio
    async def test_generates_runbook(self, tmp_path: Path):
        with _mock_pro():
            tracker = CostTracker()
            tool = RunbookGenerator(tracker, runbook_dir=tmp_path)
            result = await tool.execute(
                title="Fix connection pool exhaustion",
                description="When SQL connections max out",
                trigger_conditions=["Connection timeout errors", "5xx spike"],
                steps=[
                    "Check connection pool metrics",
                    "Identify long-running queries",
                    "Kill stuck connections",
                    "Increase pool size if needed",
                ],
                rollback_steps=["Revert pool size to original"],
                source_incident_id="inc-123",
                tags=["database", "performance"],
            )

            assert result.success is True
            assert result.data["steps_count"] == 4
            assert result.data["total_runbooks"] == 1
            assert "saved_to" in result.data

            # Verify file exists
            saved = Path(result.data["saved_to"])
            assert saved.exists()
            data = json.loads(saved.read_text())
            assert data["title"] == "Fix connection pool exhaustion"
            assert len(data["steps"]) == 4

    @pytest.mark.asyncio
    async def test_requires_title_and_steps(self, tmp_path: Path):
        with _mock_pro():
            tracker = CostTracker()
            tool = RunbookGenerator(tracker, runbook_dir=tmp_path)

            result = await tool.execute(title="No steps")
            assert result.success is False
            assert "required" in result.error

            result = await tool.execute(steps=["step 1"])
            assert result.success is False

    @pytest.mark.asyncio
    async def test_index_grows(self, tmp_path: Path):
        with _mock_pro():
            tracker = CostTracker()
            tool = RunbookGenerator(tracker, runbook_dir=tmp_path)

            await tool.execute(title="Runbook 1", steps=["step 1"])
            await tool.execute(title="Runbook 2", steps=["step 2"])

            index = json.loads((tmp_path / "index.json").read_text())
            assert len(index) == 2

    @pytest.mark.asyncio
    async def test_blocked_on_free_tier(self, tmp_path: Path):
        with _mock_free():
            tracker = CostTracker()
            tool = RunbookGenerator(tracker, runbook_dir=tmp_path)
            result = await tool.execute(title="test", steps=["step"])

            assert result.success is False
            assert result.data["gated"] is True


class TestRunbookLibrary:
    @pytest.mark.asyncio
    async def test_empty_library(self, tmp_path: Path):
        with _mock_pro():
            tracker = CostTracker()
            tool = RunbookLibrary(tracker, runbook_dir=tmp_path / "empty")
            result = await tool.execute()

            assert result.success is True
            assert len(result.data["runbooks"]) == 0

    @pytest.mark.asyncio
    async def test_search_by_query(self, tmp_path: Path):
        with _mock_pro():
            tracker = CostTracker()
            gen = RunbookGenerator(tracker, runbook_dir=tmp_path)
            await gen.execute(
                title="Fix CPU spike", steps=["check top", "kill process"], tags=["perf"]
            )
            await gen.execute(
                title="Fix disk full", steps=["find large files", "clean up"], tags=["capacity"]
            )

            lib = RunbookLibrary(tracker, runbook_dir=tmp_path)
            result = await lib.execute(query="CPU")

            assert result.success is True
            assert result.data["total"] == 1
            assert "CPU" in result.data["runbooks"][0]["title"]

    @pytest.mark.asyncio
    async def test_search_by_tag(self, tmp_path: Path):
        with _mock_pro():
            tracker = CostTracker()
            gen = RunbookGenerator(tracker, runbook_dir=tmp_path)
            await gen.execute(title="Fix CPU spike", steps=["check top"], tags=["perf"])
            await gen.execute(title="Fix disk full", steps=["clean up"], tags=["capacity"])

            lib = RunbookLibrary(tracker, runbook_dir=tmp_path)
            result = await lib.execute(tag="capacity")

            assert result.success is True
            assert result.data["total"] == 1
            assert "disk" in result.data["runbooks"][0]["title"].lower()

    @pytest.mark.asyncio
    async def test_blocked_on_free_tier(self, tmp_path: Path):
        with _mock_free():
            tracker = CostTracker()
            tool = RunbookLibrary(tracker, runbook_dir=tmp_path)
            result = await tool.execute()

            assert result.success is False
            assert result.data["gated"] is True
