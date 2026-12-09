"""Core business logic for orchestrating code reviews."""

import logging

from app.core.config import Settings
from app.core.exceptions import PayloadTooLargeError
from app.prompts.python_review import (
    PYTHON_REVIEW_SYSTEM_PROMPT,
    build_python_review_user_prompt,
)
from app.schemas.review import CodeReviewRequest, CodeReviewResponse
from app.services.finding_enrichment import (
    build_suggested_code,
    build_unified_diff,
    is_language_mismatch,
    validate_and_extract_snippet,
)
from app.services.hybrid_review_service import HybridReviewService
from app.services.language_detection import get_documentation_line_numbers
from app.services.llm_client import CodeReviewLLMClient

logger = logging.getLogger(__name__)


class ReviewService:
    """Service responsible for validating review inputs and invoking the LLM."""

    def __init__(
        self,
        llm_client: CodeReviewLLMClient,
        settings: Settings,
    ) -> None:
        self._llm_client = llm_client
        self._settings = settings

    async def review_code(
        self, request: CodeReviewRequest
    ) -> CodeReviewResponse:
        """Analyze submitted code without executing it and return structured feedback."""
        code_length = len(request.code)
        if code_length > self._settings.max_code_length:
            logger.warning(
                "Rejected review request exceeding max length (%d > %d)",
                code_length,
                self._settings.max_code_length,
            )
            raise PayloadTooLargeError(
                f"Submitted code exceeds maximum allowed length of "
                f"{self._settings.max_code_length} characters."
            )

        line_count = len(request.code.splitlines())
        logger.info(
            "Starting %s code review (lines=%d, chars=%d, filename=%s)",
            request.language,
            line_count,
            code_length,
            request.filename or "<none>",
        )

        user_prompt = build_python_review_user_prompt(
            code=request.code,
            filename=request.filename,
            language=request.language,
        )

        result = await self._llm_client.review_code(
            system_prompt=PYTHON_REVIEW_SYSTEM_PROMPT,
            user_prompt=user_prompt,
        )

        result.original_code = request.code
        doc_lines = get_documentation_line_numbers(request.code, request.language)
        filtered_issues = []
        for issue in result.issues:
            line, end_line, snippet = validate_and_extract_snippet(
                code=request.code,
                line_number=issue.line_number,
                end_line_number=issue.end_line_number,
                original_code_snippet=issue.original_code_snippet,
            )
            issue.file_name = request.filename
            issue.line_number = line
            issue.end_line_number = end_line
            issue.original_code_snippet = snippet
            if (
                line is not None
                and doc_lines
                and issue.category.value.lower() != "security"
            ):
                span_end = end_line or line
                if all(ln in doc_lines for ln in range(line, span_end + 1)):
                    continue
            filtered_issues.append(issue)
        result.issues = filtered_issues

        if HybridReviewService._is_destructive_improved_code(
            request.code, result.improved_code
        ) or is_language_mismatch(result.improved_code, request.language):
            result.improved_code = request.code

        if not result.improved_code.strip() or (
            result.improved_code.strip() == request.code.strip()
        ):
            suggested_code = build_suggested_code(
                request.code,
                [issue.model_dump() for issue in result.issues],
            )
            if suggested_code is not None:
                result.improved_code = suggested_code
            else:
                result.improved_code = request.code
                if any(
                    isinstance(issue.suggested_replacement_code, str)
                    and issue.suggested_replacement_code.strip()
                    != (issue.original_code_snippet or "").strip()
                    for issue in result.issues
                ):
                    logger.warning(
                        "Direct review corrected code matched original code despite valid replacement issues (filename=%s).",
                        request.filename or "<none>",
                    )
        result.corrected_code = result.improved_code
        result.diff_output = build_unified_diff(
            request.code, result.corrected_code, filename=request.filename or "source"
        )

        logger.info(
            "Completed %s code review (quality_score=%d, issues=%d)",
            request.language,
            result.quality_score,
            len(result.issues),
        )
        return result
