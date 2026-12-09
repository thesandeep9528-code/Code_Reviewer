"""Schemas for Phase 3 hybrid (static + AI) code review."""

import difflib
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.languages import normalize_language
from app.schemas.review import IssueSeverity
from app.schemas.static_analysis import AnalysisCheckStatus

FindingGroup = Literal[
    "Actual Bugs",
    "Security Vulnerabilities",
    "Performance Issues",
    "Code Quality / Suggestions",
]

_ACTUAL_BUG_CATEGORIES = {
    "actual bugs",
    "actual bug",
    "syntax error",
    "logical bug",
    "runtime error",
    "edge case",
}
_SECURITY_CATEGORIES = {"security", "security vulnerabilities", "security vulnerability"}
_PERFORMANCE_CATEGORIES = {"performance", "performance issues", "performance issue"}


def classify_finding_group(category: str) -> FindingGroup:
    """Classify a granular finding category into one of the four report groups."""
    normalized = category.strip().lower()
    if normalized in _ACTUAL_BUG_CATEGORIES:
        return "Actual Bugs"
    if normalized in _SECURITY_CATEGORIES:
        return "Security Vulnerabilities"
    if normalized in _PERFORMANCE_CATEGORIES:
        return "Performance Issues"
    return "Code Quality / Suggestions"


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
    finding_group: FindingGroup | None = None

    @model_validator(mode="after")
    def _populate_finding_group(self) -> "HybridFinding":
        if self.finding_group is None:
            self.finding_group = classify_finding_group(self.category)
        return self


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
    findings_by_group: dict[str, list[HybridFinding]] = Field(
        default_factory=dict
    )
    improved_code: str
    corrected_code: str = Field(default="")
    original_code: str | None = None
    diff_output: str = Field(default="")
    analysis_limitations: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _sync_corrected_and_diff(self) -> "HybridReviewResponse":
        if not self.corrected_code and self.improved_code:
            self.corrected_code = self.improved_code
        if (
            not self.diff_output
            and self.original_code
            and self.corrected_code
            and self.original_code.strip() != self.corrected_code.strip()
        ):
            self.diff_output = "".join(
                difflib.unified_diff(
                    self.original_code.splitlines(keepends=True),
                    self.corrected_code.splitlines(keepends=True),
                    fromfile="a/source",
                    tofile="b/source",
                    n=3,
                )
            )
        return self
