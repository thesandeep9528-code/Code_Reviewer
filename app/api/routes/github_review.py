"""Public GitHub repository code review API endpoints."""

from fastapi import APIRouter, Depends, status

from app.api.dependencies import get_github_review_service, get_history_store
from app.schemas.github_review import (
    GitHubCommitRequest,
    GitHubCommitResponse,
    GitHubFilesRequest,
    GitHubFilesResponse,
    GitHubInspectRequest,
    GitHubInspectResponse,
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
    summary="List supported source files in a public GitHub repository",
)
async def github_list_files(
    payload: GitHubFilesRequest,
    service: GitHubReviewService = Depends(get_github_review_service),
) -> GitHubFilesResponse:
    """Fetch repository metadata and supported source paths for selection."""
    return await service.list_repository_files(payload)


@router.post(
    "/github-review/inspect",
    response_model=GitHubInspectResponse,
    status_code=status.HTTP_200_OK,
    summary="Inspect selected GitHub files before review",
)
async def github_inspect_files(
    payload: GitHubInspectRequest,
    service: GitHubReviewService = Depends(get_github_review_service),
) -> GitHubInspectResponse:
    """Fetch selected source files and detect their languages before review."""
    return await service.inspect_repository_files(payload)


@router.post(
    "/github-review",
    response_model=GitHubReviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Review supported-language files in a public GitHub repository",
    description=(
        "Fetches public repository metadata and file tree via GitHub REST API, "
        "filters supported-language files, and runs the hybrid review engine on "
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
