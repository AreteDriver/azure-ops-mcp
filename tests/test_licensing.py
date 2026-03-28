"""Tests for license validation."""

from __future__ import annotations

import hashlib
import time
from pathlib import Path
from unittest.mock import patch

from azure_ops_mcp.licensing import (
    _KEY_SALT,
    FREE_INCIDENT_LIMIT,
    FREE_RULE_LIMIT,
    LicenseInfo,
    Tier,
    _checksum,
    _validate_key_format,
    get_license_info,
    has_feature,
    is_pro,
)


def _make_valid_key(seg1: str = "ABCD", seg2: str = "EF01") -> str:
    """Generate a valid AOMC- license key."""
    body = f"{seg1}-{seg2}"
    check = _checksum(body)
    return f"AOMC-{seg1}-{seg2}-{check}"


class TestChecksum:
    def test_deterministic(self):
        assert _checksum("ABCD-EF01") == _checksum("ABCD-EF01")

    def test_four_chars(self):
        result = _checksum("ABCD-EF01")
        assert len(result) == 4
        assert result == result.upper()

    def test_uses_salt(self):
        raw = f"{_KEY_SALT}:ABCD-EF01"
        expected = hashlib.sha256(raw.encode()).hexdigest()[:4].upper()
        assert _checksum("ABCD-EF01") == expected


class TestKeyFormatValidation:
    def test_valid_key(self):
        key = _make_valid_key()
        assert _validate_key_format(key) is True

    def test_invalid_prefix(self):
        key = _make_valid_key().replace("AOMC", "XXXX")
        assert _validate_key_format(key) is False

    def test_bad_checksum(self):
        key = _make_valid_key()
        # Corrupt last segment
        key = key[:-4] + "ZZZZ"
        assert _validate_key_format(key) is False

    def test_wrong_format(self):
        assert _validate_key_format("not-a-key") is False
        assert _validate_key_format("") is False
        assert _validate_key_format("AOMC-AB-CD-EF") is False

    def test_lowercase_rejected(self):
        key = _make_valid_key().lower()
        assert _validate_key_format(key) is False


class TestGetLicenseInfo:
    def test_no_key_returns_free(self):
        with patch.dict("os.environ", {}, clear=True):
            with patch("azure_ops_mcp.licensing._find_key", return_value=None):
                info = get_license_info()
                assert info.tier == Tier.FREE
                assert info.valid is False

    def test_invalid_key_returns_free(self):
        with patch("azure_ops_mcp.licensing._find_key", return_value="AOMC-AAAA-BBBB-ZZZZ"):
            info = get_license_info()
            assert info.tier == Tier.FREE

    def test_valid_key_fresh_cache(self, tmp_path: Path):
        key = _make_valid_key()
        cache_data = {
            "license_key": key,
            "valid": True,
            "email": "test@example.com",
            "metadata": {},
            "cached_at": time.time(),
        }

        with (
            patch("azure_ops_mcp.licensing._find_key", return_value=key),
            patch("azure_ops_mcp.licensing._read_cache", return_value=cache_data),
            patch("azure_ops_mcp.licensing._cache_is_fresh", return_value=True),
        ):
            info = get_license_info()
            assert info.tier == Tier.PRO
            assert info.valid is True
            assert info.email == "test@example.com"

    def test_valid_key_server_validates(self):
        key = _make_valid_key()
        server_response = {"valid": True, "email": "pro@example.com", "metadata": {}}

        with (
            patch("azure_ops_mcp.licensing._find_key", return_value=key),
            patch("azure_ops_mcp.licensing._read_cache", return_value=None),
            patch(
                "azure_ops_mcp.licensing._validate_with_server",
                return_value=server_response,
            ),
            patch("azure_ops_mcp.licensing._write_cache"),
        ):
            info = get_license_info()
            assert info.tier == Tier.PRO
            assert info.valid is True

    def test_valid_key_server_down_expired_cache(self):
        key = _make_valid_key()
        old_cache = {
            "license_key": key,
            "valid": True,
            "email": "cached@example.com",
            "metadata": {},
            "cached_at": time.time() - 100000,  # Expired
        }

        with (
            patch("azure_ops_mcp.licensing._find_key", return_value=key),
            patch("azure_ops_mcp.licensing._read_cache", return_value=old_cache),
            patch("azure_ops_mcp.licensing._cache_is_fresh", return_value=False),
            patch("azure_ops_mcp.licensing._validate_with_server", return_value=None),
        ):
            info = get_license_info()
            assert info.tier == Tier.PRO
            assert info.degraded is True

    def test_valid_key_no_server_no_cache_failopen(self):
        key = _make_valid_key()

        with (
            patch("azure_ops_mcp.licensing._find_key", return_value=key),
            patch("azure_ops_mcp.licensing._read_cache", return_value=None),
            patch("azure_ops_mcp.licensing._validate_with_server", return_value=None),
        ):
            info = get_license_info()
            assert info.tier == Tier.PRO
            assert info.degraded is True


class TestFeatureChecks:
    def test_free_has_basic_tools(self):
        with patch(
            "azure_ops_mcp.licensing.get_license_info",
            return_value=LicenseInfo(tier=Tier.FREE),
        ):
            assert has_feature("azure_health_check") is True
            assert has_feature("azure_diagnose") is True
            assert has_feature("basic_memory") is True

    def test_free_lacks_pro_features(self):
        with patch(
            "azure_ops_mcp.licensing.get_license_info",
            return_value=LicenseInfo(tier=Tier.FREE),
        ):
            assert has_feature("unlimited_memory") is False
            assert has_feature("self_improving_rules") is False
            assert has_feature("shift_handoff") is False
            assert has_feature("runbook_generation") is False

    def test_pro_has_all_features(self):
        with patch(
            "azure_ops_mcp.licensing.get_license_info",
            return_value=LicenseInfo(tier=Tier.PRO, valid=True),
        ):
            assert has_feature("unlimited_memory") is True
            assert has_feature("self_improving_rules") is True
            assert has_feature("shift_handoff") is True
            assert has_feature("azure_health_check") is True

    def test_is_pro(self):
        with patch(
            "azure_ops_mcp.licensing.get_license_info",
            return_value=LicenseInfo(tier=Tier.PRO, valid=True),
        ):
            assert is_pro() is True

    def test_is_not_pro(self):
        with patch(
            "azure_ops_mcp.licensing.get_license_info",
            return_value=LicenseInfo(tier=Tier.FREE),
        ):
            assert is_pro() is False


class TestLimits:
    def test_free_limits_defined(self):
        assert FREE_INCIDENT_LIMIT == 50
        assert FREE_RULE_LIMIT == 5
