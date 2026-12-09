"""Request and response schemas for multi-language code review."""

import difflib
from enum import Enum

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.languages import normalize_language


class IssueSeverity(str, Enum):
    """Supported severity levels for detected code issues."""

    CRITICAL = "Critical"
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"


class IssueCategory(str, Enum):
    """Analysis categories covered by the Phase 1 review engine."""

    LOGICAL_BUG = "Logical Bug"
    RUNTIME_ERROR = "Runtime Error"
    EDGE_CASE = "Edge Case"
    CODE_QUALITY = "Code Quality"
    READABILITY = "Readability"
    PERFORMANCE = "Performance"
    SECURITY = "Security"


class CodeReviewRequest(BaseModel):
    """Input payload for submitting supported source code for review."""

    code: str = Field(
        ...,
        description="Source code to analyze.",
    )
    language: str = Field(
        default="python",
        description="Programming language of the source code.",
    )
    filename: str | None = Field(
        default=None,
        max_length=255,
        description="Optional filename for additional review context.",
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


class CodeIssue(BaseModel):
    """A single issue identified during code review."""

    severity: IssueSeverity
    category: IssueCategory
    file_name: str | None = Field(
        default=None,
        description="File name associated with the reviewed code, if provided.",
    )
    line_number: int | None = Field(
        default=None,
        ge=1,
        description="1-based start line number where the issue occurs, if identifiable.",
    )
    end_line_number: int | None = Field(
        default=None,
        ge=1,
        description="1-based end line number for multi-line issues, if applicable.",
    )
    original_code_snippet: str | None = Field(
        default=None,
        description="Exact problematic source lines extracted from submitted code.",
    )
    explanation: str = Field(..., min_length=1)
    why_is_it_wrong: str | None = Field(
        default=None,
        description="Technical reason explaining why this pattern is problematic.",
    )
    suggested_fix: str = Field(..., min_length=1)
    suggested_replacement_code: str | None = Field(
        default=None,
        description="Exact suggested replacement code for the affected lines, if applicable.",
    )
    why_replacement_is_better: str | None = Field(
        default=None,
        description="Explanation of why the suggested replacement improves the code.",
    )

    @field_validator("explanation", "suggested_fix")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        """Ensure text fields contain meaningful non-whitespace content."""
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field must not be blank.")
        return stripped


class CodeReviewResponse(BaseModel):
    """Structured code review report returned to API callers."""

    summary: str = Field(..., min_length=1)
    quality_score: int = Field(
        ...,
        ge=0,
        le=100,
        description="Overall code quality score from 0 to 100.",
    )
    issues: list[CodeIssue] = Field(default_factory=list)
    improved_code: str = Field(default="")
    corrected_code: str = Field(default="")
    original_code: str | None = Field(
        default=None,
        description="Original submitted source code for side-by-side comparison.",
    )
    diff_output: str = Field(default="")

    @field_validator("summary")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        """Ensure the summary is not whitespace-only."""
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field must not be blank.")
        return stripped

    @model_validator(mode="after")
    def _sync_corrected_and_diff(self) -> "CodeReviewResponse":
        if not self.corrected_code and self.improved_code:
            self.corrected_code = self.improved_code
        elif self.corrected_code and not self.improved_code:
            self.improved_code = self.corrected_code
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
