"""Public GitHub repository code review API endpoints."""

from fastapi import APIRouter, Depends, status

from app.api.dependencies import get_github_review_service, get_history_store
from app.schemas.github_review import (
    GitHubCommitRequest,
    GitHubCommitResponse,
    GitHubFilesRequest,
    GitHubFilesResponse,
    GitHubReviewRequest,
    GitHubReviewResponse,
)
from app.services.github_review_service import GitHubReviewService
from app.services.history_store import ReviewHistoryStore

router = APIRouter(prefix="/api/v1", tags=["github-review"])


@router.post(
    "/github-review/files",
    response_model=GitHubFilesResponse,
    status_code=status.HTTP_200_OK,
    summary="List supported Python files in a public GitHub repository",
)
async def github_list_files(
    payload: GitHubFilesRequest,
    service: GitHubReviewService = Depends(get_github_review_service),
) -> GitHubFilesResponse:
    """Fetch repository metadata and supported Python file paths for selection."""
    return await service.list_repository_files(payload)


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
    history_store: ReviewHistoryStore = Depends(get_history_store),
) -> GitHubReviewResponse:
    """Analyze a public GitHub repository and return a consolidated report."""
    result = await service.review_repository(payload)
    history_store.save(
        review_type="GitHub Repository",
        target=result.repository.full_name,
        quality_score=result.overall_quality_score,
        total_findings=result.total_findings,
        report=result.model_dump(),
    )
    return result


@router.post(
    "/github-review/commit",
    response_model=GitHubCommitResponse,
    status_code=status.HTTP_200_OK,
    summary="Commit and push corrected code to a GitHub repository",
)
async def github_commit_fix(
    payload: GitHubCommitRequest,
    service: GitHubReviewService = Depends(get_github_review_service),
) -> GitHubCommitResponse:
    """Commit and push suggested fixes to the target GitHub repository."""
    return await service.commit_file_fix(payload)
