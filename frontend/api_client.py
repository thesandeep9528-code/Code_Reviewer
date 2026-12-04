"""In-process HTTP adapter for calling the FastAPI app from Streamlit."""

import asyncio
from typing import Any

import httpx


def request_local_api(
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 300.0,
) -> httpx.Response:
    """Send an ASGI request directly to FastAPI without opening a network port."""
    from app.main import app as fastapi_app

    async def send_request() -> httpx.Response:
        transport = httpx.ASGITransport(app=fastapi_app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://streamlit.local",
            timeout=timeout,
        ) as client:
            return await client.request(
                method,
                path,
                json=payload,
                headers=headers,
            )

    return asyncio.run(send_request())
