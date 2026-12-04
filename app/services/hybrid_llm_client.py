"""OpenAI SDK client for Phase 3 hybrid code review."""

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
from app.schemas.hybrid_review import HybridAIOutput

logger = logging.getLogger(__name__)

_PLACEHOLDER_KEYS = {"your_openai_api_key_here", "sk-your-key-here"}


class HybridLLMProtocol(Protocol):
    """Protocol for hybrid LLM clients."""

    async def review_with_context(
        self, *, system_prompt: str, user_prompt: str
    ) -> HybridAIOutput:
        """Send code and static findings to the LLM and return validated output."""
        ...


class OpenAIHybridReviewClient:
    """Wrapper around AsyncOpenAI returning validated HybridAIOutput."""

    def __init__(
        self,
        settings: Settings,
        client: AsyncOpenAI | None = None,
    ) -> None:
        self._settings = settings
        self._client = client
        self.last_usage: dict[str, int] | None = None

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

    async def review_with_context(
        self, *, system_prompt: str, user_prompt: str
    ) -> HybridAIOutput:
        """Submit code + static findings to OpenAI and validate HybridAIOutput."""
        client = self._get_client()
        model = self._settings.openai_model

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
            raise LLMTimeoutError("OpenAI hybrid review request timed out.") from exc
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
    def _parse_completion(completion: object) -> HybridAIOutput:
        choices = getattr(completion, "choices", None)
        if not choices:
            raise MalformedAIResponseError("AI response contained no choices.")

        message = getattr(choices[0], "message", None)
        refusal = getattr(message, "refusal", None) if message else None
        if refusal:
            raise MalformedAIResponseError("AI model refused the hybrid review request.")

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
            return HybridAIOutput.model_validate(parsed)
        except ValidationError as exc:
            raise MalformedAIResponseError(
                "AI response failed HybridAIOutput schema validation."
            ) from exc
