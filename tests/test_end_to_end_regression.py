"""End-to-end regression suite covering all review modes, diff rendering, GitHub, history, and auth."""

import base64
import json
from unittest.mock import MagicMock

import httpx

from app.api.dependencies import (
    get_advanced_llm_client,
    get_github_client,
    get_history_store,
    get_hybrid_llm_client,
    get_llm_client,
    get_user_store,
)
from app.core.config import Settings, get_settings
from app.main import create_app
from app.services.advanced_llm_client import OpenAIAdvancedReviewClient
from app.services.auth_store import UserStore
from app.services.github_client import GitHubClient
from app.services.github_review_service import clear_github_repo_cache
from app.services.history_store import ReviewHistoryStore
from app.services.hybrid_llm_client import OpenAIHybridReviewClient
from app.services.llm_client import OpenAICodeReviewClient
from frontend.components import normalize_report_fields, render_side_by_side_comparison
from tests.conftest import make_chat_completion


async def test_end_to_end_all_review_modes_and_diff_rendering(
    test_settings: Settings,
    mock_openai_sdk: MagicMock,
    tmp_path: object,
    monkeypatch: object,
) -> None:
    """Verify Direct, Hybrid, Advanced, GitHub, History, Auth, and Red/Green Diff work together."""
    clear_github_repo_cache()
    isolated_settings = test_settings.model_copy(
        update={
            "history_file_path": str(tmp_path / "history.json"),  # type: ignore[operator]
            "auth_users_file_path": str(tmp_path / "users.json"),  # type: ignore[operator]
            "github_token": "ghp_e2e_test_token",
        }
    )

    sample_python = (
        '"""Payment helper module."""\n\n'
        "def compute_share(total: float, count: int) -> float:\n"
        '    """Divide total by count."""\n'
        "    # Example: total / 0\n"
        "    return total / count\n"
    )

    def github_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://api.github.com/repos/octocat/e2e":
            return httpx.Response(
                200,
                json={"full_name": "octocat/e2e", "default_branch": "main", "private": False},
            )
        if url == "https://api.github.com/repos/octocat/e2e/git/trees/main?recursive=1":
            return httpx.Response(
                200,
                json={"tree": [{"path": "pay.py", "type": "blob", "size": 120}]},
            )
        if url == "https://api.github.com/repos/octocat/e2e/contents/pay.py?ref=main":
            encoded = base64.b64encode(sample_python.encode("utf-8")).decode("ascii")
            return httpx.Response(
                200,
                json={"type": "file", "encoding": "base64", "content": encoded},
            )
        return httpx.Response(404, json={"message": "Not Found"})

    gh_http = httpx.AsyncClient(transport=httpx.MockTransport(github_handler))
    app = create_app()
    history_store = ReviewHistoryStore(isolated_settings.history_file_path)
    user_store = UserStore(isolated_settings.auth_users_file_path)

    app.dependency_overrides[get_settings] = lambda: isolated_settings
    app.dependency_overrides[get_llm_client] = lambda: OpenAICodeReviewClient(
        settings=isolated_settings, client=mock_openai_sdk
    )
    app.dependency_overrides[get_hybrid_llm_client] = lambda: OpenAIHybridReviewClient(
        settings=isolated_settings, client=mock_openai_sdk
    )
    app.dependency_overrides[get_advanced_llm_client] = lambda: OpenAIAdvancedReviewClient(
        settings=isolated_settings, client=mock_openai_sdk
    )
    app.dependency_overrides[get_github_client] = lambda: GitHubClient(
        settings=isolated_settings, http_client=gh_http
    )
    app.dependency_overrides[get_history_store] = lambda: history_store
    app.dependency_overrides[get_user_store] = lambda: user_store

    rendered_html: list[str] = []
    monkeypatch.setattr(  # type: ignore[attr-defined]
        "frontend.components.components.html",
        lambda body, **kw: rendered_html.append(str(body)),
    )
    monkeypatch.setattr("frontend.components.st.caption", lambda *a, **kw: None)  # type: ignore[attr-defined]

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            # 1. Auth register & login
            reg = await client.post(
                "/api/v1/auth/register",
                json={
                    "username": "tester_e2e",
                    "email": "tester@example.com",
                    "password": "Password123!",
                },
            )
            assert reg.status_code == 201
            token = reg.json()["access_token"]
            me = await client.get(
                "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
            )
            assert me.status_code == 200

            # 2. Direct AI-only review (with comment-line noise + destructive improved_code guarded)
            mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
                json.dumps(
                    {
                        "summary": "Missing zero check in compute_share.",
                        "quality_score": 78,
                        "issues": [
                            {
                                "severity": "Low",
                                "category": "Code Quality",
                                "line_number": 5,
                                "original_code_snippet": "    # Example: total / 0",
                                "explanation": "Comment mentions division by zero.",
                                "why_is_it_wrong": "Comment.",
                                "suggested_fix": "Clarify comment.",
                            },
                            {
                                "severity": "High",
                                "category": "Edge Case",
                                "line_number": 6,
                                "original_code_snippet": "    return total / count",
                                "explanation": "Division by zero if count == 0.",
                                "why_is_it_wrong": "Raises ZeroDivisionError.",
                                "suggested_fix": "Guard count == 0.",
                                "suggested_replacement_code": "    return total / count if count else 0.0",
                            },
                        ],
                        "improved_code": "def x(): pass\n",  # destructive rewrite
                    }
                )
            )
            direct_resp = await client.post(
                "/api/v1/review",
                json={"code": sample_python, "language": "python", "filename": "pay.py"},
            )
            assert direct_resp.status_code == 200
            direct_body = direct_resp.json()
            assert len(direct_body["issues"]) == 1  # comment-line issue filtered structurally
            assert "return total / count if count else 0.0" in direct_body["improved_code"]
            assert '"""Payment helper module."""' in direct_body["improved_code"]

            # 3. Hybrid review (shifted line number recovered via unique snippet + 4-group classification)
            mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
                json.dumps(
                    {
                        "summary": "Zero-division edge case found.",
                        "static_assessments": [],
                        "additional_findings": [
                            {
                                "severity": "High",
                                "category": "Edge Case",
                                "line_number": 4,  # shifted off by 2 lines!
                                "original_code_snippet": "    return total / count",
                                "explanation": "count may be zero.",
                                "why_is_it_wrong": "ZeroDivisionError.",
                                "suggested_fix": "Check count before dividing.",
                                "suggested_replacement_code": "    return total / count if count else 0.0",
                            }
                        ],
                        "improved_code": "",
                    }
                )
            )
            hybrid_resp = await client.post(
                "/api/v1/hybrid-review",
                json={"code": sample_python, "language": "python", "filename": "pay.py"},
            )
            assert hybrid_resp.status_code == 200
            hybrid_body = hybrid_resp.json()
            assert hybrid_body["improved_code"] != hybrid_body["original_code"]
            assert "return total / count if count else 0.0" in hybrid_body["improved_code"]
            assert "Actual Bugs" in hybrid_body["findings_by_group"]

            # Frontend red/green diff rendering
            rendered_html.clear()
            _, findings, orig, impr = normalize_report_fields(hybrid_body, "pay.py")
            render_side_by_side_comparison(
                original_code=orig,
                improved_code=impr,
                findings=findings,
                language="python",
            )
            assert len(rendered_html) == 1
            assert "diff-removed" in rendered_html[0]
            assert "diff-added" in rendered_html[0]

            # 4. Advanced review
            mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
                json.dumps(
                    {
                        "summary": "Advanced review complete.",
                        "static_assessments": [],
                        "additional_findings": [
                            {
                                "severity": "High",
                                "category": "Edge Case",
                                "line_number": 6,
                                "original_code_snippet": "    return total / count",
                                "explanation": "count may be zero.",
                                "why_is_it_wrong": "ZeroDivisionError.",
                                "suggested_fix": "Guard count.",
                                "suggested_replacement_code": "    return total / count if count else 0.0",
                            }
                        ],
                        "complexity_insights": [],
                        "improved_code": "",
                        "change_explanations": [],
                    }
                )
            )
            adv_resp = await client.post(
                "/api/v1/advanced-review",
                json={"code": sample_python, "language": "python", "filename": "pay.py"},
            )
            assert adv_resp.status_code == 200
            adv_body = adv_resp.json()
            assert adv_body["before_after"]["suggested_code"] != sample_python
            assert "---" in adv_body["before_after"]["unified_diff"]

            # 5. GitHub review & History
            gh_resp = await client.post(
                "/api/v1/github-review",
                json={
                    "repo_url": "https://github.com/octocat/e2e",
                    "selected_files": ["pay.py"],
                },
            )
            assert gh_resp.status_code == 200
            assert gh_resp.json()["files_analyzed"] == 1

            hist_resp = await client.get("/api/v1/history")
            assert hist_resp.status_code == 200
            assert len(hist_resp.json()) >= 4
    finally:
        clear_github_repo_cache()
        await gh_http.aclose()
        app.dependency_overrides.clear()


async def test_before_after_python_js_and_cpp_with_wrong_language_guard(
    test_settings: Settings,
    mock_openai_sdk: MagicMock,
    monkeypatch: object,
) -> None:
    """Python, JavaScript, and C++ buggy snippets produce real corrected_code, diff_output, and red/green UI."""
    cases = [
        (
            "python",
            "calc.py",
            "def div(a, b):\n    return a / b\n",
            "    return a / b",
            "    return a / b if b != 0 else 0",
            "",
        ),
        (
            "javascript",
            "app.js",
            "function check(a, b) {\n  return a == b;\n}\n",
            "  return a == b;",
            "  return a === b;",
            "",
        ),
        (
            "cpp",
            "bank.cpp",
            '#include <cstring>\nvoid copy_name(char* dst, const char* src) {\n    strcpy(dst, src);\n}\n',
            "    strcpy(dst, src);",
            "    std::strncpy(dst, src, 63);",
            # Simulate LLM returning Python for a C++ file -> must be rejected in favor of C++ patch!
            "def copy_name(dst, src):\n    return src\n",
        ),
    ]

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_hybrid_llm_client] = lambda: OpenAIHybridReviewClient(
        settings=test_settings, client=mock_openai_sdk
    )

    rendered_html: list[str] = []
    monkeypatch.setattr(  # type: ignore[attr-defined]
        "frontend.components.components.html",
        lambda body, **kw: rendered_html.append(str(body)),
    )
    monkeypatch.setattr("frontend.components.st.caption", lambda *a, **kw: None)  # type: ignore[attr-defined]

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            for lang, fname, orig, orig_line, fixed_line, llm_improved in cases:
                mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
                    json.dumps(
                        {
                            "summary": f"Detected issue in {lang}.",
                            "static_assessments": [],
                            "additional_findings": [
                                {
                                    "severity": "High",
                                    "category": "Logical Bug" if lang != "cpp" else "Security",
                                    "line_number": orig.splitlines().index(orig_line) + 1,
                                    "original_code_snippet": orig_line,
                                    "explanation": "Buggy line detected.",
                                    "why_is_it_wrong": "Causes runtime or security failure.",
                                    "suggested_fix": "Apply safe replacement.",
                                    "suggested_replacement_code": fixed_line,
                                }
                            ],
                            "improved_code": llm_improved,
                        }
                    )
                )
                resp = await client.post(
                    "/api/v1/hybrid-review",
                    json={"code": orig, "language": lang, "filename": fname},
                )
                assert resp.status_code == 200
                body = resp.json()
                assert body["original_code"] == orig
                assert body["corrected_code"] != orig
                assert fixed_line.strip() in body["corrected_code"]
                assert body["diff_output"]
                assert "---" in body["diff_output"]
                assert "+++" in body["diff_output"]

                rendered_html.clear()
                _, findings, ui_orig, ui_impr = normalize_report_fields(body, fname)
                assert ui_orig == orig
                assert ui_impr == body["corrected_code"]
                render_side_by_side_comparison(
                    original_code=ui_orig,
                    improved_code=ui_impr,
                    findings=findings,
                    language=lang,
                )
                assert len(rendered_html) == 1
                assert "diff-removed" in rendered_html[0]
                assert "diff-added" in rendered_html[0]
                assert "overflow-x: auto" in rendered_html[0]
                assert "min-width: 640px" in rendered_html[0]
    finally:
        app.dependency_overrides.clear()


async def test_github_multi_file_before_after_preserves_imports_and_renders_each_file(
    test_settings: Settings,
    mock_openai_sdk: MagicMock,
    monkeypatch: object,
) -> None:
    """GitHub multi-file review produces real Before/After diffs for every file and rejects truncated rewrites."""
    clear_github_repo_cache()
    py_source = (
        '"""Service module."""\n\n'
        "import json\n"
        "import logging\n\n"
        "def parse_ratio(raw: str, denom: int) -> float:\n"
        "    data = json.loads(raw)\n"
        "    return data['value'] / denom\n"
    )
    js_source = (
        "function isReady(flag) {\n"
        "  return flag == true;\n"
        "}\n"
    )

    def github_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://api.github.com/repos/octocat/multifile":
            return httpx.Response(
                200,
                json={"full_name": "octocat/multifile", "default_branch": "main", "private": False},
            )
        if url == "https://api.github.com/repos/octocat/multifile/git/trees/main?recursive=1":
            return httpx.Response(
                200,
                json={
                    "tree": [
                        {"path": "service.py", "type": "blob", "size": len(py_source)},
                        {"path": "ready.js", "type": "blob", "size": len(js_source)},
                    ]
                },
            )
        if url == "https://api.github.com/repos/octocat/multifile/contents/service.py?ref=main":
            return httpx.Response(
                200,
                json={
                    "type": "file",
                    "encoding": "base64",
                    "content": base64.b64encode(py_source.encode("utf-8")).decode("ascii"),
                },
            )
        if url == "https://api.github.com/repos/octocat/multifile/contents/ready.js?ref=main":
            return httpx.Response(
                200,
                json={
                    "type": "file",
                    "encoding": "base64",
                    "content": base64.b64encode(js_source.encode("utf-8")).decode("ascii"),
                },
            )
        return httpx.Response(404, json={"message": "Not Found"})

    gh_http = httpx.AsyncClient(transport=httpx.MockTransport(github_handler))
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_github_client] = lambda: GitHubClient(
        settings=test_settings, http_client=gh_http
    )
    app.dependency_overrides[get_hybrid_llm_client] = lambda: OpenAIHybridReviewClient(
        settings=test_settings, client=mock_openai_sdk
    )

    def _dynamic_llm_response(**kwargs: object) -> object:
        messages = kwargs.get("messages") or []
        user_msg = str(messages[-1]) if messages else ""
        if "service.py" in user_msg:
            return make_chat_completion(
                json.dumps(
                    {
                        "summary": "Zero-division risk in parse_ratio.",
                        "static_assessments": [],
                        "additional_findings": [
                            {
                                "severity": "High",
                                "category": "Edge Case",
                                "line_number": 8,
                                "original_code_snippet": "    return data['value'] / denom",
                                "explanation": "denom can be zero.",
                                "why_is_it_wrong": "Raises ZeroDivisionError.",
                                "suggested_fix": "Guard denom == 0.",
                                "suggested_replacement_code": "    return data['value'] / denom if denom else 0.0",
                            }
                        ],
                        "improved_code": "def parse_ratio(raw: str, denom: int) -> float:\n    return 0.0\n",
                    }
                )
            )
        return make_chat_completion(
            json.dumps(
                {
                    "summary": "Loose equality in isReady.",
                    "static_assessments": [],
                    "additional_findings": [
                        {
                            "severity": "Low",
                            "category": "Logical Bug",
                            "line_number": 2,
                            "original_code_snippet": "  return flag == true;",
                            "explanation": "Use strict equality.",
                            "why_is_it_wrong": "Type coercion.",
                            "suggested_fix": "Use ===.",
                            "suggested_replacement_code": "  return flag === true;",
                        }
                    ],
                    "improved_code": "",
                }
            )
        )

    mock_openai_sdk.chat.completions.create.side_effect = _dynamic_llm_response

    rendered_html: list[str] = []
    monkeypatch.setattr(  # type: ignore[attr-defined]
        "frontend.components.components.html",
        lambda body, **kw: rendered_html.append(str(body)),
    )
    monkeypatch.setattr("frontend.components.st.caption", lambda *a, **kw: None)  # type: ignore[attr-defined]

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(
                "/api/v1/github-review",
                json={
                    "repo_url": "https://github.com/octocat/multifile",
                    "selected_files": ["service.py", "ready.js"],
                },
            )
            assert resp.status_code == 200
            file_results = resp.json()["file_results"]
            assert len(file_results) == 2

            for fr in file_results:
                rev = fr["review"]
                assert rev["corrected_code"] != rev["original_code"]
                assert rev["diff_output"]
                if fr["file_path"] == "service.py":
                    assert "import json" in rev["corrected_code"]
                    assert "import logging" in rev["corrected_code"]
                    assert "if denom else 0.0" in rev["corrected_code"]

                rendered_html.clear()
                _, findings, ui_orig, ui_impr = normalize_report_fields(rev, fr["file_path"])
                render_side_by_side_comparison(
                    original_code=ui_orig,
                    improved_code=ui_impr,
                    findings=findings,
                    language=fr["review_language"],
                )
                assert len(rendered_html) == 1
                assert "diff-removed" in rendered_html[0]
                assert "diff-added" in rendered_html[0]
    finally:
        clear_github_repo_cache()
        await gh_http.aclose()
        app.dependency_overrides.clear()
