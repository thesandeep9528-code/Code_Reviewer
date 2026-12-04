"""Unit tests for prompt formatting, schemas, and ReviewService."""

from unittest.mock import AsyncMock

import pytest

from app.core.config import Settings
from app.prompts.python_review import (
    PYTHON_REVIEW_SYSTEM_PROMPT,
    build_python_review_user_prompt,
    format_code_with_line_numbers,
)
from app.schemas.review import (
    CodeIssue,
    CodeReviewRequest,
    CodeReviewResponse,
    IssueCategory,
    IssueSeverity,
)
from app.services.review_service import ReviewService


def test_format_code_with_line_numbers() -> None:
    """Line numbering prefixes every line accurately starting at 1."""
    formatted = format_code_with_line_numbers("a = 1\nb = 2\n")
    assert formatted == " 1 | a = 1\n 2 | b = 2"


def test_build_python_review_user_prompt_includes_filename() -> None:
    """User prompt includes sanitized filename context and numbered code."""
    prompt = build_python_review_user_prompt(
        code="print('hello')", filename="app.py"
    )
    assert "filename: app.py" in prompt
    assert " 1 | print('hello')" in prompt


def test_request_sanitizes_filename_and_language() -> None:
    """Request normalizes language casing and strips newlines from filename."""
    req = CodeReviewRequest(
        code="x = 1",
        language="  PYTHON ",
        filename="  example.py\n ",
    )
    assert req.language == "python"
    assert req.filename == "example.py"


@pytest.mark.asyncio
async def test_review_service_passes_prompts_and_returns_response() -> None:
    """ReviewService delegates numbered code prompt to the LLM client."""
    expected = CodeReviewResponse(
        summary="Minor readability improvement suggested.",
        quality_score=85,
        issues=[
            CodeIssue(
                severity=IssueSeverity.LOW,
                category=IssueCategory.READABILITY,
                line_number=None,
                explanation="Variable name 'x' is non-descriptive.",
                suggested_fix="Rename 'x' to reflect its domain meaning.",
            )
        ],
        improved_code="item_count = 1\n",
    )
    mock_llm = AsyncMock()
    mock_llm.review_code.return_value = expected

    service = ReviewService(
        llm_client=mock_llm,
        settings=Settings(openai_api_key="sk-test"),
    )
    result = await service.review_code(CodeReviewRequest(code="x = 1\n"))

    assert result == expected
    mock_llm.review_code.assert_awaited_once()
    call_kwargs = mock_llm.review_code.call_args.kwargs
    assert call_kwargs["system_prompt"] == PYTHON_REVIEW_SYSTEM_PROMPT
    assert " 1 | x = 1" in call_kwargs["user_prompt"]
