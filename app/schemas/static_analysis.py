"""Schemas for Phase 2 deterministic static code analysis."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.languages import normalize_language
from app.schemas.review import IssueSeverity


class StaticAnalysisRequest(BaseModel):
    """Input payload for deterministic static code analysis."""

    code: str = Field(..., description="Source code to analyze.")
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


class StaticFinding(BaseModel):
    """Normalized finding produced by a deterministic static analysis tool."""

    source: Literal["static"] = "static"
    tool: Literal["pylint", "bandit", "ast", "parser", "pattern"]
    category: str = Field(..., min_length=1)
    severity: IssueSeverity
    line_number: int | None = Field(default=None, ge=1)
    error_code: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)


class AnalysisCheckStatus(BaseModel):
    """Outcome and execution evidence for one review pass or tool."""

    name: str = Field(..., min_length=1)
    status: Literal["completed", "unavailable", "skipped", "degraded"]
    tools: list[str] = Field(default_factory=list)
    findings_count: int = Field(default=0, ge=0)
    detail: str = Field(..., min_length=1)


class StaticAnalysisResponse(BaseModel):
    """Structured response for deterministic static code analysis."""

    source: Literal["static"] = "static"
    syntax_valid: bool
    tools_run: list[str]
    analysis_checks: list[AnalysisCheckStatus] = Field(default_factory=list)
    total_findings: int = Field(ge=0)
    findings: list[StaticFinding] = Field(default_factory=list)
