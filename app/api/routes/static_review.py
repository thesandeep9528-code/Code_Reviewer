"""Deterministic static code analysis API endpoints."""

from fastapi import APIRouter, Depends, status

from app.api.dependencies import get_static_analysis_service
from app.schemas.static_analysis import (
    StaticAnalysisRequest,
    StaticAnalysisResponse,
)
from app.services.static_analysis_service import StaticAnalysisService

router = APIRouter(prefix="/api/v1", tags=["static-analysis"])


@router.post(
    "/static-review",
    response_model=StaticAnalysisResponse,
    status_code=status.HTTP_200_OK,
    summary="Run deterministic static analysis on source code",
    description=(
        "Analyzes supported source code without executing it. Python uses AST, "
        "Pylint, and Bandit; other registered languages use deterministic pattern checks."
    ),
)
async def static_review_code(
    payload: StaticAnalysisRequest,
    service: StaticAnalysisService = Depends(get_static_analysis_service),
) -> StaticAnalysisResponse:
    """Run the analyzers for the submitted language and return normalized findings."""
    return await service.analyze_code(payload)
