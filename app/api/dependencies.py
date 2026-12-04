"""FastAPI dependency providers."""

from fastapi import Depends

from app.core.config import Settings, get_settings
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
