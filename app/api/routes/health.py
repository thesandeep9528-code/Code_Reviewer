"""Health check endpoint."""

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings

router = APIRouter(tags=["health"])


@router.get("/health", summary="Service health check")
async def health_check(
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    """Return basic service availability metadata."""
    return {
        "status": "ok",
        "service": settings.app_name,
    }
