"""FastAPI dependency providers."""

from fastapi import Depends, Header

from app.core.config import Settings, get_settings
from app.core.exceptions import AuthUnauthorizedError
from app.schemas.auth import UserPublic
from app.services.advanced_llm_client import OpenAIAdvancedReviewClient
from app.services.advanced_review_service import AdvancedReviewService
from app.services.auth_service import AuthService
from app.services.auth_store import UserStore
from app.services.github_client import GitHubClient
from app.services.github_review_service import GitHubReviewService
from app.services.history_store import ReviewHistoryStore
from app.services.hybrid_llm_client import OpenAIHybridReviewClient
from app.services.hybrid_review_service import HybridReviewService
from app.services.llm_client import OpenAICodeReviewClient
from app.services.review_service import ReviewService
from app.services.static_analysis_service import StaticAnalysisService


def get_llm_client(
    settings: Settings = Depends(get_settings),
) -> OpenAICodeReviewClient:
    """Provide an OpenAI code review client configured from application settings."""
    return OpenAICodeReviewClient(settings=settings)


def get_review_service(
    settings: Settings = Depends(get_settings),
    llm_client: OpenAICodeReviewClient = Depends(get_llm_client),
) -> ReviewService:
    """Provide a ReviewService instance for API route handlers."""
    return ReviewService(llm_client=llm_client, settings=settings)


def get_static_analysis_service(
    settings: Settings = Depends(get_settings),
) -> StaticAnalysisService:
    """Provide a StaticAnalysisService instance for deterministic analysis routes."""
    return StaticAnalysisService(settings=settings)


def get_hybrid_llm_client(
    settings: Settings = Depends(get_settings),
) -> OpenAIHybridReviewClient:
    """Provide an OpenAI hybrid code review client."""
    return OpenAIHybridReviewClient(settings=settings)


def get_hybrid_review_service(
    settings: Settings = Depends(get_settings),
    static_service: StaticAnalysisService = Depends(get_static_analysis_service),
    hybrid_llm_client: OpenAIHybridReviewClient = Depends(get_hybrid_llm_client),
) -> HybridReviewService:
    """Provide a HybridReviewService instance for consolidated review routes."""
    return HybridReviewService(
        settings=settings,
        static_service=static_service,
        hybrid_llm_client=hybrid_llm_client,
    )


def get_github_client(
    settings: Settings = Depends(get_settings),
) -> GitHubClient:
    """Provide a GitHub REST API client."""
    return GitHubClient(settings=settings)


def get_github_review_service(
    settings: Settings = Depends(get_settings),
    github_client: GitHubClient = Depends(get_github_client),
    hybrid_review_service: HybridReviewService = Depends(get_hybrid_review_service),
) -> GitHubReviewService:
    """Provide a GitHubReviewService instance for repository review routes."""
    return GitHubReviewService(
        settings=settings,
        github_client=github_client,
        hybrid_review_service=hybrid_review_service,
    )


def get_advanced_llm_client(
    settings: Settings = Depends(get_settings),
) -> OpenAIAdvancedReviewClient:
    """Provide an OpenAI advanced code review client."""
    return OpenAIAdvancedReviewClient(settings=settings)


def get_advanced_review_service(
    settings: Settings = Depends(get_settings),
    static_service: StaticAnalysisService = Depends(get_static_analysis_service),
    advanced_llm_client: OpenAIAdvancedReviewClient = Depends(get_advanced_llm_client),
) -> AdvancedReviewService:
    """Provide an AdvancedReviewService instance for Phase 5 routes."""
    return AdvancedReviewService(
        settings=settings,
        static_service=static_service,
        advanced_llm_client=advanced_llm_client,
    )


def get_history_store(
    settings: Settings = Depends(get_settings),
) -> ReviewHistoryStore:
    """Provide the JSON-backed ReviewHistoryStore."""
    return ReviewHistoryStore(file_path=settings.history_file_path)


def get_user_store(
    settings: Settings = Depends(get_settings),
) -> UserStore:
    """Provide the JSON-backed UserStore."""
    return UserStore(file_path=settings.auth_users_file_path)


def get_auth_service(
    settings: Settings = Depends(get_settings),
    user_store: UserStore = Depends(get_user_store),
) -> AuthService:
    """Provide AuthService for registration, login, and token verification."""
    auth_service = AuthService(settings=settings, user_store=user_store)
    auth_service.ensure_demo_account()
    return auth_service


def get_current_user(
    authorization: str | None = Header(default=None),
    auth_service: AuthService = Depends(get_auth_service),
) -> UserPublic:
    """Validate Bearer token from Authorization header and return UserPublic."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise AuthUnauthorizedError("Missing or invalid Authorization header.")
    token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise AuthUnauthorizedError("Empty bearer token.")
    return auth_service.verify_token(token)
