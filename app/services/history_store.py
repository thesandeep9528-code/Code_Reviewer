"""Lightweight JSON-backed review history store."""

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


class ReviewHistorySummary(BaseModel):
    """Compact summary entry for listing saved reviews."""

    review_id: str
    created_at: str
    review_type: str
    target: str
    language: str = "python"
    quality_score: int | None = None
    total_findings: int = 0
    critical_issues: int = 0


class ReviewHistoryEntry(ReviewHistorySummary):
    """Full persisted review record including the complete API report."""

    report: dict[str, Any] = Field(default_factory=dict)


class ReviewHistoryStore:
    """Persists and retrieves completed review reports in a JSON file."""

    def __init__(self, file_path: str | Path) -> None:
        self._path = Path(file_path)

    def save(
        self,
        *,
        review_type: str,
        target: str,
        quality_score: int | None,
        total_findings: int,
        report: dict[str, Any],
        language: str = "python",
        critical_issues: int | None = None,
    ) -> ReviewHistorySummary:
        """Append a review report and return its summary."""
        entries = self._load_all()
        resolved_critical = (
            critical_issues
            if critical_issues is not None
            else self._count_critical(report)
        )
        entry = ReviewHistoryEntry(
            review_id=uuid4().hex[:12],
            created_at=datetime.now(timezone.utc).isoformat(),
            review_type=review_type,
            target=target,
            language=language,
            quality_score=quality_score,
            total_findings=total_findings,
            critical_issues=resolved_critical,
            report=report,
        )
        entries.insert(0, entry.model_dump())
        # Keep most recent 100 entries
        entries = entries[:100]
        self._write_all(entries)
        return ReviewHistorySummary(**entry.model_dump(exclude={"report"}))

    def list_summaries(self) -> list[ReviewHistorySummary]:
        """Return saved review summaries ordered newest-first."""
        return [
            ReviewHistorySummary(
                review_id=item["review_id"],
                created_at=item["created_at"],
                review_type=item["review_type"],
                target=item["target"],
                language=item.get("language", "python"),
                quality_score=item.get("quality_score"),
                total_findings=item.get("total_findings", 0),
                critical_issues=item.get("critical_issues", 0),
            )
            for item in self._load_all()
        ]

    @staticmethod
    def _count_critical(report: dict[str, Any]) -> int:
        if "severity_distribution" in report and isinstance(
            report["severity_distribution"], dict
        ):
            return int(report["severity_distribution"].get("Critical", 0) or 0)
        findings = (
            report.get("findings")
            or report.get("issues")
            or (
                (report.get("confirmed_issues") or [])
                + (report.get("possible_improvements") or [])
            )
        )
        if not isinstance(findings, list):
            return 0
        return sum(
            1
            for f in findings
            if isinstance(f, dict) and f.get("severity") == "Critical"
        )

    def get_by_id(self, review_id: str) -> ReviewHistoryEntry | None:
        """Retrieve a full saved review report by ID."""
        for item in self._load_all():
            if item.get("review_id") == review_id:
                return ReviewHistoryEntry(**item)
        return None

    def _load_all(self) -> list[dict[str, Any]]:
        if not self._path.exists():
            return []
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _write_all(self, entries: list[dict[str, Any]]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(entries, indent=2), encoding="utf-8")
