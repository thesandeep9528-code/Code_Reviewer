"""OpenAI SDK integration for structured multi-language code review."""

import json
import logging
from typing import Protocol

import openai
from openai import AsyncOpenAI
from pydantic import ValidationError

from app.core.config import Settings
from app.core.exceptions import (
    ConfigurationError,
    LLMAuthenticationError,
    LLMRateLimitError,
    LLMServiceError,
    LLMTimeoutError,
    MalformedAIResponseError,
)
from app.schemas.review import CodeReviewResponse

logger = logging.getLogger(__name__)

_PLACEHOLDER_KEYS = {"your_openai_api_key_here", "sk-your-key-here"}


class CodeReviewLLMClient(Protocol):
    """Protocol for LLM code review clients to support clean dependency injection."""

    async def review_code(
        self, *, system_prompt: str, user_prompt: str
    ) -> CodeReviewResponse:
        """Send prompts to the LLM and return a validated review response."""
        ...


class OpenAICodeReviewClient:
    """Wrapper around the official OpenAI Python SDK."""

    def __init__(
        self,
        settings: Settings,
        client: AsyncOpenAI | None = None,
    ) -> None:
        self._settings = settings
        self._client = client
        self.last_usage: dict[str, int] | None = None

    def _get_client(self) -> AsyncOpenAI:
        """Lazily construct the AsyncOpenAI client after validating credentials."""
        if self._client is not None:
            return self._client

        api_key = (self._settings.openai_api_key or "").strip()
        if not api_key or api_key in _PLACEHOLDER_KEYS:
            raise ConfigurationError(
                "OPENAI_API_KEY is not configured. Set a valid key in the environment."
            )

        self._client = AsyncOpenAI(
            api_key=api_key,
            timeout=self._settings.openai_timeout_seconds,
            max_retries=self._settings.openai_max_retries,
        )
        return self._client

    async def review_code(
        self, *, system_prompt: str, user_prompt: str
    ) -> CodeReviewResponse:
        """Submit code-review prompts to OpenAI and validate the structured response."""
        client = self._get_client()
        model = self._settings.openai_model

        logger.info("Sending code review request to OpenAI model=%s", model)

        try:
            completion = await client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                response_format={"type": "json_object"},
                temperature=0.1,
            )
        except openai.APITimeoutError as exc:
            logger.warning("OpenAI request timed out: %s", exc)
            raise LLMTimeoutError(
                "The AI code review request timed out. Please try again."
            ) from exc
        except openai.RateLimitError as exc:
            logger.warning("OpenAI rate limit exceeded: %s", exc)
            raise LLMRateLimitError(
                "OpenAI rate limit exceeded. Please retry shortly."
            ) from exc
        except (openai.AuthenticationError, openai.PermissionDeniedError) as exc:
            logger.error("OpenAI authentication or permission failure: %s", exc)
            raise LLMAuthenticationError(
                "Authentication with the OpenAI API failed."
            ) from exc
        except (openai.APIConnectionError, openai.APIStatusError, openai.OpenAIError) as exc:
            logger.error("OpenAI API request failed: %s", exc)
            raise LLMServiceError(
                "Upstream AI service encountered an error while reviewing code."
            ) from exc

        usage = getattr(completion, "usage", None)
        self.last_usage = (
            {
                "prompt_tokens": int(getattr(usage, "prompt_tokens", 0) or 0),
                "completion_tokens": int(getattr(usage, "completion_tokens", 0) or 0),
                "total_tokens": int(getattr(usage, "total_tokens", 0) or 0),
            }
            if usage is not None
            else None
        )
        return self._parse_completion(completion)

    @staticmethod
    def _parse_completion(completion: object) -> CodeReviewResponse:
        """Extract and validate JSON content from an OpenAI completion response."""
        choices = getattr(completion, "choices", None)
        if not choices:
            logger.error("OpenAI response contained no choices.")
            raise MalformedAIResponseError(
                "AI response did not include any completion choices."
            )

        message = getattr(choices[0], "message", None)
        refusal = getattr(message, "refusal", None) if message else None
        if refusal:
            logger.warning("OpenAI model refused the request: %s", refusal)
            raise MalformedAIResponseError(
                "AI model refused to review the submitted code."
            )

        raw_content = getattr(message, "content", None) if message else None
        if not isinstance(raw_content, str) or not raw_content.strip():
            logger.error("OpenAI response message content was empty or missing.")
            raise MalformedAIResponseError(
                "AI response returned empty content."
            )

        try:
            parsed_json = json.loads(raw_content)
        except json.JSONDecodeError as exc:
            logger.warning("Failed to decode AI response as JSON: %s", exc)
            raise MalformedAIResponseError(
                "AI response was not valid JSON."
            ) from exc

        if not isinstance(parsed_json, dict):
            logger.warning("AI response JSON root was not an object.")
            raise MalformedAIResponseError(
                "AI response JSON must be an object."
            )

        try:
            return CodeReviewResponse.model_validate(parsed_json)
        except ValidationError as exc:
            logger.warning("AI response failed schema validation: %s", exc)
            raise MalformedAIResponseError(
                "AI response did not match the expected review schema."
            ) from exc
