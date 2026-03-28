"""Persistent incident memory backed by ChromaDB."""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import chromadb
from chromadb.config import Settings


class MemoryLimitError(Exception):
    """Raised when free tier memory limit is reached."""


@dataclass
class IncidentRecord:
    """A single incident with full context."""

    incident_id: str = field(default_factory=lambda: str(uuid.uuid4())[:12])
    summary: str = ""
    symptoms: list[str] = field(default_factory=list)
    root_cause: str = ""
    resolution: str = ""
    resolution_steps: list[str] = field(default_factory=list)
    affected_resources: list[str] = field(default_factory=list)
    alerts_involved: list[str] = field(default_factory=list)
    was_noise: bool = False
    cost_usd: float = 0.0
    time_to_resolve_seconds: float = 0.0
    timestamp: float = field(default_factory=time.time)
    tags: list[str] = field(default_factory=list)

    def to_document(self) -> str:
        """Serialize to a searchable text document."""
        parts = [
            f"Incident: {self.summary}",
            f"Symptoms: {', '.join(self.symptoms)}",
            f"Root cause: {self.root_cause}",
            f"Resolution: {self.resolution}",
            f"Resources: {', '.join(self.affected_resources)}",
            f"Alerts: {', '.join(self.alerts_involved)}",
        ]
        return "\n".join(parts)

    def to_metadata(self) -> dict:
        return {
            "incident_id": self.incident_id,
            "summary": self.summary,
            "root_cause": self.root_cause,
            "was_noise": self.was_noise,
            "cost_usd": self.cost_usd,
            "time_to_resolve": self.time_to_resolve_seconds,
            "timestamp": self.timestamp,
            "tags": json.dumps(self.tags),
            "affected_resources": json.dumps(self.affected_resources),
        }


class IncidentMemory:
    """ChromaDB-backed incident memory with similarity search."""

    def __init__(self, data_dir: Path | None = None, collection_name: str = "incidents") -> None:
        self._data_dir = data_dir or Path.home() / ".azure-ops-mcp"
        self._data_dir.mkdir(parents=True, exist_ok=True)

        self._client = chromadb.PersistentClient(
            path=str(self._data_dir / "chromadb"),
            settings=Settings(anonymized_telemetry=False),
        )
        self._collection = self._client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def store(self, record: IncidentRecord) -> str:
        from azure_ops_mcp.gates import check_memory_limit

        if not check_memory_limit(self.count()):
            from azure_ops_mcp.licensing import FREE_INCIDENT_LIMIT

            raise MemoryLimitError(
                f"Free tier limited to {FREE_INCIDENT_LIMIT} incidents. "
                f"Upgrade to Pro for unlimited memory."
            )

        self._collection.upsert(
            ids=[record.incident_id],
            documents=[record.to_document()],
            metadatas=[record.to_metadata()],
        )
        return record.incident_id

    def recall_similar(
        self, query: str, n_results: int = 5, threshold: float = 0.75
    ) -> list[tuple[IncidentRecord, float]]:
        if self._collection.count() == 0:
            return []

        results = self._collection.query(
            query_texts=[query],
            n_results=min(n_results, self._collection.count()),
            include=["metadatas", "distances", "documents"],
        )

        matches = []
        for i, distance in enumerate(results["distances"][0]):
            similarity = 1.0 - distance  # cosine distance → similarity
            if similarity < threshold:
                continue

            meta = results["metadatas"][0][i]
            record = IncidentRecord(
                incident_id=meta.get("incident_id", ""),
                summary=meta.get("summary", ""),
                root_cause=meta.get("root_cause", ""),
                was_noise=meta.get("was_noise", False),
                cost_usd=meta.get("cost_usd", 0.0),
                time_to_resolve_seconds=meta.get("time_to_resolve", 0.0),
                timestamp=meta.get("timestamp", 0.0),
                tags=json.loads(meta.get("tags", "[]")),
                affected_resources=json.loads(meta.get("affected_resources", "[]")),
            )
            matches.append((record, similarity))

        return sorted(matches, key=lambda x: x[1], reverse=True)

    def mark_noise(self, incident_id: str) -> None:
        self._collection.update(
            ids=[incident_id],
            metadatas=[{"was_noise": True}],
        )

    def count(self) -> int:
        return self._collection.count()

    def get_stats(self) -> dict:
        count = self.count()
        if count == 0:
            return {"total_incidents": 0, "noise_incidents": 0, "noise_rate": 0.0}

        all_records = self._collection.get(include=["metadatas"])
        noise_count = sum(1 for m in all_records["metadatas"] if m.get("was_noise", False))

        return {
            "total_incidents": count,
            "noise_incidents": noise_count,
            "noise_rate": round(noise_count / count, 3) if count > 0 else 0.0,
        }
