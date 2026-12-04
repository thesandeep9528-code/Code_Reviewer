"""Deterministic quality scoring algorithm for hybrid code reviews."""

from app.schemas.advanced_review import (
    DimensionalScoreBreakdown,
    DimensionScore,
)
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


_DIMENSION_CATEGORIES: dict[str, set[str]] = {
    "Correctness": {
        "logical bug",
        "runtime error",
        "edge case",
        "syntax error",
    },
    "Maintainability": {
        "code quality",
        "readability",
        "complexity",
        "function structure",
        "unused import",
        "unused variable",
        "code duplication",
    },
    "Security": {"security"},
    "Performance": {"performance"},
}


def compute_dimensional_scores(
    findings: list[HybridFinding],
) -> DimensionalScoreBreakdown:
    """Compute overall and per-dimension deterministic quality scores."""
    overall_score, _ = compute_quality_score(findings)
    dimensions: dict[str, DimensionScore] = {}

    for dim_name, categories in _DIMENSION_CATEGORIES.items():
        dim_findings = [
            f for f in findings if f.category.strip().lower() in categories
        ]
        deduction = round(
            sum(
                SEVERITY_WEIGHTS.get(f.severity, 2)
                * SOURCE_WEIGHTS.get(f.source, 1.0)
                for f in dim_findings
            ),
            2,
        )
        dim_score = max(0, min(BASE_SCORE, round(BASE_SCORE - deduction)))
        if not dim_findings:
            explanation = f"No {dim_name.lower()} issues detected (100/100)."
        else:
            explanation = (
                f"Deducted {deduction} point(s) across {len(dim_findings)} "
                f"{dim_name.lower()} finding(s) using severity * source weights."
            )
        dimensions[dim_name] = DimensionScore(
            dimension=dim_name,  # type: ignore[arg-type]
            score=dim_score,
            deduction=deduction,
            finding_count=len(dim_findings),
            explanation=explanation,
        )

    return DimensionalScoreBreakdown(
        overall_score=overall_score,
        formula=SCORING_FORMULA,
        severity_weights={k.value: v for k, v in SEVERITY_WEIGHTS.items()},
        source_weights=dict(SOURCE_WEIGHTS),
        dimensions=dimensions,
    )
