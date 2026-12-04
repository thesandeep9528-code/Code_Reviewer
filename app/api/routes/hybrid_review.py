"""Hybrid (static + AI) code review API endpoint."""

from fastapi import APIRouter, Depends, status

from app.api.dependencies import get_history_store, get_hybrid_review_service
from app.schemas.hybrid_review import HybridReviewRequest, HybridReviewResponse
from app.services.history_store import ReviewHistoryStore
from app.services.hybrid_review_service import HybridReviewService

router = APIRouter(prefix="/api/v1", tags=["hybrid-review"])


@router.post(
    "/hybrid-review",
    response_model=HybridReviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Run consolidated static + AI Python code review",
    description=(
        "Runs Pylint, Bandit, and AST static analysis, enriches findings with "
        "AI verification and logical/edge-case analysis, deduplicates overlaps, "
        "preserves finding provenance, and computes a deterministic quality score."
    ),
)
async def hybrid_review_code(
    payload: HybridReviewRequest,
    service: HybridReviewService = Depends(get_hybrid_review_service),
    history_store: ReviewHistoryStore = Depends(get_history_store),
) -> HybridReviewResponse:
    """Execute the consolidated Phase 3 hybrid code review."""
    result = await service.review_code(payload)
    history_store.save(
        review_type="Hybrid Review",
        target=payload.filename or "direct_snippet",
        language=payload.language,
        quality_score=result.quality_score,
        total_findings=result.total_findings,
        report=result.model_dump(),
    )
    return result
