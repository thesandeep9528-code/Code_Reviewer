"""Review history API endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import get_history_store
from app.services.history_store import (
    ReviewHistoryEntry,
    ReviewHistoryStore,
    ReviewHistorySummary,
)

router = APIRouter(prefix="/api/v1/history", tags=["history"])


@router.get(
    "",
    response_model=list[ReviewHistorySummary],
    status_code=status.HTTP_200_OK,
    summary="List previously saved code reviews",
)
async def list_review_history(
    store: ReviewHistoryStore = Depends(get_history_store),
) -> list[ReviewHistorySummary]:
    """Return previously saved review summaries newest-first."""
    return store.list_summaries()


@router.get(
    "/{review_id}",
    response_model=ReviewHistoryEntry,
    status_code=status.HTTP_200_OK,
    summary="Get a saved review report by ID",
)
async def get_review_history_item(
    review_id: str,
    store: ReviewHistoryStore = Depends(get_history_store),
) -> ReviewHistoryEntry:
    """Retrieve a full saved review report."""
    entry = store.get_by_id(review_id)
    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Review history entry '{review_id}' not found.",
        )
    return entry
