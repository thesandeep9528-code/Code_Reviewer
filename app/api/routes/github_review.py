"""Public GitHub repository code review API endpoint."""

from fastapi import APIRouter, Depends, status

from app.api.dependencies import get_github_review_service
from app.schemas.github_review import (
    GitHubReviewRequest,
    GitHubReviewResponse,
)
from app.services.github_review_service import GitHubReviewService

router = APIRouter(prefix="/api/v1", tags=["github-review"])


@router.post(
    "/github-review",
    response_model=GitHubReviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Review Python files in a public GitHub repository",
    description=(
        "Fetches public repository metadata and file tree via GitHub REST API, "
        "filters supported Python files, and runs the hybrid review engine on "
        "selected files without executing repository code."
    ),
)
async def github_review_repository(
    payload: GitHubReviewRequest,
    service: GitHubReviewService = Depends(get_github_review_service),
) -> GitHubReviewResponse:
    """Analyze a public GitHub repository and return a consolidated report."""
    return await service.review_repository(payload)
