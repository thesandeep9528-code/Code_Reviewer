"""Mocked integration tests for Phase 4 GitHub Repository Integration."""

import base64
from collections.abc import AsyncIterator
import json
from unittest.mock import MagicMock

import httpx
import pytest_asyncio

from app.api.dependencies import get_github_client, get_hybrid_llm_client
from app.core.config import Settings, get_settings
from app.main import create_app
from app.services.github_client import GitHubClient
from app.services.github_review_service import clear_github_repo_cache
from app.services.hybrid_llm_client import OpenAIHybridReviewClient
from tests.conftest import make_chat_completion


def _b64(text: str) -> str:
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def _build_github_transport(
    routes: dict[str, tuple[int, dict[str, object], dict[str, str] | None]]
) -> httpx.MockTransport:
    """Create a deterministic MockTransport for GitHub REST API requests."""

    def handler(request: httpx.Request) -> httpx.Response:
        key = str(request.url)
        if key in routes:
            status_code, body, extra_headers = routes[key]
            return httpx.Response(
                status_code=status_code,
                json=body,
                headers=extra_headers or {},
            )
        return httpx.Response(status_code=404, json={"message": "Not Found"})

    return httpx.MockTransport(handler)


@pytest_asyncio.fixture
async def github_test_setup(
    test_settings: Settings, mock_openai_sdk: MagicMock
) -> AsyncIterator[tuple[httpx.AsyncClient, dict[str, tuple[int, dict[str, object], dict[str, str] | None]]]]:
    """Provide an async FastAPI client with mutable GitHub mock routes and mocked LLM."""
    routes: dict[str, tuple[int, dict[str, object], dict[str, str] | None]] = {}
    transport = _build_github_transport(routes)
    gh_http = httpx.AsyncClient(transport=transport)

    app = create_app()
    gh_client = GitHubClient(settings=test_settings, http_client=gh_http)
    hybrid_client = OpenAIHybridReviewClient(
        settings=test_settings, client=mock_openai_sdk
    )
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_github_client] = lambda: gh_client
    app.dependency_overrides[get_hybrid_llm_client] = lambda: hybrid_client

    clear_github_repo_cache()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client, routes

    clear_github_repo_cache()
    await gh_http.aclose()
    app.dependency_overrides.clear()


def _mock_ai_ok(mock_openai_sdk: MagicMock, improved: str = "x = 1\n") -> None:
    mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
        json.dumps(
            {
                "summary": "File reviewed successfully.",
                "static_assessments": [],
                "additional_findings": [],
                "improved_code": improved,
            }
        )
    )


async def test_github_invalid_urls_rejected(
    github_test_setup: tuple[httpx.AsyncClient, dict],
) -> None:
    """Invalid, non-HTTPS, or non-GitHub repository URLs return 422."""
    client, _ = github_test_setup
    invalid_urls = [
        "",
        "http://github.com/owner/repo",
        "https://gitlab.com/owner/repo",
        "https://github.com/owner",
        "https://github.com/owner/repo/blob/main/app.py",
        "not-a-url",
    ]
    for url in invalid_urls:
        response = await client.post(
            "/api/v1/github-review", json={"repo_url": url}
        )
        assert response.status_code == 422


async def test_github_missing_repository_returns_404(
    github_test_setup: tuple[httpx.AsyncClient, dict],
) -> None:
    """Missing public repository returns HTTP 404."""
    client, _ = github_test_setup
    response = await client.post(
        "/api/v1/github-review",
        json={"repo_url": "https://github.com/octocat/does-not-exist"},
    )
    assert response.status_code == 404
    assert response.json()["error_code"] == "github_repo_not_found"


async def test_github_rate_limit_returns_429(
    github_test_setup: tuple[httpx.AsyncClient, dict],
) -> None:
    """GitHub 403/429 rate-limit response maps to HTTP 429."""
    client, routes = github_test_setup
    routes["https://api.github.com/repos/octocat/sample"] = (
        403,
        {"message": "API rate limit exceeded"},
        {"X-RateLimit-Remaining": "0"},
    )

    response = await client.post(
        "/api/v1/github-review",
        json={"repo_url": "https://github.com/octocat/sample"},
    )
    assert response.status_code == 429
    assert response.json()["error_code"] == "github_rate_limit"


async def test_github_private_repository_rejected(
    github_test_setup: tuple[httpx.AsyncClient, dict],
) -> None:
    """Private repositories are rejected in Phase 4."""
    client, routes = github_test_setup
    routes["https://api.github.com/repos/octocat/secret-repo"] = (
        200,
        {
            "name": "secret-repo",
            "full_name": "octocat/secret-repo",
            "html_url": "https://github.com/octocat/secret-repo",
            "default_branch": "main",
            "private": True,
        },
        None,
    )

    response = await client.post(
        "/api/v1/github-review",
        json={"repo_url": "https://github.com/octocat/secret-repo"},
    )
    assert response.status_code == 502
    assert response.json()["error_code"] == "github_service_error"


async def test_github_review_filters_ignores_and_aggregates(
    github_test_setup: tuple[httpx.AsyncClient, dict],
    mock_openai_sdk: MagicMock,
) -> None:
    """Filters venv/node_modules/.git/cache/build/non-py/large files and reviews Python files."""
    client, routes = github_test_setup
    _mock_ai_ok(mock_openai_sdk)

    routes["https://api.github.com/repos/octocat/pyrepo"] = (
        200,
        {
            "name": "pyrepo",
            "full_name": "octocat/pyrepo",
            "html_url": "https://github.com/octocat/pyrepo",
            "default_branch": "main",
            "description": "Demo Python repo",
            "private": False,
        },
        None,
    )
    routes["https://api.github.com/repos/octocat/pyrepo/git/trees/main?recursive=1"] = (
        200,
        {
            "tree": [
                {"path": "src/app.py", "type": "blob", "size": 120},
                {"path": "src/utils.py", "type": "blob", "size": 90},
                {"path": ".venv/lib/site.py", "type": "blob", "size": 100},
                {"path": "node_modules/pkg/index.py", "type": "blob", "size": 100},
                {"path": ".git/hooks/pre-commit.py", "type": "blob", "size": 100},
                {"path": "__pycache__/app.cpython-314.pyc", "type": "blob", "size": 100},
                {"path": "build/lib/app.py", "type": "blob", "size": 100},
                {"path": "proto/schema_pb2.py", "type": "blob", "size": 500},
                {"path": "src/huge.py", "type": "blob", "size": 250000},
                {"path": "README.md", "type": "blob", "size": 50},
                {"path": "assets/logo.png", "type": "blob", "size": 1000},
            ]
        },
        None,
    )
    routes["https://api.github.com/repos/octocat/pyrepo/contents/src/app.py?ref=main"] = (
        200,
        {
            "type": "file",
            "encoding": "base64",
            "content": _b64('"""App."""\n\nimport os\n\n\ndef run() -> int:\n    """Run."""\n    return 1\n'),
        },
        None,
    )
    routes["https://api.github.com/repos/octocat/pyrepo/contents/src/utils.py?ref=main"] = (
        200,
        {
            "type": "file",
            "encoding": "base64",
            "content": _b64('"""Utils."""\n\n\ndef add(a: int, b: int) -> int:\n    """Add."""\n    return a + b\n'),
        },
        None,
    )

    response = await client.post(
        "/api/v1/github-review",
        json={"repo_url": "https://github.com/octocat/pyrepo.git"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["repository"]["full_name"] == "octocat/pyrepo"
    assert body["total_supported_files"] == 2
    assert body["supported_files"] == ["src/app.py", "src/utils.py"]
    assert body["files_analyzed"] == 2
    assert body["total_findings"] >= 1
    assert len(body["most_problematic_files"]) == 2
    assert body["most_problematic_files"][0]["file_path"] == "src/app.py"
    assert 0 <= body["overall_quality_score"] <= 100
    assert "octocat/pyrepo" in body["repository_summary"]


async def test_github_selected_files_and_unsupported_selection(
    github_test_setup: tuple[httpx.AsyncClient, dict],
    mock_openai_sdk: MagicMock,
) -> None:
    """User can select specific Python files; unsupported selections return 422."""
    client, routes = github_test_setup
    _mock_ai_ok(mock_openai_sdk)

    routes["https://api.github.com/repos/octocat/pyrepo"] = (
        200,
        {
            "name": "pyrepo",
            "full_name": "octocat/pyrepo",
            "html_url": "https://github.com/octocat/pyrepo",
            "default_branch": "main",
            "private": False,
        },
        None,
    )
    routes["https://api.github.com/repos/octocat/pyrepo/git/trees/main?recursive=1"] = (
        200,
        {
            "tree": [
                {"path": "a.py", "type": "blob", "size": 60},
                {"path": "b.py", "type": "blob", "size": 60},
                {"path": "README.md", "type": "blob", "size": 40},
            ]
        },
        None,
    )
    routes["https://api.github.com/repos/octocat/pyrepo/contents/b.py?ref=main"] = (
        200,
        {
            "type": "file",
            "encoding": "base64",
            "content": _b64('"""B."""\n\n\ndef ok() -> bool:\n    """Ok."""\n    return True\n'),
        },
        None,
    )

    ok_resp = await client.post(
        "/api/v1/github-review",
        json={
            "repo_url": "https://github.com/octocat/pyrepo",
            "selected_files": ["b.py"],
        },
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["files_analyzed"] == 1
    assert ok_resp.json()["file_results"][0]["file_path"] == "b.py"

    bad_resp = await client.post(
        "/api/v1/github-review",
        json={
            "repo_url": "https://github.com/octocat/pyrepo",
            "selected_files": ["README.md"],
        },
    )
    assert bad_resp.status_code == 422
    assert bad_resp.json()["error_code"] == "github_invalid_selection"


async def test_github_commit_fix_success_and_missing_token(
    github_test_setup: tuple[httpx.AsyncClient, dict],
) -> None:
    """POST /api/v1/github-review/commit updates file via GitHub Contents API."""
    client, routes = github_test_setup

    missing_resp = await client.post(
        "/api/v1/github-review/commit",
        json={
            "repo_url": "https://github.com/octocat/pyrepo",
            "file_path": "a.py",
            "branch": "main",
            "commit_message": "Fix issue in a.py",
            "updated_content": "def ok() -> bool:\n    return True\n",
        },
    )
    assert missing_resp.status_code == 503
    assert missing_resp.json()["error_code"] == "configuration_error"

    routes["https://api.github.com/repos/octocat/pyrepo/contents/a.py?ref=main"] = (
        200,
        {"type": "file", "sha": "abc123blobsha"},
        None,
    )
    routes["https://api.github.com/repos/octocat/pyrepo/contents/a.py"] = (
        200,
        {
            "commit": {
                "sha": "deadbeef1234",
                "html_url": "https://github.com/octocat/pyrepo/commit/deadbeef1234",
            }
        },
        None,
    )

    ok_resp = await client.post(
        "/api/v1/github-review/commit",
        json={
            "repo_url": "https://github.com/octocat/pyrepo",
            "file_path": "a.py",
            "branch": "main",
            "commit_message": "Fix issue in a.py",
            "updated_content": "def ok() -> bool:\n    return True\n",
            "github_token": "ghp_mock_token",
        },
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["commit_sha"] == "deadbeef1234"
    assert "deadbeef1234" in ok_resp.json()["commit_url"]


async def test_github_token_auth_header_and_no_leak(
    test_settings: Settings, mock_openai_sdk: MagicMock
) -> None:
    """GITHUB_TOKEN is sent as Bearer auth on public repo GETs and never leaked."""
    clear_github_repo_cache()
    captured_auth: list[str | None] = []
    secret_token = "ghp_super_secret_test_token_12345"
    authed_settings = test_settings.model_copy(update={"github_token": secret_token})

    def handler(request: httpx.Request) -> httpx.Response:
        captured_auth.append(request.headers.get("Authorization"))
        url = str(request.url)
        if url == "https://api.github.com/repos/octocat/authed":
            return httpx.Response(
                200,
                json={"full_name": "octocat/authed", "default_branch": "main", "private": False},
            )
        if url == "https://api.github.com/repos/octocat/authed/git/trees/main?recursive=1":
            return httpx.Response(
                200,
                json={"tree": [{"path": "app.py", "type": "blob", "size": 20}]},
            )
        return httpx.Response(
            429,
            json={"message": "API rate limit exceeded"},
            headers={"Retry-After": "45"},
        )

    gh_http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    app = create_app()
    gh_client = GitHubClient(settings=authed_settings, http_client=gh_http)
    hybrid_client = OpenAIHybridReviewClient(
        settings=authed_settings, client=mock_openai_sdk
    )
    app.dependency_overrides[get_settings] = lambda: authed_settings
    app.dependency_overrides[get_github_client] = lambda: gh_client
    app.dependency_overrides[get_hybrid_llm_client] = lambda: hybrid_client

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(
                "/api/v1/github-review/files",
                json={"repo_url": "https://github.com/octocat/authed"},
            )
            assert resp.status_code == 200
            assert captured_auth == [f"Bearer {secret_token}", f"Bearer {secret_token}"]
            assert secret_token not in resp.text

            inspect_resp = await client.post(
                "/api/v1/github-review/inspect",
                json={
                    "repo_url": "https://github.com/octocat/authed",
                    "selected_files": ["app.py"],
                },
            )
            assert inspect_resp.status_code == 429
            assert secret_token not in inspect_resp.text
    finally:
        clear_github_repo_cache()
        await gh_http.aclose()
        app.dependency_overrides.clear()


async def test_github_rate_limit_429_retry_after_and_reset_headers(
    github_test_setup: tuple[httpx.AsyncClient, dict],
) -> None:
    """HTTP 429 with Retry-After and 403 with X-RateLimit-Reset produce clear messages."""
    client, routes = github_test_setup

    routes["https://api.github.com/repos/octocat/limited"] = (
        429,
        {"message": "Too many requests"},
        {"Retry-After": "60"},
    )
    resp_429 = await client.post(
        "/api/v1/github-review/files",
        json={"repo_url": "https://github.com/octocat/limited"},
    )
    assert resp_429.status_code == 429
    body_429 = resp_429.json()
    assert body_429["error_code"] == "github_rate_limit"
    assert "Retry after 60 second(s)." in body_429["detail"]
    assert "GITHUB_TOKEN" in body_429["detail"]

    routes["https://api.github.com/repos/octocat/resetinfo"] = (
        403,
        {"message": "API rate limit exceeded"},
        {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1893456000"},
    )
    resp_403 = await client.post(
        "/api/v1/github-review/files",
        json={"repo_url": "https://github.com/octocat/resetinfo"},
    )
    assert resp_403.status_code == 429
    body_403 = resp_403.json()
    assert body_403["error_code"] == "github_rate_limit"
    assert "2030-01-01 00:00:00 UTC" in body_403["detail"]
    assert "GITHUB_TOKEN" in body_403["detail"]


async def test_github_rate_limit_429_short_retry_after_recovers(
    test_settings: Settings, mock_openai_sdk: MagicMock
) -> None:
    """Short Retry-After (<= 2s) on HTTP 429 retries once and succeeds."""
    clear_github_repo_cache()
    calls: dict[str, int] = {"repo": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://api.github.com/repos/octocat/retryok":
            calls["repo"] += 1
            if calls["repo"] == 1:
                return httpx.Response(
                    429,
                    json={"message": "Secondary rate limit"},
                    headers={"Retry-After": "1"},
                )
            return httpx.Response(
                200,
                json={"full_name": "octocat/retryok", "default_branch": "main", "private": False},
            )
        if url == "https://api.github.com/repos/octocat/retryok/git/trees/main?recursive=1":
            return httpx.Response(
                200,
                json={"tree": [{"path": "main.py", "type": "blob", "size": 10}]},
            )
        return httpx.Response(404, json={"message": "Not Found"})

    gh_http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    app = create_app()
    gh_client = GitHubClient(settings=test_settings, http_client=gh_http)
    hybrid_client = OpenAIHybridReviewClient(
        settings=test_settings, client=mock_openai_sdk
    )
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_github_client] = lambda: gh_client
    app.dependency_overrides[get_hybrid_llm_client] = lambda: hybrid_client

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(
                "/api/v1/github-review/files",
                json={"repo_url": "https://github.com/octocat/retryok"},
            )
            assert resp.status_code == 200
            assert calls["repo"] == 2
            assert resp.json()["supported_files"] == ["main.py"]
    finally:
        clear_github_repo_cache()
        await gh_http.aclose()
        app.dependency_overrides.clear()


async def test_github_repo_listing_and_file_content_cached(
    test_settings: Settings, mock_openai_sdk: MagicMock
) -> None:
    """Repo metadata, file tree, and inspected file contents are cached across endpoints."""
    clear_github_repo_cache()
    _mock_ai_ok(mock_openai_sdk, improved="def add(a: int, b: int) -> int:\n    return a + b\n")
    call_counts: dict[str, int] = {"repo": 0, "tree": 0, "content": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://api.github.com/repos/octocat/cachedrepo":
            call_counts["repo"] += 1
            return httpx.Response(
                200,
                json={"full_name": "octocat/cachedrepo", "default_branch": "main", "private": False},
            )
        if url == "https://api.github.com/repos/octocat/cachedrepo/git/trees/main?recursive=1":
            call_counts["tree"] += 1
            return httpx.Response(
                200,
                json={"tree": [{"path": "calc.py", "type": "blob", "size": 50}]},
            )
        if url == "https://api.github.com/repos/octocat/cachedrepo/contents/calc.py?ref=main":
            call_counts["content"] += 1
            return httpx.Response(
                200,
                json={
                    "type": "file",
                    "encoding": "base64",
                    "content": _b64("def add(a, b):\n    return a + b\n"),
                },
            )
        return httpx.Response(404, json={"message": "Not Found"})

    gh_http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    app = create_app()
    gh_client = GitHubClient(settings=test_settings, http_client=gh_http)
    hybrid_client = OpenAIHybridReviewClient(
        settings=test_settings, client=mock_openai_sdk
    )
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_github_client] = lambda: gh_client
    app.dependency_overrides[get_hybrid_llm_client] = lambda: hybrid_client

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            r1 = await client.post(
                "/api/v1/github-review/files",
                json={"repo_url": "https://github.com/octocat/cachedrepo"},
            )
            assert r1.status_code == 200

            r2 = await client.post(
                "/api/v1/github-review/inspect",
                json={
                    "repo_url": "https://github.com/octocat/cachedrepo",
                    "selected_files": ["calc.py"],
                },
            )
            assert r2.status_code == 200

            r3 = await client.post(
                "/api/v1/github-review",
                json={
                    "repo_url": "https://github.com/octocat/cachedrepo",
                    "selected_files": ["calc.py"],
                },
            )
            assert r3.status_code == 200
            assert call_counts == {"repo": 1, "tree": 1, "content": 1}
    finally:
        clear_github_repo_cache()
        await gh_http.aclose()
        app.dependency_overrides.clear()
