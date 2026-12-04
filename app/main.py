"""FastAPI application entrypoint for CodeReviewer AI."""

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.routes.advanced_review import router as advanced_review_router
from app.api.routes.auth import router as auth_router
from app.api.routes.github_review import router as github_review_router
from app.api.routes.health import router as health_router
from app.api.routes.history import router as history_router
from app.api.routes.hybrid_review import router as hybrid_review_router
from app.api.routes.review import router as review_router
from app.api.routes.static_review import router as static_review_router
from app.core.config import get_settings
from app.core.exceptions import CodeReviewerError
from app.core.logging import configure_logging

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = get_settings()
    configure_logging(settings.log_level)

    application = FastAPI(
        title=settings.app_name,
        description="Phase 1 AI-powered Python code review backend.",
        version="0.1.0",
    )

    application.include_router(health_router)
    application.include_router(auth_router)
    application.include_router(review_router)
    application.include_router(static_review_router)
    application.include_router(hybrid_review_router)
    application.include_router(github_review_router)
    application.include_router(advanced_review_router)
    application.include_router(history_router)

    @application.exception_handler(CodeReviewerError)
    async def handle_domain_error(
        request: Request, exc: CodeReviewerError
    ) -> JSONResponse:
        logger.warning(
            "Domain error on %s %s: [%s] %s",
            request.method,
            request.url.path,
            exc.error_code,
            exc.message,
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error_code": exc.error_code,
                "detail": exc.message,
            },
        )

    @application.exception_handler(Exception)
    async def handle_unexpected_error(
        request: Request, exc: Exception
    ) -> JSONResponse:
        logger.exception(
            "Unhandled error on %s %s", request.method, request.url.path
        )
        return JSONResponse(
            status_code=500,
            content={
                "error_code": "internal_server_error",
                "detail": "An unexpected internal error occurred.",
            },
        )

    return application


app = create_app()
