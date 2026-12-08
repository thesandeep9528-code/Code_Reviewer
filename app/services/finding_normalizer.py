"""Normalizes and deduplicates findings across static analysis tools."""

from app.schemas.review import IssueSeverity
from app.schemas.static_analysis import StaticFinding

_SEVERITY_RANK: dict[IssueSeverity, int] = {
    IssueSeverity.CRITICAL: 0,
    IssueSeverity.HIGH: 1,
    IssueSeverity.MEDIUM: 2,
    IssueSeverity.LOW: 3,
}

_TOOL_PRIORITY: dict[str, int] = {
    "bandit": 0,
    "parser": 1,
    "ast": 2,
    "pylint": 3,
    "pattern": 4,
}

# Canonical concept keys for cross-tool deduplication on the same line.
_CODE_TO_CONCEPT: dict[str, str] = {
    "AST000": "syntax-error",
    "E0001": "syntax-error",
    "AST001": "unused-import",
    "W0611": "unused-import",
    "AST002": "unused-variable",
    "W0612": "unused-variable",
    "AST005": "mutable-default",
    "W0102": "mutable-default",
    "AST006": "bare-except",
    "W0702": "bare-except",
    "AST008": "unreachable-code",
    "W0101": "unreachable-code",
    "B102": "exec-used",
    "W0122": "exec-used",
    "B307": "eval-used",
    "W0123": "eval-used",
    "AST301": "dynamic-divisor",
    "ML_EDGE003": "dynamic-divisor",
}


class FindingNormalizer:
    """Combines and deduplicates findings from static analysis layers."""

    def normalize(self, findings: list[StaticFinding]) -> list[StaticFinding]:
        """Deduplicate overlapping findings and sort deterministically."""
        deduped: dict[tuple[int | None, str], StaticFinding] = {}

        for finding in findings:
            key = self._dedup_key(finding)
            existing = deduped.get(key)
            if existing is None or self._is_preferred(finding, existing):
                deduped[key] = finding

        return sorted(
            deduped.values(),
            key=lambda item: (
                item.line_number if item.line_number is not None else 0,
                _SEVERITY_RANK[item.severity],
                item.tool,
                item.error_code,
            ),
        )

    @staticmethod
    def _dedup_key(finding: StaticFinding) -> tuple[int | None, str]:
        """Build a canonical deduplication key from line number and issue concept."""
        concept = _CODE_TO_CONCEPT.get(finding.error_code)
        if concept is None:
            concept = f"{finding.tool}:{finding.error_code}:{finding.description.lower()}"
        return (finding.line_number, concept)

    @staticmethod
    def _is_preferred(candidate: StaticFinding, current: StaticFinding) -> bool:
        """Choose the higher-severity or higher-priority tool finding on collision."""
        cand_sev = _SEVERITY_RANK[candidate.severity]
        curr_sev = _SEVERITY_RANK[current.severity]
        if cand_sev != curr_sev:
            return cand_sev < curr_sev
        return _TOOL_PRIORITY.get(candidate.tool, 99) < _TOOL_PRIORITY.get(
            current.tool, 99
        )
