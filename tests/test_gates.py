"""Tests for feature gates."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from azure_ops_mcp.gates import (
    check_memory_limit,
    check_rule_limit,
    get_upgrade_message,
    require_pro,
    require_pro_async,
)
from azure_ops_mcp.licensing import LicenseInfo, Tier


def _mock_free():
    return patch(
        "azure_ops_mcp.licensing.get_license_info",
        return_value=LicenseInfo(tier=Tier.FREE),
    )


def _mock_pro():
    return patch(
        "azure_ops_mcp.licensing.get_license_info",
        return_value=LicenseInfo(tier=Tier.PRO, valid=True),
    )


class TestRequirePro:
    def test_blocks_free_tier(self):
        @require_pro("unlimited_memory")
        def premium_func():
            return "premium result"

        with _mock_free():
            result = premium_func()
            assert result["gated"] is True
            assert "unlimited_memory" in result["feature"]

    def test_allows_pro_tier(self):
        @require_pro("unlimited_memory")
        def premium_func():
            return "premium result"

        with _mock_pro():
            result = premium_func()
            assert result == "premium result"


class TestRequireProAsync:
    @pytest.mark.asyncio
    async def test_blocks_free_tier(self):
        @require_pro_async("shift_handoff")
        async def premium_func():
            return "premium result"

        with _mock_free():
            result = await premium_func()
            assert result.success is False
            assert result.data["gated"] is True

    @pytest.mark.asyncio
    async def test_allows_pro_tier(self):
        @require_pro_async("shift_handoff")
        async def premium_func():
            return "premium result"

        with _mock_pro():
            result = await premium_func()
            assert result == "premium result"


class TestMemoryLimit:
    def test_free_under_limit(self):
        with _mock_free():
            assert check_memory_limit(10) is True

    def test_free_at_limit(self):
        with _mock_free():
            assert check_memory_limit(50) is False

    def test_pro_unlimited(self):
        with _mock_pro():
            assert check_memory_limit(10000) is True


class TestRuleLimit:
    def test_free_under_limit(self):
        with _mock_free():
            assert check_rule_limit(3) is True

    def test_free_at_limit(self):
        with _mock_free():
            assert check_rule_limit(5) is False

    def test_pro_unlimited(self):
        with _mock_pro():
            assert check_rule_limit(100) is True


class TestUpgradeMessages:
    def test_known_feature(self):
        msg = get_upgrade_message("unlimited_memory")
        assert "Pro" in msg
        assert "50" in msg  # Includes limit

    def test_unknown_feature(self):
        msg = get_upgrade_message("nonexistent_feature")
        assert "Pro" in msg
