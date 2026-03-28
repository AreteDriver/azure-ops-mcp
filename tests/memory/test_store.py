"""Tests for incident memory store."""

from pathlib import Path
from unittest.mock import patch

import pytest

from azure_ops_mcp.licensing import LicenseInfo, Tier
from azure_ops_mcp.memory.store import IncidentMemory, IncidentRecord, MemoryLimitError

# All memory tests run as Pro to avoid limit gates
_mock_pro = patch(
    "azure_ops_mcp.licensing.get_license_info",
    return_value=LicenseInfo(tier=Tier.PRO, valid=True),
)


@pytest.fixture(autouse=True)
def _unlock_pro():
    with _mock_pro:
        yield


class TestIncidentRecord:
    def test_to_document(self):
        record = IncidentRecord(
            summary="API latency spike",
            symptoms=["slow responses", "timeout errors"],
            root_cause="Connection pool exhaustion",
            resolution="Increased pool size from 10 to 50",
            affected_resources=["app-service-prod"],
        )
        doc = record.to_document()
        assert "API latency spike" in doc
        assert "slow responses" in doc
        assert "Connection pool exhaustion" in doc

    def test_to_metadata(self):
        record = IncidentRecord(
            incident_id="test-123",
            summary="Test incident",
            root_cause="test",
            tags=["performance"],
            affected_resources=["res-1"],
        )
        meta = record.to_metadata()
        assert meta["incident_id"] == "test-123"
        assert meta["summary"] == "Test incident"
        assert '"performance"' in meta["tags"]

    def test_default_id(self):
        record = IncidentRecord(summary="Test")
        assert len(record.incident_id) == 12


class TestIncidentMemory:
    def test_store_and_count(self, tmp_path: Path):
        memory = IncidentMemory(data_dir=tmp_path)
        record = IncidentRecord(summary="Test incident", root_cause="test cause")
        memory.store(record)
        assert memory.count() == 1

    def test_recall_similar(self, tmp_path: Path):
        memory = IncidentMemory(data_dir=tmp_path)

        # Store a few incidents
        memory.store(
            IncidentRecord(
                summary="CPU spike on app-service-prod",
                symptoms=["high CPU", "slow responses"],
                root_cause="Runaway background job",
                resolution="Killed stuck process, added timeout",
                affected_resources=["app-service-prod"],
            )
        )
        memory.store(
            IncidentRecord(
                summary="Database connection timeout",
                symptoms=["connection refused", "500 errors"],
                root_cause="Connection pool exhaustion",
                resolution="Increased pool size",
                affected_resources=["sql-db-prod"],
            )
        )

        # Query for similar
        matches = memory.recall_similar("CPU is very high and responses are slow", threshold=0.3)
        assert len(matches) > 0
        # The CPU spike incident should be the best match
        best_match, score = matches[0]
        assert "CPU" in best_match.summary or "cpu" in best_match.summary.lower()

    def test_recall_empty_memory(self, tmp_path: Path):
        memory = IncidentMemory(data_dir=tmp_path)
        matches = memory.recall_similar("anything")
        assert matches == []

    def test_mark_noise(self, tmp_path: Path):
        memory = IncidentMemory(data_dir=tmp_path)
        record = IncidentRecord(summary="False alarm")
        memory.store(record)
        memory.mark_noise(record.incident_id)

        stats = memory.get_stats()
        assert stats["noise_incidents"] == 1

    def test_get_stats(self, tmp_path: Path):
        memory = IncidentMemory(data_dir=tmp_path)
        memory.store(IncidentRecord(summary="Real incident"))
        memory.store(IncidentRecord(summary="Noise"))

        stats = memory.get_stats()
        assert stats["total_incidents"] == 2

    def test_upsert_updates(self, tmp_path: Path):
        memory = IncidentMemory(data_dir=tmp_path)
        record = IncidentRecord(incident_id="same-id", summary="Version 1")
        memory.store(record)

        record.summary = "Version 2"
        record.root_cause = "Updated cause"
        memory.store(record)

        assert memory.count() == 1  # Still 1, not 2


class TestMemoryLimits:
    def test_free_tier_blocks_at_limit(self, tmp_path: Path):
        with patch(
            "azure_ops_mcp.licensing.get_license_info",
            return_value=LicenseInfo(tier=Tier.FREE),
        ):
            memory = IncidentMemory(data_dir=tmp_path)
            # Store up to the limit (mock count to be at limit)
            with patch.object(memory, "count", return_value=50):
                with pytest.raises(MemoryLimitError, match="Free tier"):
                    memory.store(IncidentRecord(summary="One too many"))
