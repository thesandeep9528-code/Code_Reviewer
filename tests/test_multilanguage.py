"""Tests for multi-language code review and static pattern analysis."""

import json
from unittest.mock import MagicMock

import httpx

from app.core.languages import (
    SUPPORTED_LANGUAGES,
    detect_language_from_path,
    normalize_language,
)
from app.services.multilang_static_analyzer import MultiLangPatternAnalyzer
from tests.conftest import make_chat_completion, valid_review_payload


def test_language_normalization_and_extension_detection() -> None:
    """Aliases and file extensions map cleanly to canonical language keys."""
    assert normalize_language("JS") == "javascript"
    assert normalize_language("C++") == "cpp"
    assert normalize_language("Golang") == "go"
    assert detect_language_from_path("src/app.ts") == "typescript"
    assert detect_language_from_path("Main.java") == "java"
    assert detect_language_from_path("README.md") is None


def test_multilang_pattern_analyzer_detects_security_and_quality_issues() -> None:
    """Non-Python pattern analyzer flags hardcoded secrets, eval, and empty catch."""
    js_code = (
        'const API_KEY = "hardcoded_secret_1234";\n'
        "function run(x) {\n"
        "  try { return eval(x); } catch (e) {}\n"
        "}\n"
    )
    balanced, findings = MultiLangPatternAnalyzer().analyze(js_code, "javascript")
    assert balanced is True
    codes = {f.error_code for f in findings}
    assert "ML_SEC001" in codes
    assert "ML_SEC002" in codes
    assert "ML_QUAL003" in codes

    sql_js = 'const q = "SELECT * FROM users WHERE id = " + userId;\nconst ok = (a == b);\nconst z = x / 0;\n'
    _, extra_findings = MultiLangPatternAnalyzer().analyze(sql_js, "javascript")
    extra_codes = {f.error_code for f in extra_findings}
    assert {"ML_SEC003", "ML_LOG001", "ML_EDGE001"}.issubset(extra_codes)


async def test_static_and_ai_review_support_non_python_languages(
    api_client: httpx.AsyncClient, mock_openai_sdk: MagicMock
) -> None:
    """Static and AI endpoints accept JavaScript, Go, Java, and C++ snippets."""
    static_resp = await api_client.post(
        "/api/v1/static-review",
        json={
            "code": 'package main\nimport "os/exec"\nfunc f() { exec.Command("sh") }\n',
            "language": "go",
            "filename": "main.go",
        },
    )
    assert static_resp.status_code == 200
    assert static_resp.json()["tools_run"] == ["parser", "pattern"]
    assert static_resp.json()["total_findings"] >= 1

    mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
        valid_review_payload(
            summary="Reviewed JavaScript snippet.",
            quality_score=90,
            issues=[],
            improved_code="export const add = (a, b) => a + b;\n",
        )
    )
    ai_resp = await api_client.post(
        "/api/v1/review",
        json={
            "code": "function add(a, b) { return a + b; }\n",
            "language": "javascript",
            "filename": "math.js",
        },
    )
    assert ai_resp.status_code == 200
    hist_resp = await api_client.get("/api/v1/history")
    assert hist_resp.json()[0]["language"] == "javascript"


async def test_ai_review_builds_line_fixes_for_every_supported_language(
    api_client: httpx.AsyncClient,
    mock_openai_sdk: MagicMock,
    supported_language_review_cases: dict[str, tuple[str, int, str]],
) -> None:
    """AI-only review builds full corrected files from exact suggestions across languages."""
    for language, (code, line, replacement) in supported_language_review_cases.items():
        original_line = code.splitlines()[line - 1]
        expected_code = code.replace(original_line, replacement, 1)
        ai_payload = json.loads(
            valid_review_payload(
                issues=[
                    {
                        "severity": "Medium",
                        "category": "Code Quality",
                        "line_number": line,
                        "end_line_number": line,
                        "explanation": "The example value needs correction.",
                        "suggested_fix": "Replace the referenced return expression.",
                        "suggested_replacement_code": replacement,
                    }
                ],
            )
        )
        ai_payload.pop("improved_code")
        mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
            json.dumps(ai_payload)
        )

        response = await api_client.post(
            "/api/v1/review",
            json={"code": code, "language": language, "filename": f"sample.{language}"},
        )

        assert response.status_code == 200
        body = response.json()
        assert body["original_code"] == code
        assert body["improved_code"] == expected_code
        assert body["issues"][0]["original_code_snippet"] == original_line
        call = mock_openai_sdk.chat.completions.create.call_args.kwargs
        assert SUPPORTED_LANGUAGES[language].display_name in call["messages"][1]["content"]


async def test_ai_review_applies_multiline_replacements_for_every_language(
    api_client: httpx.AsyncClient,
    mock_openai_sdk: MagicMock,
    multiline_language_review_cases: dict[str, tuple[str, int, str, str]],
) -> None:
    """Multi-line suggestions without an end line are anchored by their exact source snippet."""
    assert set(multiline_language_review_cases) == set(SUPPORTED_LANGUAGES)
    for language, (
        code,
        start_line,
        original_snippet,
        replacement,
    ) in multiline_language_review_cases.items():
        payload = json.loads(
            valid_review_payload(
                issues=[
                    {
                        "severity": "Medium",
                        "category": "Code Quality",
                        "line_number": start_line,
                        "original_code_snippet": original_snippet,
                        "explanation": "The block can be simplified.",
                        "suggested_fix": "Replace the full indicated block.",
                        "suggested_replacement_code": replacement,
                    }
                ]
            )
        )
        payload.pop("improved_code")
        mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
            json.dumps(payload)
        )

        response = await api_client.post(
            "/api/v1/review",
            json={"code": code, "language": language},
        )

        assert response.status_code == 200
        body = response.json()
        original_lines = code.splitlines()
        snippet_line_count = len(original_snippet.splitlines())
        expected_lines = (
            original_lines[: start_line - 1]
            + replacement.splitlines()
            + original_lines[start_line - 1 + snippet_line_count :]
        )
        assert body["improved_code"] == "\n".join(expected_lines) + "\n"
        assert body["issues"][0]["line_number"] == start_line
        assert body["issues"][0]["end_line_number"] == (
            start_line + snippet_line_count - 1
        )
        assert body["issues"][0]["original_code_snippet"] == original_snippet
