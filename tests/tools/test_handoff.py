"""Tests for shift handoff tool."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from azure_ops_mcp.cost.tracker import CostTracker
from azure_ops_mcp.licensing import LicenseInfo, Tier
from azure_ops_mcp.memory.store import IncidentMemory, IncidentRecord
from azure_ops_mcp.tools.handoff import GetLastHandoff, ShiftHandoff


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


class TestShiftHandoff:
    @pytest.mark.asyncio
    async def test_generates_handoff(self, tmp_path: Path):
        with _mock_pro():
            tracker = CostTracker()
            memory = IncidentMemory(data_dir=tmp_path / "memory")
            handoff_dir = tmp_path / "handoffs"

            tool = ShiftHandoff(tracker, memory, handoff_dir=handoff_dir)
            result = await tool.execute(
                outgoing_notes="Database migration running, watch for locks",
                watch_items=["sql-db-prod CPU", "app-service response time"],
                pending_actions=["Check migration status at 3 AM"],
            )

            assert result.success is True
            assert result.data["outgoing_notes"] == "Database migration running, watch for locks"
            assert len(result.data["watch_items"]) == 2
            assert len(result.data["pending_actions"]) == 1
            assert "saved_to" in result.data

            # Verify file was written
            saved = Path(result.data["saved_to"])
            assert saved.exists()
            data = json.loads(saved.read_text())
            assert data["outgoing_notes"] == "Database migration running, watch for locks"

    @pytest.mark.asyncio
    async def test_includes_recent_incidents(self, tmp_path: Path):
        with _mock_pro():
            tracker = CostTracker()
            memory = IncidentMemory(data_dir=tmp_path / "memory")
            memory.store(
                IncidentRecord(
                    summary="CPU spike on app-service",
                    root_cause="Runaway process",
                    resolution="Killed PID 12345",
                )
            )

            tool = ShiftHandoff(tracker, memory, handoff_dir=tmp_path / "handoffs")
            result = await tool.execute(outgoing_notes="Quiet shift")

            assert result.success is True
            assert len(result.data["recent_incidents"]) > 0

    @pytest.mark.asyncio
    async def test_blocked_on_free_tier(self, tmp_path: Path):
        with _mock_free():
            tracker = CostTracker()
            memory = IncidentMemory(data_dir=tmp_path / "memory")

            tool = ShiftHandoff(tracker, memory, handoff_dir=tmp_path / "handoffs")
            result = await tool.execute(outgoing_notes="test")

            assert result.success is False
            assert result.data["gated"] is True


class TestGetLastHandoff:
    @pytest.mark.asyncio
    async def test_no_handoffs(self, tmp_path: Path):
        with _mock_pro():
            tracker = CostTracker()
            tool = GetLastHandoff(tracker, handoff_dir=tmp_path / "empty")
            result = await tool.execute()

            assert result.success is True
            assert "No handoff" in result.data["message"]

    @pytest.mark.asyncio
    async def test_retrieves_latest(self, tmp_path: Path):
        with _mock_pro():
            # Create a handoff file manually
            handoff_dir = tmp_path / "handoffs"
            handoff_dir.mkdir()
            handoff_data = {
                "generated_at": "2026-03-28T00:00:00Z",
                "outgoing_notes": "All clear",
                "watch_items": [],
            }
            (handoff_dir / "handoff-1000000.json").write_text(json.dumps(handoff_data))

            tracker = CostTracker()
            tool = GetLastHandoff(tracker, handoff_dir=handoff_dir)
            result = await tool.execute()

            assert result.success is True
            assert result.data["handoff"]["outgoing_notes"] == "All clear"

    @pytest.mark.asyncio
    async def test_blocked_on_free_tier(self, tmp_path: Path):
        with _mock_free():
            tracker = CostTracker()
            tool = GetLastHandoff(tracker, handoff_dir=tmp_path)
            result = await tool.execute()

            assert result.success is False
            assert result.data["gated"] is True
