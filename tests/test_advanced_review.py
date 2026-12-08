"""Tests for Phase 5 Advanced Code Review Capabilities."""

from collections.abc import AsyncIterator
import json
from unittest.mock import MagicMock

import httpx
import pytest_asyncio

from app.api.dependencies import get_advanced_llm_client
from app.core.languages import SUPPORTED_LANGUAGES
from app.core.config import Settings, get_settings
from app.main import create_app
from app.services.advanced_ast_analyzer import AdvancedASTAnalyzer
from app.services.advanced_llm_client import OpenAIAdvancedReviewClient
from tests.conftest import make_chat_completion


@pytest_asyncio.fixture
async def advanced_api_client(
    test_settings: Settings, mock_openai_sdk: MagicMock
) -> AsyncIterator[httpx.AsyncClient]:
    """Async HTTPX client wired to FastAPI app with mocked advanced OpenAI client."""
    app = create_app()
    adv_client = OpenAIAdvancedReviewClient(
        settings=test_settings,
        client=mock_openai_sdk,
    )
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_advanced_llm_client] = lambda: adv_client

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test"
    ) as client:
        yield client

    app.dependency_overrides.clear()


def test_advanced_ast_detects_performance_duplication_and_edge_cases() -> None:
    """AdvancedASTAnalyzer detects nested loops, string +=, duplication, and edge cases."""
    sample = (
        "def find_pairs(items):\n"
        "    out = ''\n"
        "    for i in range(1, len(items)):\n"
        "        for j in items:\n"
        "            out += 'x'\n"
        "    return out\n\n"
        "def calc_a(vals):\n"
        "    total = sum(vals)\n"
        "    return total / len(vals)\n\n"
        "def calc_b(vals):\n"
        "    total = sum(vals)\n"
        "    return total / len(vals)\n"
    )
    findings = AdvancedASTAnalyzer().analyze(sample)
    codes = {f.error_code for f in findings}

    assert "AST101" in codes  # nested loop
    assert "AST102" in codes  # string += in loop
    assert "AST201" in codes  # duplicate function calc_b
    assert "AST301" in codes  # unguarded division by len(vals)
    assert "AST302" in codes  # range(1, len(items))


async def test_advanced_review_performance_duplication_edge_cases_and_before_after(
    advanced_api_client: httpx.AsyncClient,
    mock_openai_sdk: MagicMock,
) -> None:
    """Advanced review returns 4D scoring, before/after diff, and behavior-preserving code."""
    original_code = (
        '"""Metrics helpers."""\n\n\n'
        "def has_duplicates(items: list[int]) -> bool:\n"
        '    """Check if items contain any duplicate."""\n'
        "    for i in range(len(items)):\n"
        "        for j in range(i + 1, len(items)):\n"
        "            if items[i] == items[j]:\n"
        "                return True\n"
        "    return False\n\n\n"
        "def mean_a(nums: list[float]) -> float:\n"
        '    """Compute mean."""\n'
        "    total = sum(nums)\n"
        "    return total / len(nums)\n\n\n"
        "def mean_b(nums: list[float]) -> float:\n"
        '    """Compute mean."""\n'
        "    total = sum(nums)\n"
        "    return total / len(nums)\n"
    )

    improved_code = (
        '"""Metrics helpers."""\n\n\n'
        "def has_duplicates(items: list[int]) -> bool:\n"
        '    """Check if items contain any duplicate in O(n) average time."""\n'
        "    return len(set(items)) < len(items)\n\n\n"
        "def _compute_mean(nums: list[float]) -> float:\n"
        '    """Shared helper to compute arithmetic mean."""\n'
        "    if not nums:\n"
        "        raise ValueError('nums must not be empty')\n"
        "    return sum(nums) / len(nums)\n\n\n"
        "def mean_a(nums: list[float]) -> float:\n"
        '    """Compute mean."""\n'
        "    return _compute_mean(nums)\n\n\n"
        "def mean_b(nums: list[float]) -> float:\n"
        '    """Compute mean."""\n'
        "    return _compute_mean(nums)\n"
    )

    mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
        json.dumps(
            {
                "summary": "Detected O(n^2) duplicate check, duplicated mean functions, and empty-list division risk.",
                "static_assessments": [],
                "additional_findings": [
                    {
                        "severity": "Medium",
                        "category": "Edge Case",
                        "line_number": 4,
                        "explanation": "Empty list returns False cleanly, but non-hashable elements would fail if switched to set.",
                        "suggested_fix": "Use a set when elements are hashable integers.",
                    }
                ],
                "complexity_insights": [
                    {
                        "target": "has_duplicates",
                        "time_complexity": "O(n^2) in worst case; O(n) average with set()",
                        "space_complexity": "O(1) original; O(n) with set()",
                        "evidence": "Visible nested loop over indices i and j.",
                        "confidence": "observed",
                    }
                ],
                "improved_code": improved_code,
                "change_explanations": [
                    {
                        "change_summary": "Replace nested loop with set-length check",
                        "reason": "Reduces duplicate check from O(n^2) to O(n) average time for hashable ints.",
                        "preserves_behavior": True,
                        "behavior_change_note": None,
                    },
                    {
                        "change_summary": "Extract _compute_mean and guard empty input",
                        "reason": "Removes duplication between mean_a and mean_b and raises explicit ValueError on empty input.",
                        "preserves_behavior": False,
                        "behavior_change_note": "Raises ValueError instead of ZeroDivisionError for empty lists.",
                    },
                ],
            }
        )
    )

    response = await advanced_api_client.post(
        "/api/v1/advanced-review", json={"code": original_code}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["ai_analysis_status"] == "completed"
    assert len(body["confirmed_issues"]) >= 3
    assert len(body["possible_improvements"]) == 2
    assert any(
        item["error_code"] == "ML_PERF001"
        and item["ai_verification"] == "Potential Risk"
        for item in body["possible_improvements"]
    )
    checks = {item["name"]: item for item in body["analysis_checks"]}
    assert checks["performance_memory_checks"]["status"] == "completed"
    assert checks["ai_deep_review"]["status"] == "completed"
    assert body["before_after"]["original_code"] == original_code
    assert body["before_after"]["suggested_code"] == improved_code
    assert "--- a/snippet.py" in body["before_after"]["unified_diff"]
    assert "+++ b/snippet.py" in body["before_after"]["unified_diff"]
    assert len(body["before_after"]["change_explanations"]) == 2
    assert len(body["complexity_insights"]) == 1

    dims = body["scoring"]["dimensions"]
    assert set(dims.keys()) == {
        "Correctness",
        "Maintainability",
        "Security",
        "Performance",
    }
    assert dims["Performance"]["score"] < 100
    assert dims["Maintainability"]["score"] < 100
    assert dims["Correctness"]["score"] < 100
    assert dims["Security"]["score"] == 100

    # Verify in test that the suggested code preserves intended behavior on valid inputs
    orig_ns: dict[str, object] = {}
    sugg_ns: dict[str, object] = {}
    exec(compile(original_code, "<orig>", "exec"), orig_ns)  # noqa: S102
    exec(compile(improved_code, "<sugg>", "exec"), sugg_ns)  # noqa: S102
    for sample_list in ([], [1, 2, 3], [1, 2, 1]):
        assert orig_ns["has_duplicates"](sample_list) == sugg_ns["has_duplicates"](sample_list)  # type: ignore[operator]
    assert orig_ns["mean_a"]([2.0, 4.0]) == sugg_ns["mean_a"]([2.0, 4.0])  # type: ignore[operator]


async def test_advanced_review_degrades_gracefully_on_bad_ai(
    advanced_api_client: httpx.AsyncClient,
    mock_openai_sdk: MagicMock,
) -> None:
    """Malformed AI output falls back to deterministic AST/static findings and 4D scoring."""
    mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
        "not-valid-json"
    )
    code = "def f(a):\n    return 1 / a\n"

    response = await advanced_api_client.post(
        "/api/v1/advanced-review", json={"code": code}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["ai_analysis_status"] == "degraded"
    assert body["possible_improvements"] == []
    assert len(body["confirmed_issues"]) >= 1
    assert body["before_after"]["suggested_code"] == code
    assert body["before_after"]["unified_diff"] == ""


async def test_advanced_review_builds_line_fixes_for_every_supported_language(
    advanced_api_client: httpx.AsyncClient,
    mock_openai_sdk: MagicMock,
    supported_language_review_cases: dict[str, tuple[str, int, str]],
) -> None:
    """Advanced review creates full-file comparisons across the supported languages."""
    for language, (code, line, replacement) in supported_language_review_cases.items():
        original_line = code.splitlines()[line - 1]
        expected_code = code.replace(original_line, replacement, 1)
        mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
            json.dumps(
                {
                    "summary": "A line-level correction is available.",
                    "static_assessments": [],
                    "additional_findings": [
                        {
                            "severity": "Medium",
                            "category": "Code Quality",
                            "line_number": line,
                            "end_line_number": line,
                            "explanation": "The example value needs correction.",
                            "suggested_fix": "Replace the referenced expression.",
                            "suggested_replacement_code": replacement,
                        }
                    ],
                    "complexity_insights": [],
                    "change_explanations": [],
                }
            )
        )

        response = await advanced_api_client.post(
            "/api/v1/advanced-review",
            json={"code": code, "language": language, "filename": f"sample.{language}"},
        )

        assert response.status_code == 200
        body = response.json()
        assert body["before_after"]["original_code"] == code
        assert body["before_after"]["suggested_code"] == expected_code
        assert body["before_after"]["unified_diff"]
        call = mock_openai_sdk.chat.completions.create.call_args.kwargs
        assert SUPPORTED_LANGUAGES[language].display_name in call["messages"][1]["content"]


async def test_advanced_review_applies_multiline_fixes_for_every_language(
    advanced_api_client: httpx.AsyncClient,
    mock_openai_sdk: MagicMock,
    multiline_language_review_cases: dict[str, tuple[str, int, str, str]],
) -> None:
    """Advanced review creates anchored full-file diffs for every supported language."""
    assert set(multiline_language_review_cases) == set(SUPPORTED_LANGUAGES)
    for language, (
        code,
        start_line,
        original_snippet,
        replacement,
    ) in multiline_language_review_cases.items():
        mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
            json.dumps(
                {
                    "summary": "A safe multi-line correction is available.",
                    "static_assessments": [],
                    "additional_findings": [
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
                    "complexity_insights": [],
                    "change_explanations": [],
                }
            )
        )

        response = await advanced_api_client.post(
            "/api/v1/advanced-review",
            json={"code": code, "language": language},
        )

        assert response.status_code == 200
        comparison = response.json()["before_after"]
        original_lines = code.splitlines()
        expected_lines = (
            original_lines[: start_line - 1]
            + replacement.splitlines()
            + original_lines[
                start_line - 1 + len(original_snippet.splitlines()) :
            ]
        )
        expected_code = "\n".join(expected_lines) + "\n"
        assert comparison["suggested_code"] == expected_code
        assert comparison["unified_diff"]
        assert f"-{original_snippet.splitlines()[0]}" in comparison["unified_diff"]
        assert f"+{replacement.splitlines()[0]}" in comparison["unified_diff"]
