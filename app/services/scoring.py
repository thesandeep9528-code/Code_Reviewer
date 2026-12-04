"""Deterministic quality scoring algorithm for hybrid code reviews."""

from app.schemas.hybrid_review import HybridFinding, ScoreBreakdown
from app.schemas.review import IssueSeverity

BASE_SCORE = 100

SEVERITY_WEIGHTS: dict[IssueSeverity, int] = {
    IssueSeverity.CRITICAL: 25,
    IssueSeverity.HIGH: 15,
    IssueSeverity.MEDIUM: 7,
    IssueSeverity.LOW: 2,
}

SOURCE_WEIGHTS: dict[str, float] = {
    "Static Analysis": 1.0,
    "AI Analysis": 0.75,
}

SCORING_FORMULA = (
    "score = clamp(0, 100, round(100 - sum(severity_weight * source_weight for each finding)))"
)


def compute_quality_score(
    findings: list[HybridFinding],
) -> tuple[int, ScoreBreakdown]:
    """Compute a deterministic 0-100 quality score and transparent breakdown."""
    total_deduction = 0.0
    for finding in findings:
        sev_weight = SEVERITY_WEIGHTS.get(finding.severity, 2)
        src_weight = SOURCE_WEIGHTS.get(finding.source, 1.0)
        total_deduction += sev_weight * src_weight

    total_deduction = round(total_deduction, 2)
    score = max(0, min(BASE_SCORE, round(BASE_SCORE - total_deduction)))

    breakdown = ScoreBreakdown(
        base_score=BASE_SCORE,
        total_deduction=total_deduction,
        severity_weights={k.value: v for k, v in SEVERITY_WEIGHTS.items()},
        source_weights=dict(SOURCE_WEIGHTS),
        formula=SCORING_FORMULA,
    )
    return score, breakdown
