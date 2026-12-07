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
    """Line validation clears invalid ranges and verifies/infer exact snippets."""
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

    bad_range = validate_and_extract_snippet(
        code=code, line_number=2, end_line_number=99
    )
    assert bad_range == (None, None, None)

    inferred_range = validate_and_extract_snippet(
        code=code,
        line_number=2,
        original_code_snippet="b = 2\nc = 3",
    )
    assert inferred_range == (2, 3, "b = 2\nc = 3")

    mismatched_snippet = validate_and_extract_snippet(
        code=code,
        line_number=2,
        original_code_snippet="a = 1\nc = 3",
    )
    assert mismatched_snippet == (None, None, None)


def test_suggested_code_supports_deletions_and_infers_multiline_anchor() -> None:
    """Patch reconstruction supports line deletion and exact multi-line snippets."""
    from app.services.finding_enrichment import build_suggested_code

    source = "unused = True\nkeep = 1\n"
    deleted = build_suggested_code(
        source,
        [
            {
                "line_number": 1,
                "end_line_number": 1,
                "original_code_snippet": "unused = True",
                "suggested_replacement_code": "",
            }
        ],
    )
    assert deleted == "keep = 1\n"

    multiline_source = "start\nold_a\nold_b\nend\n"
    replaced = build_suggested_code(
        multiline_source,
        [
            {
                "line_number": 2,
                "original_code_snippet": "old_a\nold_b",
                "suggested_replacement_code": "new_a\nnew_b",
            }
        ],
    )
    assert replaced == "start\nnew_a\nnew_b\nend\n"


def test_before_after_multiline_and_all_languages_highlighting(
    monkeypatch: object,
) -> None:
    """Before/After component preserves newlines, tabs, quotes, and highlights all 8 languages."""
    from app.core.languages import SUPPORTED_LANGUAGES
    from frontend.components import (
        _get_lexer,
        _highlight_code_line,
        _normalize_multiline_code,
        render_side_by_side_comparison,
    )
    from pygments.lexers import TextLexer

    assert _normalize_multiline_code("a = 1\\nb = 2") == "a = 1\nb = 2"
    assert _normalize_multiline_code("print('hi\\n')\nx = 1") == "print('hi\\n')\nx = 1"

    samples: dict[str, tuple[str, str]] = {
        "python": (
            "def avg(nums):\n\treturn sum(nums) / len(nums)\n",
            "def avg(nums):\n    if not nums:\n        raise ValueError('empty')\n    return sum(nums) / len(nums)\n",
        ),
        "javascript": (
            "function run(x) {\n\treturn eval(x);\n}\n",
            "function run(x) {\n    return JSON.parse(x);\n}\n",
        ),
        "typescript": (
            "function greet(name: string): string {\n\treturn 'hi ' + name;\n}\n",
            "function greet(name: string): string {\n    return `hi ${name}`;\n}\n",
        ),
        "java": (
            "class Main {\n\tvoid f() { System.out.println(\"hi\"); }\n}\n",
            "class Main {\n    void f() { logger.info(\"hi\"); }\n}\n",
        ),
        "cpp": (
            '#include <cstring>\nvoid f(char* s) { char b[8]; strcpy(b, s); }\n',
            '#include <string>\nvoid f(const std::string& s) { std::string b = s; }\n',
        ),
        "c": (
            '#include <stdio.h>\nvoid f(char* s) { gets(s); }\n',
            '#include <stdio.h>\nvoid f(char* s, size_t n) { fgets(s, n, stdin); }\n',
        ),
        "go": (
            'package main\nfunc f() { fmt.Println("debug") }\n',
            'package main\nfunc f() { log.Println("ok") }\n',
        ),
        "rust": (
            'fn main() {\n\tunsafe { println!("x"); }\n}\n',
            'fn main() {\n    println!("x");\n}\n',
        ),
    }

    assert set(samples.keys()) == set(SUPPORTED_LANGUAGES.keys())

    captured: list[str] = []
    monkeypatch.setattr(  # type: ignore[attr-defined]
        "frontend.components.components.html",
        lambda body, **kwargs: captured.append(body),
    )

    for lang, (orig, impr) in samples.items():
        first_line = orig.splitlines()[0]
        assert "span" in _highlight_code_line(first_line, lang)
        assert not isinstance(_get_lexer(lang), TextLexer)

    assert isinstance(_get_lexer("unregistered-language"), TextLexer)

    for lang, (orig, impr) in samples.items():
        captured.clear()
        render_side_by_side_comparison(
            original_code=orig,
            improved_code=impr,
            findings=[{"severity": "High", "line_number": 2}],
            focus_line=2,
            language=lang,
        )
        assert len(captured) == 1
        assert "onclick=" not in captured[0]
        assert 'id="cr-copy-payload"' in captured[0]
        assert f"({lang})" in captured[0]
        assert "rgba(248, 81, 73, 0.36)" in captured[0]
        assert "rgba(46, 160, 67, 0.36)" in captured[0]
        assert 'id="orig-line-2"' in captured[0]
        assert 'id="cr-left-scroll"' in captured[0]
        assert 'id="cr-right-scroll"' in captured[0]
        assert "display: flex; width: 100%; min-width: 640px;" in captured[0]
        assert "flex: 1 1 0; width: 50%; min-width: 0; overflow: hidden;" in captured[0]
        assert "min-width: 640px" in captured[0]
        assert 'class="diff-line diff-removed' in captured[0]
        assert 'class="diff-line diff-added' in captured[0]
        assert "addEventListener(\"scroll\"" in captured[0]


def test_line_level_replacements_render_as_red_green_patch_preview(
    monkeypatch: object,
) -> None:
    """Reports without a full-file fix still render line suggestions as a colored diff."""
    from frontend.components import render_side_by_side_comparison

    original = "def divide(a, b):\n    return a / b\n"
    captured: list[str] = []
    captions: list[str] = []
    monkeypatch.setattr(  # type: ignore[attr-defined]
        "frontend.components.components.html",
        lambda body, **kwargs: captured.append(body),
    )
    monkeypatch.setattr(  # type: ignore[attr-defined]
        "frontend.components.st.caption",
        lambda text: captions.append(text),
    )

    render_side_by_side_comparison(
        original_code=original,
        improved_code=original,
        findings=[
            {
                "line_number": 2,
                "end_line_number": 2,
                "suggested_replacement_code": (
                    "    if b == 0:\n"
                    "        raise ValueError('b must not be zero')\n"
                    "    return a // b"
                ),
            }
        ],
    )

    assert len(captured) == 1
    assert "Suggested Patch Preview" in captured[0]
    assert "Copy Patch Preview" in captured[0]
    assert "rgba(248, 81, 73, 0.36)" in captured[0]
    assert "rgba(46, 160, 67, 0.36)" in captured[0]
    assert 'class="diff-panel-title"' in captured[0]
    assert 'class="diff-line-number">2</span>' in captured[0]
    assert 'class="diff-marker">-</span>' in captured[0]
    assert 'class="diff-marker">+</span>' in captured[0]
    left_panel = captured[0].partition('id="cr-left-scroll"')[2].partition(
        "</section>"
    )[0]
    right_panel = captured[0].partition('id="cr-right-scroll"')[2].partition(
        "</section>"
    )[0]
    assert left_panel.count('class="diff-line ') == right_panel.count(
        'class="diff-line '
    )
    assert captions and "line-level suggestions" in captions[0]


def test_line_level_patch_previews_render_for_all_supported_languages(
    monkeypatch: object,
    supported_language_review_cases: dict[str, tuple[str, int, str]],
) -> None:
    """The Streamlit renderer applies backend line suggestions for each language."""
    from frontend.components import render_side_by_side_comparison

    captured: list[str] = []
    monkeypatch.setattr(  # type: ignore[attr-defined]
        "frontend.components.components.html",
        lambda body, **kwargs: captured.append(body),
    )
    monkeypatch.setattr(  # type: ignore[attr-defined]
        "frontend.components.st.caption", lambda text: None
    )

    for language, (original, line, replacement) in supported_language_review_cases.items():
        render_side_by_side_comparison(
            original_code=original,
            improved_code=original,
            findings=[
                {
                    "line_number": line,
                    "end_line_number": line,
                    "suggested_replacement_code": replacement,
                }
            ],
            language=language,
        )

        assert len(captured) == 1
        assert "Suggested Patch Preview" in captured[0]
        assert 'class="diff-marker">-</span>' in captured[0]
        assert 'class="diff-marker">+</span>' in captured[0]
        assert "rgba(248, 81, 73, 0.36)" in captured[0]
        assert "rgba(46, 160, 67, 0.36)" in captured[0]
        captured.clear()


def test_cpp_suggestion_without_full_file_renders_from_exact_snippet(
    monkeypatch: object,
) -> None:
    """C++ source snippets anchor the actual replacement when improved_code is unchanged."""
    from frontend.components import (
        normalize_report_fields,
        render_side_by_side_comparison,
    )

    original = (
        "#include <cstring>\n"
        "void f(char* s) { char b[8]; strcpy(b, s); }\n"
    )
    source_line = "void f(char* s) { char b[8]; strcpy(b, s); }"
    replacement = (
        "void f(char* s) { char b[8]; "
        "std::strncpy(b, s, sizeof(b) - 1); "
        "b[sizeof(b) - 1] = '\\0'; }"
    )
    report = {
        "summary": "The fixed-size destination needs a bounded copy.",
        "original_code": original,
        "improved_code": original,
        "findings": [
            {
                "line_number": None,
                "end_line_number": None,
                "original_code_snippet": source_line,
                "suggested_replacement_code": replacement,
            }
        ],
    }
    captured: list[str] = []
    monkeypatch.setattr(  # type: ignore[attr-defined]
        "frontend.components.components.html",
        lambda body, **kwargs: captured.append(body),
    )
    monkeypatch.setattr(  # type: ignore[attr-defined]
        "frontend.components.st.caption", lambda text: None
    )

    _, findings, source, improved = normalize_report_fields(
        report, default_file="unsafe.cpp"
    )
    render_side_by_side_comparison(
        original_code=source,
        improved_code=improved,
        findings=findings,
        language="cpp",
    )

    assert len(captured) == 1
    assert "Suggested Patch Preview" in captured[0]
    assert "strcpy" in captured[0]
    assert "std::strncpy" in captured[0]
    assert 'class="diff-marker">-</span>' in captured[0]
    assert 'class="diff-marker">+</span>' in captured[0]
    assert "rgba(248, 81, 73, 0.36)" in captured[0]
    assert "rgba(46, 160, 67, 0.36)" in captured[0]


def test_unanchored_replacement_renders_snippet_comparison(
    monkeypatch: object,
) -> None:
    """A replacement with an exact source snippet still gets a red/green comparison."""
    from frontend.components import render_side_by_side_comparison

    captured: list[str] = []
    labels: list[str] = []
    monkeypatch.setattr(  # type: ignore[attr-defined]
        "frontend.components.components.html",
        lambda body, **kwargs: captured.append(body),
    )
    monkeypatch.setattr(  # type: ignore[attr-defined]
        "frontend.components.st.caption", lambda text: None
    )
    monkeypatch.setattr(  # type: ignore[attr-defined]
        "frontend.components.st.code", lambda *args, **kwargs: None
    )
    monkeypatch.setattr(  # type: ignore[attr-defined]
        "frontend.components.st.markdown",
        lambda text, **kwargs: labels.append(text),
    )

    render_side_by_side_comparison(
        original_code="def divide(a, b):\n    return a / b\n",
        improved_code="def divide(a, b):\n    return a / b\n",
        findings=[
            {
                "original_code_snippet": "    return a / b",
                "suggested_replacement_code": "    return a // b",
            }
        ],
    )

    assert len(captured) == 1
    assert not labels
    assert "Suggested Patch Preview" in captured[0]
    assert "rgba(248, 81, 73, 0.36)" in captured[0]
    assert "rgba(46, 160, 67, 0.36)" in captured[0]


def test_degraded_review_explains_missing_ai_suggestions(
    monkeypatch: object,
) -> None:
    """The report surfaces a safe reason when AI enrichment cannot return fixes."""
    from contextlib import nullcontext

    import frontend.components as frontend_components

    warnings: list[str] = []
    monkeypatch.setattr(
        frontend_components.st,
        "columns",
        lambda count: [nullcontext() for _ in range(count)],
    )
    monkeypatch.setattr(frontend_components.st, "markdown", lambda *args, **kwargs: None)
    monkeypatch.setattr(frontend_components.st, "write", lambda *args, **kwargs: None)
    monkeypatch.setattr(frontend_components.st, "warning", warnings.append)
    monkeypatch.setattr(
        frontend_components.st,
        "selectbox",
        lambda label, options, **kwargs: options[0],
    )

    frontend_components.render_review_summary_bar(
        {
            "ai_analysis_status": "degraded",
            "analysis_limitations": [
                "AI analysis unavailable or malformed (authentication_error); "
                "report contains deterministic static findings only."
            ],
        },
        [],
        "",
    )

    assert len(warnings) == 1
    assert "authentication_error" in warnings[0]
    assert "static analysis only" in warnings[0]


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
    """GitHub source inspection and repository review save to history."""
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
                    {"path": "web.py", "type": "blob", "size": 60},
                    {"path": "README.md", "type": "blob", "size": 40},
                ]
            },
            None,
        )
        routes["https://api.github.com/repos/octocat/demo/contents/web.py?ref=main"] = (
            200,
            {
                "type": "file",
                "encoding": "base64",
                "content": _b64("function render() { return 1; }\n"),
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
        assert files_resp.json()["supported_files"] == ["main.py", "web.py"]

        inspect_resp = await client.post(
            "/api/v1/github-review/inspect",
            json={
                "repo_url": "https://github.com/octocat/demo",
                "selected_files": ["web.py"],
            },
        )
        assert inspect_resp.status_code == 200
        inspected_file = inspect_resp.json()["files"][0]
        assert inspected_file["detected_language"] == "javascript"
        assert inspected_file["extension_language"] == "python"
        assert inspected_file["suggested_filename"] == "web.js"

        mismatch_resp = await client.post(
            "/api/v1/github-review",
            json={
                "repo_url": "https://github.com/octocat/demo",
                "selected_files": ["web.py"],
                "review_languages": {"web.py": "python"},
            },
        )
        assert mismatch_resp.status_code == 422

        repo_resp = await client.post(
            "/api/v1/github-review",
            json={
                "repo_url": "https://github.com/octocat/demo",
                "selected_files": ["web.py"],
                "review_languages": {"web.py": "javascript"},
                "renamed_files": {"web.py": "web.js"},
            },
        )
        assert repo_resp.status_code == 200
        reviewed_file = repo_resp.json()["file_results"][0]
        assert reviewed_file["file_path"] == "web.py"
        assert reviewed_file["review_filename"] == "web.js"
        assert reviewed_file["review_language"] == "javascript"

        hist_resp = await client.get("/api/v1/history")
        assert hist_resp.status_code == 200
        assert any(item["review_type"] == "GitHub Repository" for item in hist_resp.json())

    await gh_http.aclose()
    app.dependency_overrides.clear()
