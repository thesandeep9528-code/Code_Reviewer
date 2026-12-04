"""Automated API tests for the CodeReviewer AI FastAPI backend."""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import openai

from app.api.dependencies import get_llm_client
from app.core.config import Settings, get_settings
from app.main import create_app
from app.services.llm_client import OpenAICodeReviewClient
from tests.conftest import (
    make_chat_completion,
    make_httpx2_request,
    make_httpx2_response,
    valid_review_payload,
)


async def test_health_check(api_client: httpx.AsyncClient) -> None:
    """Health endpoint returns service availability metadata."""
    response = await api_client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "CodeReviewer AI"}


async def test_review_valid_python_code(
    api_client: httpx.AsyncClient, mock_openai_sdk: MagicMock
) -> None:
    """Valid Python code returns a validated structured review response."""
    mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
        valid_review_payload()
    )

    response = await api_client.post(
        "/api/v1/review",
        json={
            "code": "def add(a: int, b: int) -> int:\n    return a + b\n",
            "language": "Python",
            "filename": "math_utils.py",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["quality_score"] == 95
    assert body["issues"] == []
    assert "def add" in body["improved_code"]
    mock_openai_sdk.chat.completions.create.assert_awaited_once()


async def test_review_code_with_logical_bugs(
    api_client: httpx.AsyncClient, mock_openai_sdk: MagicMock
) -> None:
    """Code containing logical bugs returns categorized, line-referenced issues."""
    buggy_code = (
        "def calculate_average(numbers):\n"
        "    total = 0\n"
        "    for i in range(1, len(numbers)):\n"
        "        total += numbers[i]\n"
        "    return total / len(numbers)\n"
    )
    expected_issues = [
        {
            "severity": "High",
            "category": "Logical Bug",
            "line_number": 3,
            "explanation": "Loop starts at index 1, skipping the first element.",
            "suggested_fix": "Iterate directly over numbers or start range at 0.",
        },
        {
            "severity": "High",
            "category": "Runtime Error",
            "line_number": 5,
            "explanation": "Dividing by len(numbers) raises ZeroDivisionError when empty.",
            "suggested_fix": "Guard against an empty sequence before dividing.",
        },
    ]
    improved = (
        "def calculate_average(numbers: list[float]) -> float:\n"
        "    if not numbers:\n"
        "        raise ValueError('numbers must not be empty')\n"
        "    return sum(numbers) / len(numbers)\n"
    )
    mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
        valid_review_payload(
            summary="Detected an off-by-one loop bug and an empty-list division error.",
            quality_score=45,
            issues=expected_issues,
            improved_code=improved,
        )
    )

    response = await api_client.post("/api/v1/review", json={"code": buggy_code})

    assert response.status_code == 200
    body = response.json()
    assert body["quality_score"] == 45
    assert len(body["issues"]) == 2
    assert body["issues"][0]["severity"] == "High"
    assert body["issues"][0]["category"] == "Logical Bug"
    assert body["issues"][0]["line_number"] == 3
    assert body["issues"][1]["category"] == "Runtime Error"
    assert "if not numbers:" in body["improved_code"]


async def test_submitted_code_is_never_executed(
    api_client: httpx.AsyncClient, mock_openai_sdk: MagicMock
) -> None:
    """Dangerous code like SystemExit or eval is analyzed as text, never executed."""
    mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
        valid_review_payload(
            summary="Code terminates process immediately and uses unsafe eval.",
            quality_score=10,
            issues=[
                {
                    "severity": "Critical",
                    "category": "Security",
                    "line_number": 2,
                    "explanation": "eval executes arbitrary input.",
                    "suggested_fix": "Use ast.literal_eval or explicit parsing.",
                }
            ],
            improved_code="import ast\nresult = ast.literal_eval(user_input)\n",
        )
    )

    dangerous_code = "raise SystemExit('must not execute')\neval(user_input)\n"
    response = await api_client.post("/api/v1/review", json={"code": dangerous_code})

    assert response.status_code == 200
    assert response.json()["issues"][0]["severity"] == "Critical"


async def test_empty_and_whitespace_code_rejected(
    api_client: httpx.AsyncClient, mock_openai_sdk: MagicMock
) -> None:
    """Empty or whitespace-only code returns 422 without calling the LLM."""
    for empty_payload in ({"code": ""}, {"code": "   \n\t  "}):
        response = await api_client.post("/api/v1/review", json=empty_payload)
        assert response.status_code == 422

    mock_openai_sdk.chat.completions.create.assert_not_called()


async def test_invalid_requests_rejected(
    api_client: httpx.AsyncClient, mock_openai_sdk: MagicMock
) -> None:
    """Missing fields, wrong types, unsupported languages, and invalid JSON fail validation."""
    invalid_payloads = [
        {},
        {"code": 12345},
        {"code": "console.log('hi');", "language": "javascript"},
        {"code": "print('hi')", "language": ""},
    ]
    for payload in invalid_payloads:
        response = await api_client.post("/api/v1/review", json=payload)
        assert response.status_code == 422

    raw_response = await api_client.post(
        "/api/v1/review",
        content="{invalid json",
        headers={"Content-Type": "application/json"},
    )
    assert raw_response.status_code == 422
    mock_openai_sdk.chat.completions.create.assert_not_called()


async def test_oversized_code_rejected(mock_openai_sdk: MagicMock) -> None:
    """Code exceeding MAX_CODE_LENGTH is rejected cleanly with 422."""
    small_limit_settings = Settings(
        openai_api_key="sk-test",
        max_code_length=100,
    )
    app = create_app()
    llm_client = OpenAICodeReviewClient(
        settings=small_limit_settings, client=mock_openai_sdk
    )
    app.dependency_overrides[get_settings] = lambda: small_limit_settings
    app.dependency_overrides[get_llm_client] = lambda: llm_client

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test"
    ) as client:
        response = await client.post(
            "/api/v1/review", json={"code": "x = 1\n" * 30}
        )

    assert response.status_code == 422
    assert response.json()["error_code"] == "code_too_large"
    mock_openai_sdk.chat.completions.create.assert_not_called()


async def test_malformed_ai_responses_handled_gracefully(
    api_client: httpx.AsyncClient, mock_openai_sdk: MagicMock
) -> None:
    """Non-JSON, invalid schema, empty choices, and refusal payloads return HTTP 502."""
    malformed_completions = [
        make_chat_completion("Not valid JSON at all"),
        make_chat_completion(json.dumps(["unexpected", "list"])),
        make_chat_completion(json.dumps({"summary": "Missing other required fields"})),
        make_chat_completion(valid_review_payload(quality_score=150)),
        make_chat_completion(
            valid_review_payload(
                issues=[
                    {
                        "severity": "Blocker",
                        "category": "Logical Bug",
                        "line_number": 1,
                        "explanation": "Invalid severity enum.",
                        "suggested_fix": "Fix it.",
                    }
                ]
            )
        ),
        make_chat_completion(None),
        make_chat_completion(None, refusal="Refused by safety filter"),
        SimpleNamespace(choices=[]),
    ]

    for completion in malformed_completions:
        mock_openai_sdk.chat.completions.create.return_value = completion
        response = await api_client.post("/api/v1/review", json={"code": "x = 1\n"})
        assert response.status_code == 502
        assert response.json()["error_code"] == "malformed_ai_response"


async def test_openai_timeout_error_returns_504(
    api_client: httpx.AsyncClient, mock_openai_sdk: MagicMock
) -> None:
    """OpenAI APITimeoutError maps to HTTP 504."""
    mock_openai_sdk.chat.completions.create.side_effect = openai.APITimeoutError(
        request=make_httpx2_request()
    )

    response = await api_client.post("/api/v1/review", json={"code": "x = 1\n"})
    assert response.status_code == 504
    assert response.json()["error_code"] == "llm_timeout"


async def test_openai_rate_limit_error_returns_429(
    api_client: httpx.AsyncClient, mock_openai_sdk: MagicMock
) -> None:
    """OpenAI RateLimitError maps to HTTP 429."""
    mock_openai_sdk.chat.completions.create.side_effect = openai.RateLimitError(
        message="Rate limit reached",
        response=make_httpx2_response(429),
        body=None,
    )

    response = await api_client.post("/api/v1/review", json={"code": "x = 1\n"})
    assert response.status_code == 429
    assert response.json()["error_code"] == "llm_rate_limit"


async def test_openai_authentication_error_returns_502(
    api_client: httpx.AsyncClient, mock_openai_sdk: MagicMock
) -> None:
    """OpenAI AuthenticationError maps to HTTP 502 without leaking credentials."""
    mock_openai_sdk.chat.completions.create.side_effect = (
        openai.AuthenticationError(
            message="Invalid API key",
            response=make_httpx2_response(401),
            body=None,
        )
    )

    response = await api_client.post("/api/v1/review", json={"code": "x = 1\n"})
    assert response.status_code == 502
    assert response.json()["error_code"] == "llm_authentication_error"


async def test_openai_connection_error_returns_502(
    api_client: httpx.AsyncClient, mock_openai_sdk: MagicMock
) -> None:
    """OpenAI APIConnectionError maps to HTTP 502."""
    mock_openai_sdk.chat.completions.create.side_effect = (
        openai.APIConnectionError(request=make_httpx2_request())
    )

    response = await api_client.post("/api/v1/review", json={"code": "x = 1\n"})
    assert response.status_code == 502
    assert response.json()["error_code"] == "llm_service_error"


async def test_missing_api_key_returns_503() -> None:
    """Requests fail cleanly with 503 when OPENAI_API_KEY is not configured."""
    missing_key_settings = Settings(openai_api_key=None)
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: missing_key_settings

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test"
    ) as client:
        response = await client.post("/api/v1/review", json={"code": "x = 1\n"})

    assert response.status_code == 503
    assert response.json()["error_code"] == "configuration_error"
