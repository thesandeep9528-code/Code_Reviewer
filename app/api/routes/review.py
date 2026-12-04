"""Code review API endpoints."""

from fastapi import APIRouter, Depends, status

from app.api.dependencies import get_review_service
from app.schemas.review import CodeReviewRequest, CodeReviewResponse
from app.services.review_service import ReviewService

router = APIRouter(prefix="/api/v1", tags=["review"])


@router.post(
    "/review",
    response_model=CodeReviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Review Python source code",
    description=(
        "Submit Python source code for AI-powered static code review. "
        "Submitted code is never executed."
    ),
)
async def review_code(
    payload: CodeReviewRequest,
    review_service: ReviewService = Depends(get_review_service),
) -> CodeReviewResponse:
    """Analyze Python source code and return structured review findings."""
    return await review_service.review_code(payload)
