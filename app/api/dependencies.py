"""FastAPI dependency providers."""

from fastapi import Depends

from app.core.config import Settings, get_settings
from app.services.advanced_llm_client import OpenAIAdvancedReviewClient
from app.services.advanced_review_service import AdvancedReviewService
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
