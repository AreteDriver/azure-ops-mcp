"""Feature gates for Pro tier functionality."""

from __future__ import annotations

import functools
import logging
from collections.abc import Callable
from typing import Any, TypeVar

from azure_ops_mcp.licensing import FREE_INCIDENT_LIMIT, FREE_RULE_LIMIT, has_feature, is_pro

logger = logging.getLogger(__name__)

F = TypeVar("F", bound=Callable[..., Any])

# --- Upgrade messages ---

_UPGRADE_MESSAGES: dict[str, str] = {
    "unlimited_memory": (
        "Incident memory is limited to {limit} incidents on Free tier. "
        "Upgrade to Pro for unlimited memory with advanced correlation."
    ),
    "self_improving_rules": (
        "Self-improving detection rules require Pro tier. Free tier includes {limit} static rules."
    ),
    "shift_handoff": (
        "Shift handoff intelligence is a Pro feature. "
        "Generate living situation reports for seamless shift transitions."
    ),
    "runbook_generation": (
        "Automatic runbook generation from resolved incidents requires Pro. "
        "Turn manual fixes into automated playbooks."
    ),
    "cross_incident_patterns": (
        "Cross-incident pattern detection requires Pro. "
        "Discover hidden correlations across months of incident data."
    ),
    "roi_dashboard": (
        "ROI dashboard requires Pro. Track agent cost vs. savings and MTTR reduction over time."
    ),
    "incident_cost_breakdown": (
        "Per-incident cost breakdown requires Pro. Free tier shows session-level costs only."
    ),
    "historical_trends": (
        "Historical trend analysis requires Pro. "
        "Track cost, incident, and performance patterns over time."
    ),
}


def get_upgrade_message(feature: str) -> str:
    """Get a user-friendly upgrade message for a gated feature."""
    msg = _UPGRADE_MESSAGES.get(feature, f"'{feature}' requires Pro tier.")
    return msg.format(limit=FREE_INCIDENT_LIMIT, rule_limit=FREE_RULE_LIMIT)


def require_pro(feature: str) -> Callable[[F], F]:
    """Decorator that gates a function behind Pro tier.

    If the user does not have Pro, logs a warning and returns a
    ToolResult-compatible dict with the upgrade message.
    """

    def decorator(func: F) -> F:
        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            if not has_feature(feature):
                msg = get_upgrade_message(feature)
                logger.info("Pro gate: %s blocked (%s)", feature, func.__name__)
                return {"gated": True, "feature": feature, "message": msg}
            return func(*args, **kwargs)

        return wrapper  # type: ignore[return-value]

    return decorator


def require_pro_async(feature: str) -> Callable[[F], F]:
    """Async version of require_pro for tool execute methods."""

    def decorator(func: F) -> F:
        @functools.wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            if not has_feature(feature):
                from azure_ops_mcp.tools.base import ToolResult

                msg = get_upgrade_message(feature)
                logger.info("Pro gate: %s blocked (%s)", feature, func.__name__)
                return ToolResult(
                    success=False,
                    error=msg,
                    data={"gated": True, "feature": feature},
                )
            return await func(*args, **kwargs)

        return wrapper  # type: ignore[return-value]

    return decorator


# --- Limit enforcement ---


def check_memory_limit(current_count: int) -> bool:
    """Check if memory storage is within tier limits.

    Returns True if storage is allowed, False if at limit.
    """
    if is_pro():
        return True
    return current_count < FREE_INCIDENT_LIMIT


def check_rule_limit(current_count: int) -> bool:
    """Check if rule creation is within tier limits.

    Returns True if creation is allowed, False if at limit.
    """
    if is_pro():
        return True
    return current_count < FREE_RULE_LIMIT


def get_tier_status() -> dict:
    """Get current tier status for display."""
    from azure_ops_mcp.licensing import TIER_DEFINITIONS, get_license_info

    info = get_license_info()
    config = TIER_DEFINITIONS[info.tier]

    return {
        "tier": info.tier.value,
        "tier_name": config.name,
        "valid": info.valid,
        "degraded": info.degraded,
        "email": info.email,
        "features": sorted(config.features),
        "limits": {
            "incidents": "unlimited" if is_pro() else FREE_INCIDENT_LIMIT,
            "rules": "unlimited" if is_pro() else FREE_RULE_LIMIT,
        },
    }
