"""Schemas for Phase 3 hybrid (static + AI) code review."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.languages import normalize_language
from app.schemas.review import IssueSeverity
from app.schemas.static_analysis import AnalysisCheckStatus


class HybridReviewRequest(BaseModel):
    """Input payload for the hybrid code review endpoint."""

    code: str = Field(..., description="Source code to review.")
    language: str = Field(
        default="python",
        description="Programming language of the submitted code.",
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


class AIStaticAssessment(BaseModel):
    """AI evaluation of an individual static analysis finding."""

    error_code: str = Field(..., min_length=1)
    line_number: int | None = Field(default=None, ge=1)
    end_line_number: int | None = Field(default=None, ge=1)
    original_code_snippet: str | None = None
    is_relevant: bool = True
    explanation: str = Field(..., min_length=1)
    why_is_it_wrong: str | None = None
    suggested_fix: str = Field(..., min_length=1)
    suggested_replacement_code: str | None = None
    why_replacement_is_better: str | None = None
    disagreement_note: str | None = None


class AIAdditionalFinding(BaseModel):
    """Additional logical bug or edge-case finding proposed by the AI."""

    severity: IssueSeverity
    category: str = Field(..., min_length=1)
    line_number: int | None = Field(default=None, ge=1)
    end_line_number: int | None = Field(default=None, ge=1)
    original_code_snippet: str | None = None
    explanation: str = Field(..., min_length=1)
    why_is_it_wrong: str | None = None
    suggested_fix: str = Field(..., min_length=1)
    suggested_replacement_code: str | None = None
    why_replacement_is_better: str | None = None


class HybridAIOutput(BaseModel):
    """Structured JSON schema expected from the LLM during hybrid review."""

    summary: str = Field(..., min_length=1)
    static_assessments: list[AIStaticAssessment] = Field(default_factory=list)
    additional_findings: list[AIAdditionalFinding] = Field(default_factory=list)
    improved_code: str = Field(default="")

    @field_validator("summary")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        """Ensure the summary is not whitespace-only."""
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field must not be blank.")
        return stripped


class HybridFinding(BaseModel):
    """Consolidated finding preserving original source and verification status."""

    source: Literal["Static Analysis", "AI Analysis"]
    tool: str = Field(..., min_length=1)
    category: str = Field(..., min_length=1)
    severity: IssueSeverity
    file_name: str | None = None
    line_number: int | None = Field(default=None, ge=1)
    end_line_number: int | None = Field(default=None, ge=1)
    original_code_snippet: str | None = None
    error_code: str | None = None
    explanation: str = Field(..., min_length=1)
    why_is_it_wrong: str | None = None
    suggested_fix: str = Field(..., min_length=1)
    suggested_replacement_code: str | None = None
    why_replacement_is_better: str | None = None
    confirmed: bool
    ai_verification: Literal[
        "Confirmed", "Disputed", "Not Assessed", "AI Suggestion", "Potential Risk"
    ]
    disagreement_note: str | None = None


class ScoreBreakdown(BaseModel):
    """Transparent breakdown of the deterministic quality score calculation."""

    base_score: int = 100
    total_deduction: float
    severity_weights: dict[str, int]
    source_weights: dict[str, float]
    formula: str


class HybridReviewResponse(BaseModel):
    """Consolidated Phase 3 hybrid review report."""

    summary: str
    quality_score: int = Field(ge=0, le=100)
    score_breakdown: ScoreBreakdown
    syntax_valid: bool
    ai_analysis_status: Literal["completed", "degraded"]
    analysis_checks: list[AnalysisCheckStatus] = Field(default_factory=list)
    total_findings: int = Field(ge=0)
    findings: list[HybridFinding] = Field(default_factory=list)
    findings_by_severity: dict[str, list[HybridFinding]] = Field(
        default_factory=dict
    )
    findings_by_category: dict[str, list[HybridFinding]] = Field(
        default_factory=dict
    )
    improved_code: str
    original_code: str | None = None
    analysis_limitations: list[str] = Field(default_factory=list)
