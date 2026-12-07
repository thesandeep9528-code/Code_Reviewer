"""Shared test fixtures and mock helpers for CodeReviewer AI tests."""

import json
from collections.abc import AsyncIterator
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import httpx2
import pytest
import pytest_asyncio

from app.api.dependencies import get_llm_client
from app.core.languages import SUPPORTED_LANGUAGES
from app.core.config import Settings, get_settings
from app.main import create_app
from app.services.llm_client import OpenAICodeReviewClient


def make_chat_completion(content: str | None, refusal: str | None = None) -> object:
    """Build a minimal OpenAI ChatCompletion-like response object."""
    message = SimpleNamespace(content=content, refusal=refusal)
    choice = SimpleNamespace(message=message)
    return SimpleNamespace(choices=[choice])


def make_httpx2_request() -> httpx2.Request:
    """Create a dummy httpx2 Request for constructing OpenAI SDK exceptions."""
    return httpx2.Request("POST", "https://api.openai.com/v1/chat/completions")


def make_httpx2_response(status_code: int) -> httpx2.Response:
    """Create a dummy httpx2 Response for constructing OpenAI SDK status errors."""
    return httpx2.Response(status_code=status_code, request=make_httpx2_request())


@pytest.fixture
def test_settings(tmp_path: object) -> Settings:
    """Provide deterministic test settings without reading real secrets."""
    return Settings(
        app_name="CodeReviewer AI",
        app_env="test",
        log_level="WARNING",
        openai_api_key="sk-test-mock-key",
        openai_model="gpt-4o-mini",
        openai_timeout_seconds=10.0,
        openai_max_retries=0,
        max_code_length=50000,
        history_file_path=str(tmp_path) + "/test_history.json",
        auth_users_file_path=str(tmp_path) + "/test_users.json",
        auth_secret_key="test-secret-key-for-pytest",
    )


@pytest.fixture
def supported_language_review_cases() -> dict[str, tuple[str, int, str]]:
    """Provide one line-anchored replacement sample for every supported language."""
    cases = {
        "python": ("def f():\n    return 1\n", 2, "    return 2"),
        "javascript": (
            "function f() {\n  return 1;\n}\n",
            2,
            "  return 2;",
        ),
        "typescript": (
            "function f(): number {\n  return 1;\n}\n",
            2,
            "  return 2;",
        ),
        "java": (
            "class F {\n  int f() { return 1; }\n}\n",
            2,
            "  int f() { return 2; }",
        ),
        "cpp": (
            "int f() {\n  return 1;\n}\n",
            2,
            "  return 2;",
        ),
        "c": (
            "int f(void) {\n  return 1;\n}\n",
            2,
            "  return 2;",
        ),
        "go": (
            "package main\nfunc f() int {\n\treturn 1\n}\n",
            3,
            "\treturn 2",
        ),
        "rust": ("fn f() -> i32 {\n  1\n}\n", 2, "  2"),
    }
    assert set(cases) == set(SUPPORTED_LANGUAGES)
    return cases


@pytest.fixture
def multiline_language_review_cases() -> dict[str, tuple[str, int, str, str]]:
    """Provide exact multi-line source anchors and replacements for every language."""
    return {
        "python": (
            "def f():\n    value = 1\n    return value\n",
            2,
            "    value = 1\n    return value",
            "    return 2",
        ),
        "javascript": (
            "function f() {\n  const value = 1;\n  return value;\n}\n",
            2,
            "  const value = 1;\n  return value;",
            "  return 2;",
        ),
        "typescript": (
            "function f(): number {\n  const value = 1;\n  return value;\n}\n",
            2,
            "  const value = 1;\n  return value;",
            "  return 2;",
        ),
        "java": (
            "class F {\n  int f() {\n    int value = 1;\n    return value;\n  }\n}\n",
            3,
            "    int value = 1;\n    return value;",
            "    return 2;",
        ),
        "cpp": (
            "int f() {\n  int value = 1;\n  return value;\n}\n",
            2,
            "  int value = 1;\n  return value;",
            "  return 2;",
        ),
        "c": (
            "int f(void) {\n  int value = 1;\n  return value;\n}\n",
            2,
            "  int value = 1;\n  return value;",
            "  return 2;",
        ),
        "go": (
            "package main\nfunc f() int {\n\tvalue := 1\n\treturn value\n}\n",
            3,
            "\tvalue := 1\n\treturn value",
            "\treturn 2",
        ),
        "rust": (
            "fn f() -> i32 {\n  let value = 1;\n  value\n}\n",
            2,
            "  let value = 1;\n  value",
            "  2",
        ),
    }


@pytest.fixture
def mock_openai_sdk() -> MagicMock:
    """Provide a mocked AsyncOpenAI client with an async completions.create mock."""
    sdk_client = MagicMock()
    sdk_client.chat = MagicMock()
    sdk_client.chat.completions = MagicMock()
    sdk_client.chat.completions.create = AsyncMock()
    return sdk_client


@pytest_asyncio.fixture
async def api_client(
    test_settings: Settings, mock_openai_sdk: MagicMock
) -> AsyncIterator[httpx.AsyncClient]:
    """Provide an async HTTPX client wired to the mocked FastAPI app."""
    app = create_app()
    llm_client = OpenAICodeReviewClient(
        settings=test_settings,
        client=mock_openai_sdk,
    )
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_llm_client] = lambda: llm_client

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test"
    ) as client:
        yield client

    app.dependency_overrides.clear()


def valid_review_payload(**overrides: object) -> str:
    """Return a valid JSON string matching CodeReviewResponse."""
    payload: dict[str, object] = {
        "summary": "Clean and readable function with type hints.",
        "quality_score": 95,
        "issues": [],
        "improved_code": "def add(a: int, b: int) -> int:\n    return a + b\n",
    }
    payload.update(overrides)
    return json.dumps(payload)
