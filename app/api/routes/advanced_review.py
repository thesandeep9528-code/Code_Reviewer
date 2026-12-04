"""Phase 5 advanced code review API endpoint."""

from fastapi import APIRouter, Depends, status

from app.api.dependencies import get_advanced_review_service
from app.schemas.advanced_review import (
    AdvancedReviewRequest,
    AdvancedReviewResponse,
)
from app.services.advanced_review_service import AdvancedReviewService

router = APIRouter(prefix="/api/v1", tags=["advanced-review"])


@router.post(
    "/advanced-review",
    response_model=AdvancedReviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Run advanced Python code review",
    description=(
        "Performs deep static + AI analysis covering performance, code duplication, "
        "edge cases, before/after comparison, and multi-dimensional quality scoring "
        "without executing submitted code."
    ),
)
async def advanced_review_code(
    payload: AdvancedReviewRequest,
    service: AdvancedReviewService = Depends(get_advanced_review_service),
) -> AdvancedReviewResponse:
    """Execute the Phase 5 advanced code review."""
    return await service.review_code(payload)
