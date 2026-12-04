"""Schemas for Phase 2 deterministic static code analysis."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.review import IssueSeverity


class StaticAnalysisRequest(BaseModel):
    """Input payload for deterministic static code analysis."""

    code: str = Field(..., description="Python source code to analyze.")
    language: str = Field(
        default="python",
        description="Programming language. Only 'python' is supported.",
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
    def validate_python_only(cls, value: str) -> str:
        """Enforce Python-only support."""
        normalized = value.strip().lower()
        if normalized != "python":
            raise ValueError(
                f"Unsupported language '{value}'. Only 'python' is supported."
            )
        return normalized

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
    tool: Literal["pylint", "bandit", "ast"]
    category: str = Field(..., min_length=1)
    severity: IssueSeverity
    line_number: int | None = Field(default=None, ge=1)
    error_code: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)


class StaticAnalysisResponse(BaseModel):
    """Structured response for deterministic static code analysis."""

    source: Literal["static"] = "static"
    syntax_valid: bool
    tools_run: list[str]
    total_findings: int = Field(ge=0)
    findings: list[StaticFinding] = Field(default_factory=list)
