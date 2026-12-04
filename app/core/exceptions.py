"""Domain-specific exceptions for CodeReviewer AI."""


class CodeReviewerError(Exception):
    """Base exception for application errors."""

    status_code: int = 500
    error_code: str = "internal_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ConfigurationError(CodeReviewerError):
    """Raised when required server configuration is missing or invalid."""

    status_code = 503
    error_code = "configuration_error"


class PayloadTooLargeError(CodeReviewerError):
    """Raised when submitted code exceeds the configured size limit."""

    status_code = 422
    error_code = "code_too_large"


class LLMTimeoutError(CodeReviewerError):
    """Raised when the upstream LLM request times out."""

    status_code = 504
    error_code = "llm_timeout"


class LLMRateLimitError(CodeReviewerError):
    """Raised when the upstream LLM provider rejects requests due to rate limits."""

    status_code = 429
    error_code = "llm_rate_limit"


class LLMAuthenticationError(CodeReviewerError):
    """Raised when upstream LLM authentication or authorization fails."""

    status_code = 502
    error_code = "llm_authentication_error"


class LLMServiceError(CodeReviewerError):
    """Raised when the upstream LLM API fails unexpectedly."""

    status_code = 502
    error_code = "llm_service_error"


class MalformedAIResponseError(CodeReviewerError):
    """Raised when the LLM returns invalid JSON or fails schema validation."""

    status_code = 502
    error_code = "malformed_ai_response"
