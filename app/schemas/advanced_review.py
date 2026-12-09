"""Schemas for Phase 5 advanced code review capabilities."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.languages import normalize_language
from app.schemas.hybrid_review import (
    AIAdditionalFinding,
    AIStaticAssessment,
    HybridFinding,
)
from app.schemas.static_analysis import AnalysisCheckStatus


class AdvancedReviewRequest(BaseModel):
    """Input payload for advanced code review."""

    code: str = Field(..., description="Source code to review.")
    language: str = Field(
        default="python",
        description="Programming language of the source code.",
    )
    filename: str | None = Field(
        default=None,
        max_length=255,
        description="Optional filename for context.",
    )

    @field_validator("code")
    @classmethod
    def validate_code_not_empty(cls, value: str) -> str:
        """Reject empty or whitespace-only source code."""
        if not value.strip():
            raise ValueError("Source code must not be empty or whitespace-only.")
        return value

    @field_validator("language")
    @classmethod
    def validate_supported_language(cls, value: str) -> str:
        """Normalize and validate supported programming language."""
        return normalize_language(value)

    @field_validator("filename")
    @classmethod
    def sanitize_filename(cls, value: str | None) -> str | None:
        """Strip whitespace and control characters from optional filename."""
        if value is None:
            return None
        cleaned = value.replace("\r", "").replace("\n", "").strip()
        return cleaned or None


class ComplexityInsight(BaseModel):
    """Time and space complexity observation with explicit evidence caveats."""

    target: str = Field(..., min_length=1)
    time_complexity: str = Field(..., min_length=1)
    space_complexity: str = Field(..., min_length=1)
    evidence: str = Field(..., min_length=1)
    confidence: Literal["observed", "estimated"] = "estimated"


class ChangeExplanation(BaseModel):
    """Explains a specific modification between original and improved code."""

    change_summary: str = Field(..., min_length=1)
    reason: str = Field(..., min_length=1)
    preserves_behavior: bool = True
    behavior_change_note: str | None = None


class AdvancedAIOutput(BaseModel):
    """Structured JSON schema expected from the LLM for advanced reviews."""

    summary: str = Field(..., min_length=1)
    static_assessments: list[AIStaticAssessment] = Field(default_factory=list)
    additional_findings: list[AIAdditionalFinding] = Field(default_factory=list)
    complexity_insights: list[ComplexityInsight] = Field(default_factory=list)
    improved_code: str = Field(default="")
    change_explanations: list[ChangeExplanation] = Field(default_factory=list)

    @field_validator("summary")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        """Ensure the summary is not whitespace-only."""
        if not value.strip():
            raise ValueError("Field must not be blank.")
        return value


class BeforeAfterComparison(BaseModel):
    """Side-by-side comparison of original code, suggested code, and modifications."""

    original_code: str
    suggested_code: str
    unified_diff: str
    change_explanations: list[ChangeExplanation] = Field(default_factory=list)


class DimensionScore(BaseModel):
    """Deterministic score and explanation for a single quality dimension."""

    dimension: Literal[
        "Correctness", "Maintainability", "Security", "Performance"
    ]
    score: int = Field(ge=0, le=100)
    deduction: float = Field(ge=0)
    finding_count: int = Field(ge=0)
    explanation: str


class DimensionalScoreBreakdown(BaseModel):
    """Multi-dimensional deterministic quality scoring report."""

    overall_score: int = Field(ge=0, le=100)
    formula: str
    severity_weights: dict[str, int]
    source_weights: dict[str, float]
    dimensions: dict[str, DimensionScore]


class AdvancedReviewResponse(BaseModel):
    """Comprehensive Phase 5 review response."""

    summary: str
    syntax_valid: bool
    ai_analysis_status: Literal["completed", "degraded"]
    analysis_checks: list[AnalysisCheckStatus] = Field(default_factory=list)
    quality_score: int = Field(ge=0, le=100)
    scoring: DimensionalScoreBreakdown
    total_findings: int = Field(ge=0)
    confirmed_issues: list[HybridFinding] = Field(default_factory=list)
    possible_improvements: list[HybridFinding] = Field(default_factory=list)
    findings_by_severity: dict[str, list[HybridFinding]] = Field(
        default_factory=dict
    )
    findings_by_category: dict[str, list[HybridFinding]] = Field(
        default_factory=dict
    )
    complexity_insights: list[ComplexityInsight] = Field(default_factory=list)
    before_after: BeforeAfterComparison
    corrected_code: str = Field(default="")
    diff_output: str = Field(default="")
    analysis_limitations: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _sync_corrected_and_diff(self) -> "AdvancedReviewResponse":
        if not self.corrected_code:
            self.corrected_code = self.before_after.suggested_code
        if not self.diff_output:
            self.diff_output = self.before_after.unified_diff
        return self
