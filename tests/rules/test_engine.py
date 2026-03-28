"""Tests for self-improving detection rules engine."""

from pathlib import Path
from unittest.mock import patch

import pytest

from azure_ops_mcp.licensing import LicenseInfo, Tier
from azure_ops_mcp.rules.engine import DetectionRule, RuleLimitError, RulesEngine

# All rules tests run as Pro to avoid limit gates
_mock_pro = patch(
    "azure_ops_mcp.licensing.get_license_info",
    return_value=LicenseInfo(tier=Tier.PRO, valid=True),
)


@pytest.fixture(autouse=True)
def _unlock_pro():
    with _mock_pro:
        yield


class TestDetectionRule:
    def test_evaluate_gt(self):
        rule = DetectionRule(
            rule_id="test", name="Test", description="", metric="cpu", operator="gt", threshold=90.0
        )
        assert rule.evaluate(95.0) is True
        assert rule.evaluate(85.0) is False

    def test_evaluate_lt(self):
        rule = DetectionRule(
            rule_id="test", name="Test", description="", metric="mem", operator="lt", threshold=500
        )
        assert rule.evaluate(400) is True
        assert rule.evaluate(600) is False

    def test_evaluate_disabled(self):
        rule = DetectionRule(
            rule_id="test",
            name="Test",
            description="",
            metric="cpu",
            operator="gt",
            threshold=90.0,
            enabled=False,
        )
        assert rule.evaluate(95.0) is False

    def test_precision_no_data(self):
        rule = DetectionRule(
            rule_id="test", name="Test", description="", metric="cpu", operator="gt", threshold=90
        )
        assert rule.precision == 0.5  # Neutral with no data

    def test_precision_all_real(self):
        rule = DetectionRule(
            rule_id="test",
            name="Test",
            description="",
            metric="cpu",
            operator="gt",
            threshold=90,
            true_positives=10,
            false_positives=0,
        )
        assert rule.precision == 1.0

    def test_record_outcome_updates_confidence(self):
        rule = DetectionRule(
            rule_id="test", name="Test", description="", metric="cpu", operator="gt", threshold=90
        )
        for _ in range(5):
            rule.record_outcome(was_real=True)
        assert rule.confidence == 1.0
        assert rule.times_fired == 5

    def test_auto_disable_noisy_rule(self):
        rule = DetectionRule(
            rule_id="test", name="Test", description="", metric="cpu", operator="gt", threshold=90
        )
        # Fire 10 times, all false positives
        for _ in range(10):
            rule.record_outcome(was_real=False)
        assert rule.enabled is False
        assert rule.precision == 0.0

    def test_to_dict(self):
        rule = DetectionRule(
            rule_id="test",
            name="Test Rule",
            description="A test",
            metric="cpu",
            operator="gt",
            threshold=90.0,
            tags=["perf"],
        )
        d = rule.to_dict()
        assert d["rule_id"] == "test"
        assert d["tags"] == ["perf"]
        assert "precision" in d


class TestRulesEngine:
    def test_add_and_evaluate(self, tmp_path: Path):
        engine = RulesEngine(data_dir=tmp_path)
        engine.add_rule(
            DetectionRule(
                rule_id="cpu-high",
                name="High CPU",
                description="",
                metric="cpu",
                operator="gt",
                threshold=90.0,
            )
        )
        fired = engine.evaluate_all({"cpu": 95.0})
        assert len(fired) == 1
        assert fired[0].rule_id == "cpu-high"

    def test_no_fire_below_threshold(self, tmp_path: Path):
        engine = RulesEngine(data_dir=tmp_path)
        engine.add_rule(
            DetectionRule(
                rule_id="cpu-high",
                name="High CPU",
                description="",
                metric="cpu",
                operator="gt",
                threshold=90.0,
            )
        )
        fired = engine.evaluate_all({"cpu": 50.0})
        assert len(fired) == 0

    def test_persistence(self, tmp_path: Path):
        engine1 = RulesEngine(data_dir=tmp_path)
        engine1.add_rule(
            DetectionRule(
                rule_id="test",
                name="Test",
                description="Persistent",
                metric="x",
                operator="gt",
                threshold=10,
            )
        )

        # Load from disk
        engine2 = RulesEngine(data_dir=tmp_path)
        assert len(engine2._rules) == 1
        assert engine2._rules["test"].description == "Persistent"

    def test_remove_rule(self, tmp_path: Path):
        engine = RulesEngine(data_dir=tmp_path)
        engine.add_rule(
            DetectionRule(
                rule_id="test", name="Test", description="", metric="x", operator="gt", threshold=10
            )
        )
        assert engine.remove_rule("test") is True
        assert engine.remove_rule("nonexistent") is False
        assert len(engine._rules) == 0

    def test_record_outcome(self, tmp_path: Path):
        engine = RulesEngine(data_dir=tmp_path)
        engine.add_rule(
            DetectionRule(
                rule_id="test", name="Test", description="", metric="x", operator="gt", threshold=10
            )
        )
        engine.record_outcome("test", was_real=True)
        assert engine._rules["test"].true_positives == 1

    def test_get_stats(self, tmp_path: Path):
        engine = RulesEngine(data_dir=tmp_path)
        for rule in RulesEngine.default_rules():
            engine.add_rule(rule)
        stats = engine.get_stats()
        assert stats["total_rules"] == 5
        assert stats["enabled_rules"] == 5

    def test_default_rules(self):
        rules = RulesEngine.default_rules()
        assert len(rules) >= 5
        rule_ids = [r.rule_id for r in rules]
        assert "cpu-high" in rule_ids
        assert "error-rate-high" in rule_ids


class TestRuleLimits:
    def test_free_tier_blocks_at_limit(self, tmp_path: Path):
        with patch(
            "azure_ops_mcp.licensing.get_license_info",
            return_value=LicenseInfo(tier=Tier.FREE),
        ):
            engine = RulesEngine(data_dir=tmp_path)
            # Add 5 rules (the limit)
            for i in range(5):
                engine.add_rule(
                    DetectionRule(
                        rule_id=f"rule-{i}",
                        name=f"Rule {i}",
                        description="",
                        metric="x",
                        operator="gt",
                        threshold=10,
                    )
                )
            # 6th should fail
            with pytest.raises(RuleLimitError, match="Free tier"):
                engine.add_rule(
                    DetectionRule(
                        rule_id="rule-6",
                        name="Rule 6",
                        description="",
                        metric="x",
                        operator="gt",
                        threshold=10,
                    )
                )

    def test_free_tier_record_outcome_noop(self, tmp_path: Path):
        """On free tier, record_outcome silently does nothing (no self-improvement)."""
        with patch(
            "azure_ops_mcp.licensing.get_license_info",
            return_value=LicenseInfo(tier=Tier.FREE),
        ):
            engine = RulesEngine(data_dir=tmp_path)
            engine.add_rule(
                DetectionRule(
                    rule_id="test",
                    name="Test",
                    description="",
                    metric="x",
                    operator="gt",
                    threshold=10,
                )
            )
            engine.record_outcome("test", was_real=True)
            # Should NOT have updated since free tier
            assert engine._rules["test"].true_positives == 0
