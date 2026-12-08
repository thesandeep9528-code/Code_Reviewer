"""Integration tests for Phase 3 Hybrid Review Engine."""

from collections.abc import AsyncIterator
import json
from unittest.mock import MagicMock

import httpx
import openai
import pytest_asyncio

from app.api.dependencies import get_hybrid_llm_client
from app.core.languages import SUPPORTED_LANGUAGES
from app.core.config import Settings, get_settings
from app.main import create_app
from app.services.hybrid_llm_client import OpenAIHybridReviewClient
from tests.conftest import make_chat_completion, make_httpx2_request


@pytest_asyncio.fixture
async def hybrid_api_client(
    test_settings: Settings, mock_openai_sdk: MagicMock
) -> AsyncIterator[httpx.AsyncClient]:
    """Async HTTPX client wired to the FastAPI app with mocked hybrid OpenAI SDK."""
    app = create_app()
    hybrid_client = OpenAIHybridReviewClient(
        settings=test_settings,
        client=mock_openai_sdk,
    )
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_hybrid_llm_client] = lambda: hybrid_client

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test"
    ) as client:
        yield client

    app.dependency_overrides.clear()


def _hybrid_ai_payload(**overrides: object) -> str:
    payload: dict[str, object] = {
        "summary": "Consolidated review completed.",
        "static_assessments": [],
        "additional_findings": [],
        "improved_code": "def add(a: int, b: int) -> int:\n    return a + b\n",
    }
    payload.update(overrides)
    return json.dumps(payload)


async def test_hybrid_clean_code(
    hybrid_api_client: httpx.AsyncClient, mock_openai_sdk: MagicMock
) -> None:
    """Clean Python code yields 0 findings and a deterministic score of 100."""
    clean_code = (
        '"""Arithmetic helpers."""\n\n\n'
        "def add(a: int, b: int) -> int:\n"
        '    """Add two integers."""\n'
        "    return a + b\n"
    )
    mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
        _hybrid_ai_payload(
            summary="Code is clean and well-typed.",
            improved_code=clean_code,
        )
    )

    response = await hybrid_api_client.post(
        "/api/v1/hybrid-review", json={"code": clean_code}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["quality_score"] == 100
    assert body["total_findings"] == 0
    assert body["findings"] == []
    assert body["ai_analysis_status"] == "completed"
    checks = {item["name"]: item for item in body["analysis_checks"]}
    assert checks["syntax_parse"]["status"] == "completed"
    assert checks["ai_deep_review"]["status"] == "completed"
    assert body["score_breakdown"]["base_score"] == 100
    assert len(body["analysis_limitations"]) >= 2


async def test_hybrid_static_only_findings(
    hybrid_api_client: httpx.AsyncClient, mock_openai_sdk: MagicMock
) -> None:
    """Static findings are preserved and verified without extra AI-only findings."""
    code = (
        '"""Unused import sample."""\n\n'
        "import os\n\n\n"
        "def ping() -> str:\n"
        '    """Return pong."""\n'
        '    return "pong"\n'
    )
    mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
        _hybrid_ai_payload(
            summary="Detected an unused import.",
            static_assessments=[
                {
                    "error_code": "AST001",
                    "line_number": 3,
                    "is_relevant": True,
                    "explanation": "os is imported but never referenced.",
                    "suggested_fix": "Remove 'import os'.",
                    "disagreement_note": None,
                }
            ],
            improved_code='"""Unused import sample."""\n\n\ndef ping() -> str:\n    """Return pong."""\n    return "pong"\n',
        )
    )

    response = await hybrid_api_client.post(
        "/api/v1/hybrid-review", json={"code": code}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total_findings"] == 1
    finding = body["findings"][0]
    assert finding["source"] == "Static Analysis"
    assert finding["confirmed"] is True
    assert finding["ai_verification"] == "Confirmed"
    # Medium static finding = 7 deduction -> 93
    assert body["quality_score"] == 93


async def test_hybrid_cpp_line_fix_builds_full_corrected_code(
    hybrid_api_client: httpx.AsyncClient, mock_openai_sdk: MagicMock
) -> None:
    """C++ replacement snippets flow through the API into a full suggested file."""
    original = (
        "#include <cstring>\n"
        "void f(char* s) { char b[8]; strcpy(b, s); }\n"
    )
    replacement = (
        "void f(char* s) { char b[8]; "
        "std::strncpy(b, s, sizeof(b) - 1); "
        "b[sizeof(b) - 1] = '\\0'; }"
    )
    mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
        _hybrid_ai_payload(
            summary="The fixed-size destination needs a bounded copy.",
            static_assessments=[
                {
                    "error_code": "ML_SEC002",
                    "line_number": 2,
                    "end_line_number": 2,
                    "is_relevant": True,
                    "explanation": "strcpy can overflow the fixed-size buffer.",
                    "suggested_fix": "Use a bounded copy and terminate the buffer.",
                    "suggested_replacement_code": replacement,
                }
            ],
            improved_code=original,
        )
    )

    response = await hybrid_api_client.post(
        "/api/v1/hybrid-review",
        json={"code": original, "language": "C++", "filename": "unsafe.cpp"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["improved_code"] == f"#include <cstring>\n{replacement}\n"
    finding = body["findings"][0]
    assert finding["end_line_number"] == 2
    assert finding["original_code_snippet"] == (
        "void f(char* s) { char b[8]; strcpy(b, s); }"
    )
    assert finding["suggested_replacement_code"] == replacement

    call = mock_openai_sdk.chat.completions.create.call_args.kwargs
    assert "same language" in call["messages"][0]["content"]
    assert "Review the following C++ code" in call["messages"][1]["content"]


async def test_hybrid_builds_line_fixes_for_every_supported_language(
    hybrid_api_client: httpx.AsyncClient,
    mock_openai_sdk: MagicMock,
    supported_language_review_cases: dict[str, tuple[str, int, str]],
) -> None:
    """Hybrid review returns a full corrected file for each registered language."""
    for language, (code, line, replacement) in supported_language_review_cases.items():
        original_line = code.splitlines()[line - 1]
        expected_code = code.replace(original_line, replacement, 1)
        ai_payload = json.loads(
            _hybrid_ai_payload(
                summary="A line-level correction is available.",
                additional_findings=[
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

        response = await hybrid_api_client.post(
            "/api/v1/hybrid-review",
            json={"code": code, "language": language, "filename": f"sample.{language}"},
        )

        assert response.status_code == 200
        body = response.json()
        assert body["original_code"] == code
        assert body["improved_code"] == expected_code
        applied_finding = next(
            finding
            for finding in body["findings"]
            if finding["suggested_replacement_code"] == replacement
        )
        assert applied_finding["original_code_snippet"] == original_line
        call = mock_openai_sdk.chat.completions.create.call_args.kwargs
        assert SUPPORTED_LANGUAGES[language].display_name in call["messages"][1]["content"]


async def test_unverified_pattern_findings_are_labeled_as_potential_risks(
    hybrid_api_client: httpx.AsyncClient, mock_openai_sdk: MagicMock
) -> None:
    """Heuristic pattern matches are not presented as confirmed defects."""
    mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
        _hybrid_ai_payload(
            summary="The source contains a debug log statement.",
            static_assessments=[],
            additional_findings=[],
            improved_code="const value = 1;\n",
        )
    )

    response = await hybrid_api_client.post(
        "/api/v1/hybrid-review",
        json={
            "code": "const value = 1;\nconsole.log(value);\n",
            "language": "javascript",
            "filename": "main.js",
        },
    )

    assert response.status_code == 200
    pattern_finding = next(
        finding
        for finding in response.json()["findings"]
        if finding["error_code"] == "ML_QUAL001"
    )
    assert pattern_finding["confirmed"] is False
    assert pattern_finding["ai_verification"] == "Potential Risk"

async def test_hybrid_applies_multiline_replacements_for_every_language(
    hybrid_api_client: httpx.AsyncClient,
    mock_openai_sdk: MagicMock,
    multiline_language_review_cases: dict[str, tuple[str, int, str, str]],
) -> None:
    """Hybrid findings preserve exact multi-line anchors when end lines are omitted."""
    assert set(multiline_language_review_cases) == set(SUPPORTED_LANGUAGES)
    for language, (
        code,
        start_line,
        original_snippet,
        replacement,
    ) in multiline_language_review_cases.items():
        payload = json.loads(
            _hybrid_ai_payload(
                summary="A safe multi-line correction is available.",
                additional_findings=[
                    {
                        "severity": "Medium",
                        "category": "Code Quality",
                        "line_number": start_line,
                        "original_code_snippet": original_snippet,
                        "explanation": "The block can be simplified.",
                        "suggested_fix": "Replace the full indicated block.",
                        "suggested_replacement_code": replacement,
                    }
                ],
            )
        )
        payload.pop("improved_code")
        mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
            json.dumps(payload)
        )

        response = await hybrid_api_client.post(
            "/api/v1/hybrid-review",
            json={"code": code, "language": language},
        )

        assert response.status_code == 200
        body = response.json()
        original_lines = code.splitlines()
        expected_lines = (
            original_lines[: start_line - 1]
            + replacement.splitlines()
            + original_lines[
                start_line - 1 + len(original_snippet.splitlines()) :
            ]
        )
        assert body["improved_code"] == "\n".join(expected_lines) + "\n"
        finding = next(
            item
            for item in body["findings"]
            if item["suggested_replacement_code"] == replacement
        )
        assert finding["end_line_number"] == (
            start_line + len(original_snippet.splitlines()) - 1
        )
        assert finding["original_code_snippet"] == original_snippet


async def test_hybrid_ai_only_findings(
    hybrid_api_client: httpx.AsyncClient, mock_openai_sdk: MagicMock
) -> None:
    """AI-only logical bugs are marked as AI Analysis and unconfirmed suggestions."""
    code = (
        '"""Discount helper."""\n\n\n'
        "def apply_discount(price: float, percent: float) -> float:\n"
        '    """Apply percentage discount."""\n'
        "    return price - percent\n"
    )
    mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
        _hybrid_ai_payload(
            summary="Detected a logical bug in discount calculation.",
            additional_findings=[
                {
                    "severity": "High",
                    "category": "Logical Bug",
                    "line_number": 6,
                    "explanation": "Subtracts percent directly instead of price * (percent / 100).",
                    "suggested_fix": "Compute price * (1 - percent / 100).",
                }
            ],
            improved_code='"""Discount helper."""\n\n\ndef apply_discount(price: float, percent: float) -> float:\n    """Apply percentage discount."""\n    return price * (1 - percent / 100)\n',
        )
    )

    response = await hybrid_api_client.post(
        "/api/v1/hybrid-review", json={"code": code}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total_findings"] == 1
    finding = body["findings"][0]
    assert finding["source"] == "AI Analysis"
    assert finding["confirmed"] is False
    assert finding["ai_verification"] == "AI Suggestion"
    # High AI finding = 15 * 0.75 = 11.25 -> round(100 - 11.25) = 89
    assert body["quality_score"] == 89


async def test_hybrid_overlapping_findings_deduplicated(
    hybrid_api_client: httpx.AsyncClient, mock_openai_sdk: MagicMock
) -> None:
    """AI finding duplicating a static finding on the same line/category is deduplicated."""
    code = (
        '"""Unused import overlap sample."""\n\n'
        "import sys\n\n\n"
        "def hello() -> str:\n"
        '    """Say hello."""\n'
        '    return "hello"\n'
    )
    mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
        _hybrid_ai_payload(
            summary="Unused import detected.",
            additional_findings=[
                {
                    "severity": "Medium",
                    "category": "Unused Import",
                    "line_number": 3,
                    "explanation": "Duplicate report for unused sys import.",
                    "suggested_fix": "Remove import sys.",
                }
            ],
        )
    )

    response = await hybrid_api_client.post(
        "/api/v1/hybrid-review", json={"code": code}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total_findings"] == 1
    assert body["findings"][0]["source"] == "Static Analysis"


async def test_hybrid_keeps_distinct_issue_on_same_line_and_category(
    hybrid_api_client: httpx.AsyncClient, mock_openai_sdk: MagicMock
) -> None:
    """Same-line category overlap does not discard an independently described issue."""
    code = "function render(input) { return eval(input); }\n"
    mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
        _hybrid_ai_payload(
            summary="Review found unsafe dynamic evaluation and output handling risk.",
            improved_code=code,
            additional_findings=[
                {
                    "severity": "High",
                    "category": "Security",
                    "line_number": 1,
                    "explanation": "The response includes unescaped input in an HTML context.",
                    "suggested_fix": "Escape data for the exact output context.",
                }
            ],
        )
    )

    response = await hybrid_api_client.post(
        "/api/v1/hybrid-review",
        json={"code": code, "language": "javascript", "filename": "render.js"},
    )

    assert response.status_code == 200
    body = response.json()
    same_line_security = [
        finding
        for finding in body["findings"]
        if finding["line_number"] == 1 and finding["category"] == "Security"
    ]
    assert len(same_line_security) == 2
    assert {finding["source"] for finding in same_line_security} == {
        "Static Analysis",
        "AI Analysis",
    }


async def test_hybrid_classifies_confirmed_logic_and_potential_boundary_risk(
    hybrid_api_client: httpx.AsyncClient, mock_openai_sdk: MagicMock
) -> None:
    """Provable contradictions are confirmed; likely inclusive-bound bugs stay risks."""
    code = (
        "function f(values, x) {\n"
        "  for (let i = 0; i <= values.length; i++) consume(values[i]);\n"
        "  if (x < 0 && x > 1) return 1;\n"
        "  return 0;\n"
        "}\n"
    )
    mock_openai_sdk.chat.completions.create.side_effect = openai.APITimeoutError(
        request=make_httpx2_request()
    )
    response = await hybrid_api_client.post(
        "/api/v1/hybrid-review",
        json={"code": code, "language": "javascript", "filename": "bounds.js"},
    )

    assert response.status_code == 200
    findings = response.json()["findings"]
    contradictory = next(item for item in findings if item["error_code"] == "ML_LOG002")
    boundary = next(item for item in findings if item["error_code"] == "ML_EDGE002")
    assert contradictory["confirmed"] is True
    assert contradictory["line_number"] == 3
    assert contradictory["file_name"] == "bounds.js"
    assert boundary["confirmed"] is False
    assert boundary["ai_verification"] == "Potential Risk"
    assert "exclusive upper bound" in boundary["suggested_fix"]


async def test_hybrid_conflicting_findings_never_discard_static(
    hybrid_api_client: httpx.AsyncClient, mock_openai_sdk: MagicMock
) -> None:
    """Static findings are preserved as Disputed even when the LLM disagrees."""
    code = (
        '"""Token constant."""\n\n'
        'API_TOKEN = "placeholder_not_real"\n'
    )
    mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
        _hybrid_ai_payload(
            summary="AI disagrees with hardcoded credential warning.",
            static_assessments=[
                {
                    "error_code": "B105",
                    "line_number": 3,
                    "is_relevant": False,
                    "explanation": "Appears to be a test placeholder.",
                    "suggested_fix": "Verify whether this is a test fixture or real secret.",
                    "disagreement_note": "Placeholder string in test context.",
                }
            ],
        )
    )

    response = await hybrid_api_client.post(
        "/api/v1/hybrid-review", json={"code": code}
    )

    assert response.status_code == 200
    body = response.json()
    bandit_findings = [f for f in body["findings"] if f["error_code"] == "B105"]
    assert len(bandit_findings) == 1
    assert bandit_findings[0]["source"] == "Static Analysis"
    assert bandit_findings[0]["confirmed"] is True
    assert bandit_findings[0]["ai_verification"] == "Disputed"
    assert bandit_findings[0]["disagreement_note"] == "Placeholder string in test context."


async def test_hybrid_multiple_issues_grouped_and_scored(
    hybrid_api_client: httpx.AsyncClient, mock_openai_sdk: MagicMock
) -> None:
    """Multiple static + AI findings are grouped by severity/category and scored deterministically."""
    code = (
        "import json\n"
        "def process(items=[]):\n"
        "    return eval(items[0])\n"
    )
    mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
        _hybrid_ai_payload(
            summary="Multiple critical and structural issues found.",
            additional_findings=[
                {
                    "severity": "Medium",
                    "category": "Edge Case",
                    "line_number": 3,
                    "explanation": "items[0] raises IndexError on empty list.",
                    "suggested_fix": "Check if items is non-empty.",
                }
            ],
        )
    )

    response = await hybrid_api_client.post(
        "/api/v1/hybrid-review", json={"code": code}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total_findings"] >= 4
    assert "Static Analysis" in {f["source"] for f in body["findings"]}
    assert "AI Analysis" in {f["source"] for f in body["findings"]}
    assert "Edge Case" in body["findings_by_category"]
    assert "Security" in body["findings_by_category"]
    assert "High" in body["findings_by_severity"]
    assert "Medium" in body["findings_by_severity"]
    assert 0 <= body["quality_score"] < 100


async def test_hybrid_malformed_or_failed_ai_degrades_gracefully(
    hybrid_api_client: httpx.AsyncClient, mock_openai_sdk: MagicMock
) -> None:
    """Malformed JSON or OpenAI failures fall back to deterministic static findings."""
    code = 'DB_PASS = "secret123"\n'

    for bad_behavior in (
        make_chat_completion("Not JSON"),
        make_chat_completion(json.dumps({})),
        openai.APITimeoutError(request=make_httpx2_request()),
    ):
        if isinstance(bad_behavior, Exception):
            mock_openai_sdk.chat.completions.create.side_effect = bad_behavior
            mock_openai_sdk.chat.completions.create.return_value = None
        else:
            mock_openai_sdk.chat.completions.create.side_effect = None
            mock_openai_sdk.chat.completions.create.return_value = bad_behavior

        response = await hybrid_api_client.post(
            "/api/v1/hybrid-review", json={"code": code}
        )

        assert response.status_code == 200
        body = response.json()
        assert body["ai_analysis_status"] == "degraded"
        checks = {item["name"]: item for item in body["analysis_checks"]}
        assert checks["ai_deep_review"]["status"] == "unavailable"
        assert body["total_findings"] >= 1
        assert all(f["source"] == "Static Analysis" for f in body["findings"])
        assert any("malformed" in lim or "unavailable" in lim for lim in body["analysis_limitations"])
