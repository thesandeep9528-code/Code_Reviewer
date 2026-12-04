"""Core business logic for orchestrating Python code reviews."""

import logging

from app.core.config import Settings
from app.core.exceptions import PayloadTooLargeError
from app.prompts.python_review import (
    PYTHON_REVIEW_SYSTEM_PROMPT,
    build_python_review_user_prompt,
)
from app.schemas.review import CodeReviewRequest, CodeReviewResponse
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
        """Analyze submitted Python code without executing it and return structured feedback."""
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
            "Starting Python code review (lines=%d, chars=%d, filename=%s)",
            line_count,
            code_length,
            request.filename or "<none>",
        )

        user_prompt = build_python_review_user_prompt(
            code=request.code,
            filename=request.filename,
        )

        result = await self._llm_client.review_code(
            system_prompt=PYTHON_REVIEW_SYSTEM_PROMPT,
            user_prompt=user_prompt,
        )

        logger.info(
            "Completed Python code review (quality_score=%d, issues=%d)",
            result.quality_score,
            len(result.issues),
        )
        return result
