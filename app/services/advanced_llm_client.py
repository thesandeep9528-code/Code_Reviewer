"""OpenAI SDK client for Phase 5 advanced code review."""

import json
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
from app.schemas.advanced_review import AdvancedAIOutput

_PLACEHOLDER_KEYS = {"your_openai_api_key_here", "sk-your-key-here"}


class AdvancedLLMProtocol(Protocol):
    """Protocol for Phase 5 advanced LLM review clients."""

    async def review_advanced(
        self, *, system_prompt: str, user_prompt: str
    ) -> AdvancedAIOutput:
        """Analyze code + static findings and return AdvancedAIOutput."""
        ...


class OpenAIAdvancedReviewClient:
    """Wrapper around AsyncOpenAI returning validated AdvancedAIOutput."""

    def __init__(
        self,
        settings: Settings,
        client: AsyncOpenAI | None = None,
    ) -> None:
        self._settings = settings
        self._client = client

    def _get_client(self) -> AsyncOpenAI:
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

    async def review_advanced(
        self, *, system_prompt: str, user_prompt: str
    ) -> AdvancedAIOutput:
        """Submit advanced code-review prompts to OpenAI and validate output."""
        client = self._get_client()
        try:
            completion = await client.chat.completions.create(
                model=self._settings.openai_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                response_format={"type": "json_object"},
                temperature=0.1,
            )
        except openai.APITimeoutError as exc:
            raise LLMTimeoutError("OpenAI advanced review timed out.") from exc
        except openai.RateLimitError as exc:
            raise LLMRateLimitError("OpenAI rate limit exceeded.") from exc
        except (openai.AuthenticationError, openai.PermissionDeniedError) as exc:
            raise LLMAuthenticationError("OpenAI authentication failed.") from exc
        except (
            openai.APIConnectionError,
            openai.APIStatusError,
            openai.OpenAIError,
        ) as exc:
            raise LLMServiceError("OpenAI API request failed.") from exc

        return self._parse_completion(completion)

    @staticmethod
    def _parse_completion(completion: object) -> AdvancedAIOutput:
        choices = getattr(completion, "choices", None)
        if not choices:
            raise MalformedAIResponseError("AI response contained no choices.")

        message = getattr(choices[0], "message", None)
        if getattr(message, "refusal", None):
            raise MalformedAIResponseError("AI model refused the request.")

        raw_content = getattr(message, "content", None) if message else None
        if not isinstance(raw_content, str) or not raw_content.strip():
            raise MalformedAIResponseError("AI response returned empty content.")

        try:
            parsed = json.loads(raw_content)
        except json.JSONDecodeError as exc:
            raise MalformedAIResponseError("AI response was not valid JSON.") from exc

        if not isinstance(parsed, dict):
            raise MalformedAIResponseError("AI response JSON root must be an object.")

        try:
            return AdvancedAIOutput.model_validate(parsed)
        except ValidationError as exc:
            raise MalformedAIResponseError(
                "AI response failed AdvancedAIOutput schema validation."
            ) from exc
