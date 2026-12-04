"""Tests for Phase 6 evaluation metrics, dataset, large inputs, and scoring consistency."""

import json
from pathlib import Path
from unittest.mock import MagicMock

import httpx

from app.schemas.hybrid_review import HybridFinding
from app.schemas.review import IssueSeverity
from app.services.scoring import compute_dimensional_scores, compute_quality_score
from evaluation.metrics import (
    ExpectedFinding,
    PredictedFinding,
    compute_summary_metrics,
    match_findings,
)
from tests.conftest import make_chat_completion, valid_review_payload


def test_curated_dataset_covers_all_required_categories() -> None:
    """Curated dataset contains manually verified samples across all required groups."""
    dataset_path = Path("evaluation/dataset.json")
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))

    groups = {item["group"] for item in dataset}
    assert {
        "Clean Code",
        "Logical Bug",
        "Runtime Error",
        "Security",
        "Performance",
        "Edge Case",
        "Code Quality",
        "Multiple Issues",
    }.issubset(groups)
    assert len(dataset) >= 12


def test_metrics_precision_recall_f1_and_fpr() -> None:
    """Metrics module computes exact Precision, Recall, F1, and clean-sample FPR."""
    sample_results = [
        {
            "id": "clean",
            "expected_findings": [],
            "predicted_findings": [
                {
                    "category": "Code Quality",
                    "line_number": 1,
                    "description": "False alarm",
                    "source": "Static Analysis",
                }
            ],
            "ai_latency_ms": 0.0,
            "static_latency_ms": 10.0,
            "total_latency_ms": 10.0,
            "token_usage": None,
        },
        {
            "id": "bug",
            "expected_findings": [
                {
                    "category": "Logical Bug",
                    "line_number": 5,
                    "description": "Off by one",
                },
                {
                    "category": "Security",
                    "line_number": 9,
                    "description": "eval used",
                },
            ],
            "predicted_findings": [
                {
                    "category": "Logical Bug",
                    "line_number": 5,
                    "description": "Off by one",
                    "source": "AI Analysis",
                }
            ],
            "ai_latency_ms": 100.0,
            "static_latency_ms": 0.0,
            "total_latency_ms": 100.0,
            "token_usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
        },
    ]

    summary = compute_summary_metrics(
        approach="Test", sample_results=sample_results
    )
    assert summary.tp == 1
    assert summary.fp == 1
    assert summary.fn == 1
    assert summary.precision == 0.5
    assert summary.recall == 0.5
    assert summary.f1_score == 0.5
    assert summary.false_positive_rate == 1.0
    assert summary.category_accuracy == {"Logical Bug": 1.0, "Security": 0.0}
    assert summary.avg_total_tokens == 150.0


def test_match_findings_greedy_one_to_one() -> None:
    """Multiple predicted findings for one expected issue only count as 1 TP + 1 FP."""
    tp, fp, fn, _ = match_findings(
        expected=[ExpectedFinding("Security", 3, "Hardcoded key")],
        predicted=[
            PredictedFinding("Security", 3, "Hardcoded key 1", "Static Analysis"),
            PredictedFinding("Security", 3, "Hardcoded key 2", "AI Analysis"),
        ],
    )
    assert (tp, fp, fn) == (1, 1, 0)


def test_scoring_consistency_and_monotonicity() -> None:
    """Scoring is deterministic, bounded 0..100, and monotonic with severity/count."""
    def _make(sev: IssueSeverity, source: str = "Static Analysis") -> HybridFinding:
        return HybridFinding(
            source=source,  # type: ignore[arg-type]
            tool="ast" if source == "Static Analysis" else "openai",
            category="Security",
            severity=sev,
            line_number=1,
            error_code="X",
            explanation="Test",
            suggested_fix="Fix",
            confirmed=source == "Static Analysis",
            ai_verification="Confirmed" if source == "Static Analysis" else "AI Suggestion",
        )

    clean_score, _ = compute_quality_score([])
    low_score, _ = compute_quality_score([_make(IssueSeverity.LOW)])
    high_score, _ = compute_quality_score([_make(IssueSeverity.HIGH)])
    crit_score, _ = compute_quality_score([_make(IssueSeverity.CRITICAL)])
    many_crit_score, _ = compute_quality_score([_make(IssueSeverity.CRITICAL)] * 10)
    ai_high_score, _ = compute_quality_score([_make(IssueSeverity.HIGH, "AI Analysis")])

    assert clean_score == 100
    assert clean_score > low_score > high_score > crit_score >= many_crit_score == 0
    assert ai_high_score > high_score  # AI suggestions weighted 0.75 vs Static 1.0

    dims = compute_dimensional_scores([_make(IssueSeverity.HIGH)])
    assert dims.dimensions["Security"].score == 85
    assert dims.dimensions["Performance"].score == 100


async def test_large_input_within_limit_and_malformed_code(
    api_client: httpx.AsyncClient, mock_openai_sdk: MagicMock
) -> None:
    """Large valid-size inputs succeed and malformed Python syntax is handled gracefully."""
    mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
        valid_review_payload()
    )
    large_code = "def f(x: int) -> int:\n    return x + 1\n" * 400
    assert len(large_code) < 50000

    resp_large = await api_client.post(
        "/api/v1/review", json={"code": large_code}
    )
    assert resp_large.status_code == 200

    resp_malformed_static = await api_client.post(
        "/api/v1/static-review", json={"code": "def broken(:\n    pass\n"}
    )
    assert resp_malformed_static.status_code == 200
    assert resp_malformed_static.json()["syntax_valid"] is False
