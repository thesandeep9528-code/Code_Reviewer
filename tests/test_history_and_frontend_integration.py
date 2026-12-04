"""Tests for Review History, GitHub file-listing endpoint, and Streamlit frontend syntax."""

import base64
import py_compile
from unittest.mock import MagicMock

import httpx

from app.api.dependencies import get_github_client, get_hybrid_llm_client
from app.core.config import Settings, get_settings
from app.main import create_app
from app.services.github_client import GitHubClient
from app.services.hybrid_llm_client import OpenAIHybridReviewClient
from tests.conftest import make_chat_completion, valid_review_payload


def _b64(text: str) -> str:
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def test_streamlit_frontend_compiles_cleanly() -> None:
    """Verify frontend/app.py, frontend/components.py, and evaluation/dashboard.py compile cleanly."""
    py_compile.compile("frontend/app.py", doraise=True)
    py_compile.compile("frontend/components.py", doraise=True)
    py_compile.compile("evaluation/dashboard.py", doraise=True)


def test_validate_and_extract_snippet_bounds() -> None:
    """Line validation clears out-of-bounds lines and extracts exact snippets."""
    from app.services.finding_enrichment import validate_and_extract_snippet

    code = "a = 1\nb = 2\nc = 3\n"
    line, end_line, snippet = validate_and_extract_snippet(
        code=code, line_number=2, end_line_number=3
    )
    assert (line, end_line, snippet) == (2, 3, "b = 2\nc = 3")

    bad_line, bad_end, bad_snip = validate_and_extract_snippet(
        code=code, line_number=99
    )
    assert (bad_line, bad_end, bad_snip) == (None, None, None)


async def test_direct_review_saves_to_history_and_can_be_reopened(
    api_client: httpx.AsyncClient, mock_openai_sdk: MagicMock
) -> None:
    """Direct review persists to history and can be listed and retrieved by ID."""
    mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
        valid_review_payload()
    )

    review_resp = await api_client.post(
        "/api/v1/review",
        json={"code": "def add(a: int, b: int) -> int:\n    return a + b\n", "filename": "calc.py"},
    )
    assert review_resp.status_code == 200

    list_resp = await api_client.get("/api/v1/history")
    assert list_resp.status_code == 200
    items = list_resp.json()
    assert len(items) == 1
    assert items[0]["review_type"] == "AI Review"
    assert items[0]["target"] == "calc.py"

    review_id = items[0]["review_id"]
    detail_resp = await api_client.get(f"/api/v1/history/{review_id}")
    assert detail_resp.status_code == 200
    assert detail_resp.json()["report"]["quality_score"] == 95

    missing_resp = await api_client.get("/api/v1/history/nonexistent-id")
    assert missing_resp.status_code == 404


async def test_github_list_files_endpoint_and_history(
    test_settings: Settings,
    mock_openai_sdk: MagicMock,
) -> None:
    """POST /api/v1/github-review/files lists supported Python files and repo review saves to history."""
    routes: dict[str, tuple[int, dict[str, object], dict[str, str] | None]] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        key = str(request.url)
        if key in routes:
            status_code, body, extra_headers = routes[key]
            return httpx.Response(status_code=status_code, json=body, headers=extra_headers or {})
        return httpx.Response(status_code=404, json={"message": "Not Found"})

    gh_http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_github_client] = lambda: GitHubClient(settings=test_settings, http_client=gh_http)
    app.dependency_overrides[get_hybrid_llm_client] = lambda: OpenAIHybridReviewClient(settings=test_settings, client=mock_openai_sdk)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
            '{"summary": "OK", "static_assessments": [], "additional_findings": [], "improved_code": "x = 1\\n"}'
        )

        routes["https://api.github.com/repos/octocat/demo"] = (
            200,
            {
                "name": "demo",
                "full_name": "octocat/demo",
                "html_url": "https://github.com/octocat/demo",
                "default_branch": "main",
                "private": False,
            },
            None,
        )
        routes["https://api.github.com/repos/octocat/demo/git/trees/main?recursive=1"] = (
            200,
            {
                "tree": [
                    {"path": "main.py", "type": "blob", "size": 50},
                    {"path": "README.md", "type": "blob", "size": 40},
                ]
            },
            None,
        )
        routes["https://api.github.com/repos/octocat/demo/contents/main.py?ref=main"] = (
            200,
            {
                "type": "file",
                "encoding": "base64",
                "content": _b64('"""Main."""\n\n\ndef run() -> int:\n    """Run."""\n    return 1\n'),
            },
            None,
        )

        files_resp = await client.post(
            "/api/v1/github-review/files",
            json={"repo_url": "https://github.com/octocat/demo"},
        )
        assert files_resp.status_code == 200
        assert files_resp.json()["supported_files"] == ["main.py"]

        repo_resp = await client.post(
            "/api/v1/github-review",
            json={"repo_url": "https://github.com/octocat/demo", "selected_files": ["main.py"]},
        )
        assert repo_resp.status_code == 200

        hist_resp = await client.get("/api/v1/history")
        assert hist_resp.status_code == 200
        assert any(item["review_type"] == "GitHub Repository" for item in hist_resp.json())

    await gh_http.aclose()
    app.dependency_overrides.clear()
