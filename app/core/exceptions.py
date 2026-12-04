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


class GitHubRepositoryNotFoundError(CodeReviewerError):
    """Raised when the requested public GitHub repository does not exist."""

    status_code = 404
    error_code = "github_repo_not_found"


class GitHubRateLimitError(CodeReviewerError):
    """Raised when GitHub REST API rate limits are exceeded."""

    status_code = 429
    error_code = "github_rate_limit"


class GitHubInvalidSelectionError(CodeReviewerError):
    """Raised when selected repository files are unsupported or exceed limits."""

    status_code = 422
    error_code = "github_invalid_selection"


class GitHubServiceError(CodeReviewerError):
    """Raised when GitHub API communication fails or repository is unsupported."""

    status_code = 502
    error_code = "github_service_error"


class AuthConflictError(CodeReviewerError):
    """Raised when registering with an already existing username or email."""

    status_code = 409
    error_code = "auth_user_exists"


class AuthInvalidCredentialsError(CodeReviewerError):
    """Raised when login credentials are incorrect."""

    status_code = 401
    error_code = "auth_invalid_credentials"


class AuthUnauthorizedError(CodeReviewerError):
    """Raised when a bearer token is missing, invalid, or expired."""

    status_code = 401
    error_code = "auth_unauthorized"
