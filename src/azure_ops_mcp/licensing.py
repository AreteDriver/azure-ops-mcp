"""License validation for Azure Ops MCP Pro.

Validation pipeline:
1. Find key → env var or filesystem
2. Format + checksum → local validation (offline)
3. Fresh cache check → 24h TTL
4. Server validation → POST /v1/validate (5s timeout)
5. Server down → use expired cache + degraded flag
6. No cache → fail-open: grant Pro if checksum passed locally

Free tier: 9 Azure tools, MCP server, basic memory (50 incidents), static rules.
Pro tier:  Unlimited memory, self-improving rules, shift handoff, runbook gen, ROI calc.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import time
from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from azure_ops_mcp.machine_id import get_machine_id

logger = logging.getLogger(__name__)

# --- Constants ---

_KEY_PREFIX = "AOMC"
_KEY_SALT = "azure-ops-mcp-v1"
_KEY_PATTERN = re.compile(r"^AOMC-[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}$")

_ENV_LICENSE_KEY = "AZURE_OPS_MCP_LICENSE"
_ENV_LICENSE_SERVER = "AZURE_OPS_MCP_LICENSE_SERVER"
_DEFAULT_SERVER = "https://cmdf-license.fly.dev"

_LICENSE_LOCATIONS = [
    ".azure-ops-mcp-license",
    "~/.config/azure-ops-mcp/license",
    "~/.azure-ops-mcp-license",
]

_CACHE_DIR = Path("~/.azure-ops-mcp").expanduser()
_CACHE_FILE = _CACHE_DIR / "license_cache.json"
_CACHE_TTL_SECONDS = 86400  # 24 hours
_SERVER_TIMEOUT_SECONDS = 5

# --- Free tier limits ---

FREE_INCIDENT_LIMIT = 50
FREE_RULE_LIMIT = 5


# --- Tier definitions ---


class Tier(str, Enum):
    FREE = "free"
    PRO = "pro"


class TierDefinition(BaseModel):
    name: str
    features: set[str] = Field(default_factory=set)


TIER_DEFINITIONS: dict[Tier, TierDefinition] = {
    Tier.FREE: TierDefinition(
        name="Free",
        features={
            "azure_health_check",
            "azure_query_logs",
            "azure_cost_snapshot",
            "azure_diagnose",
            "azure_diff",
            "azure_security_posture",
            "azure_runbook_execute",
            "azure_correlate",
            "ops_cost_report",
            "basic_memory",
            "basic_rules",
        },
    ),
    Tier.PRO: TierDefinition(
        name="Pro",
        features={
            # All free features
            "azure_health_check",
            "azure_query_logs",
            "azure_cost_snapshot",
            "azure_diagnose",
            "azure_diff",
            "azure_security_posture",
            "azure_runbook_execute",
            "azure_correlate",
            "ops_cost_report",
            "basic_memory",
            "basic_rules",
            # Pro features
            "unlimited_memory",
            "self_improving_rules",
            "shift_handoff",
            "runbook_generation",
            "cross_incident_patterns",
            "roi_dashboard",
            "incident_cost_breakdown",
            "historical_trends",
        },
    ),
}


class LicenseInfo(BaseModel):
    tier: Tier = Tier.FREE
    license_key: str | None = None
    valid: bool = False
    email: str | None = None
    degraded: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


# --- Key validation ---


def _checksum(body: str) -> str:
    """Compute the 4-char checksum for a key body."""
    raw = f"{_KEY_SALT}:{body}"
    return hashlib.sha256(raw.encode()).hexdigest()[:4].upper()


def _validate_key_format(key: str) -> bool:
    """Check key matches AOMC-XXXX-XXXX-XXXX format with valid checksum."""
    if not _KEY_PATTERN.match(key):
        return False
    segments = key.split("-")
    body = f"{segments[1]}-{segments[2]}"
    expected = _checksum(body)
    return segments[3] == expected


# --- Key discovery ---


def _find_key() -> str | None:
    """Find license key from env var or filesystem."""
    # Env var takes precedence
    key = os.getenv(_ENV_LICENSE_KEY, "").strip()
    if key:
        return key

    # Search filesystem locations
    for location in _LICENSE_LOCATIONS:
        path = Path(location).expanduser()
        if path.exists():
            try:
                key = path.read_text().strip()
                if key:
                    return key
            except OSError:
                continue

    return None


# --- Cache ---


def _read_cache() -> dict | None:
    """Read cached validation result."""
    if not _CACHE_FILE.exists():
        return None
    try:
        data = json.loads(_CACHE_FILE.read_text())
        return data
    except (json.JSONDecodeError, OSError):
        return None


def _write_cache(data: dict) -> None:
    """Write validation result to cache with restrictive permissions."""
    try:
        _CACHE_DIR.mkdir(parents=True, exist_ok=True)
        _CACHE_FILE.write_text(json.dumps(data))
        _CACHE_FILE.chmod(0o600)
    except OSError as e:
        logger.debug("Failed to write license cache: %s", e)


def _cache_is_fresh(cache: dict) -> bool:
    """Check if cache is within TTL."""
    cached_at = cache.get("cached_at", 0)
    return (time.time() - cached_at) < _CACHE_TTL_SECONDS


# --- Server validation ---


def _validate_with_server(key: str) -> dict | None:
    """Validate key against license server. Returns response dict or None."""
    server = os.getenv(_ENV_LICENSE_SERVER, _DEFAULT_SERVER).rstrip("/")
    url = f"{server}/v1/validate"

    try:
        import httpx

        response = httpx.post(
            url,
            json={"license_key": key, "machine_id": get_machine_id()},
            timeout=_SERVER_TIMEOUT_SECONDS,
        )
        if response.status_code == 200:
            return response.json()
    except Exception as e:
        logger.debug("License server unreachable: %s", e)

    return None


# --- Main validation pipeline ---


def get_license_info() -> LicenseInfo:
    """Full validation pipeline: key → local → cache → server → fallback."""

    # 1. Find key
    key = _find_key()
    if not key:
        return LicenseInfo(tier=Tier.FREE)

    # 2. Local format + checksum validation
    if not _validate_key_format(key):
        logger.warning("Invalid license key format")
        return LicenseInfo(tier=Tier.FREE, license_key=key)

    # 3. Check fresh cache
    cache = _read_cache()
    if cache and cache.get("license_key") == key and _cache_is_fresh(cache):
        return LicenseInfo(
            tier=Tier.PRO if cache.get("valid") else Tier.FREE,
            license_key=key,
            valid=cache.get("valid", False),
            email=cache.get("email"),
            metadata=cache.get("metadata", {}),
        )

    # 4. Server validation
    server_result = _validate_with_server(key)
    if server_result is not None:
        cache_data = {
            "license_key": key,
            "valid": server_result.get("valid", False),
            "email": server_result.get("email"),
            "metadata": server_result.get("metadata", {}),
            "cached_at": time.time(),
        }
        _write_cache(cache_data)
        return LicenseInfo(
            tier=Tier.PRO if server_result.get("valid") else Tier.FREE,
            license_key=key,
            valid=server_result.get("valid", False),
            email=server_result.get("email"),
            metadata=server_result.get("metadata", {}),
        )

    # 5. Server unreachable — use expired cache if available
    if cache and cache.get("license_key") == key:
        return LicenseInfo(
            tier=Tier.PRO if cache.get("valid") else Tier.FREE,
            license_key=key,
            valid=cache.get("valid", False),
            email=cache.get("email"),
            degraded=True,
            metadata=cache.get("metadata", {}),
        )

    # 6. No cache, no server — fail-open: local checksum passed, grant Pro
    return LicenseInfo(
        tier=Tier.PRO,
        license_key=key,
        valid=True,
        degraded=True,
    )


# --- Feature checks ---


def has_feature(feature: str) -> bool:
    """Check if the current license tier includes a feature."""
    info = get_license_info()
    tier_config = TIER_DEFINITIONS[info.tier]
    return feature in tier_config.features


def is_pro() -> bool:
    """Check if the current license is Pro tier."""
    return get_license_info().tier == Tier.PRO
