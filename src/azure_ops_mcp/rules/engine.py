"""Self-improving detection rules — learns from incident outcomes."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path


class RuleLimitError(Exception):
    """Raised when free tier rule limit is reached."""


@dataclass
class RuleOutcome:
    """Tracks whether a rule firing led to a real incident or was noise."""

    rule_id: str
    fired_at: float = field(default_factory=time.time)
    was_real_incident: bool | None = None  # None = unresolved
    resolved_at: float | None = None


@dataclass
class DetectionRule:
    """A detection rule with self-tuning confidence."""

    rule_id: str
    name: str
    description: str
    metric: str  # e.g., "CPU", "MemoryPercent", "ErrorRate"
    operator: str  # "gt", "lt", "eq"
    threshold: float
    window_minutes: int = 5
    confidence: float = 0.5  # Starts neutral, adjusts based on outcomes
    enabled: bool = True
    tags: list[str] = field(default_factory=list)

    # Tracking
    times_fired: int = 0
    true_positives: int = 0
    false_positives: int = 0

    @property
    def precision(self) -> float:
        total = self.true_positives + self.false_positives
        if total == 0:
            return 0.5  # No data yet
        return self.true_positives / total

    def evaluate(self, value: float) -> bool:
        if not self.enabled:
            return False
        ops = {"gt": lambda a, b: a > b, "lt": lambda a, b: a < b, "eq": lambda a, b: a == b}
        op = ops.get(self.operator, lambda a, b: False)
        return op(value, self.threshold)

    def record_outcome(self, was_real: bool) -> None:
        self.times_fired += 1
        if was_real:
            self.true_positives += 1
        else:
            self.false_positives += 1

        # Update confidence based on rolling precision
        self.confidence = self.precision

        # Auto-disable rules that are consistently noise
        if self.times_fired >= 10 and self.precision < 0.2:
            self.enabled = False

    def to_dict(self) -> dict:
        return {
            "rule_id": self.rule_id,
            "name": self.name,
            "description": self.description,
            "metric": self.metric,
            "operator": self.operator,
            "threshold": self.threshold,
            "window_minutes": self.window_minutes,
            "confidence": round(self.confidence, 3),
            "enabled": self.enabled,
            "tags": self.tags,
            "times_fired": self.times_fired,
            "true_positives": self.true_positives,
            "false_positives": self.false_positives,
            "precision": round(self.precision, 3),
        }


class RulesEngine:
    """Self-improving detection rules engine with persistence."""

    def __init__(self, data_dir: Path | None = None) -> None:
        self._data_dir = data_dir or Path.home() / ".azure-ops-mcp"
        self._rules_file = self._data_dir / "rules.json"
        self._rules: dict[str, DetectionRule] = {}
        self._load()

    def _load(self) -> None:
        if self._rules_file.exists():
            data = json.loads(self._rules_file.read_text())
            for rd in data:
                rd.pop("precision", None)  # Computed property, not a constructor arg
                rule = DetectionRule(**rd)
                self._rules[rule.rule_id] = rule

    def _save(self) -> None:
        self._data_dir.mkdir(parents=True, exist_ok=True)
        data = [r.to_dict() for r in self._rules.values()]
        self._rules_file.write_text(json.dumps(data, indent=2))

    def add_rule(self, rule: DetectionRule) -> None:
        from azure_ops_mcp.gates import check_rule_limit

        if not check_rule_limit(len(self._rules)):
            from azure_ops_mcp.licensing import FREE_RULE_LIMIT

            raise RuleLimitError(
                f"Free tier limited to {FREE_RULE_LIMIT} rules. "
                f"Upgrade to Pro for unlimited self-improving rules."
            )
        self._rules[rule.rule_id] = rule
        self._save()

    def remove_rule(self, rule_id: str) -> bool:
        if rule_id in self._rules:
            del self._rules[rule_id]
            self._save()
            return True
        return False

    def evaluate_all(self, metrics: dict[str, float]) -> list[DetectionRule]:
        """Evaluate all rules against current metrics. Return fired rules."""
        fired = []
        for rule in self._rules.values():
            if rule.metric in metrics and rule.evaluate(metrics[rule.metric]):
                fired.append(rule)
        return fired

    def record_outcome(self, rule_id: str, was_real: bool) -> None:  # noqa: FBT001
        from azure_ops_mcp.licensing import has_feature

        if not has_feature("self_improving_rules"):
            return  # Silently skip on free tier — rules stay static
        if rule_id in self._rules:
            self._rules[rule_id].record_outcome(was_real)
            self._save()

    def get_stats(self) -> dict:
        rules = list(self._rules.values())
        return {
            "total_rules": len(rules),
            "enabled_rules": sum(1 for r in rules if r.enabled),
            "auto_disabled": sum(1 for r in rules if not r.enabled),
            "avg_confidence": (
                round(sum(r.confidence for r in rules) / len(rules), 3) if rules else 0.0
            ),
            "rules": [r.to_dict() for r in rules],
        }

    @staticmethod
    def default_rules() -> list[DetectionRule]:
        """Sensible defaults for Azure monitoring."""
        return [
            DetectionRule(
                rule_id="cpu-high",
                name="High CPU",
                description="CPU utilization above 90%",
                metric="Percentage CPU",
                operator="gt",
                threshold=90.0,
                window_minutes=5,
                tags=["performance"],
            ),
            DetectionRule(
                rule_id="memory-high",
                name="High Memory",
                description="Memory utilization above 85%",
                metric="Available Memory Bytes",
                operator="lt",
                threshold=500_000_000,  # 500MB remaining
                window_minutes=5,
                tags=["performance"],
            ),
            DetectionRule(
                rule_id="error-rate-high",
                name="High Error Rate",
                description="HTTP 5xx error rate above 5%",
                metric="Http5xx",
                operator="gt",
                threshold=5.0,
                window_minutes=5,
                tags=["availability"],
            ),
            DetectionRule(
                rule_id="response-time-slow",
                name="Slow Response Time",
                description="Average response time above 5 seconds",
                metric="AverageResponseTime",
                operator="gt",
                threshold=5000.0,
                window_minutes=5,
                tags=["performance"],
            ),
            DetectionRule(
                rule_id="disk-full",
                name="Disk Nearly Full",
                description="Disk usage above 90%",
                metric="Disk Used Percentage",
                operator="gt",
                threshold=90.0,
                window_minutes=15,
                tags=["capacity"],
            ),
        ]
