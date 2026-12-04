"""Reproducible evaluation runner comparing AI-only, Static-only, and Hybrid reviews."""

import asyncio
from dataclasses import asdict
import csv
import json
from pathlib import Path
import time

from app.core.config import get_settings
from app.prompts.hybrid_review import (
    HYBRID_REVIEW_SYSTEM_PROMPT,
    build_hybrid_review_user_prompt,
)
from app.schemas.review import CodeReviewRequest
from app.schemas.static_analysis import StaticAnalysisRequest
from app.services.hybrid_llm_client import OpenAIHybridReviewClient
from app.services.hybrid_review_service import HybridReviewService
from app.services.llm_client import OpenAICodeReviewClient
from app.services.review_service import ReviewService
from app.services.static_analysis_service import StaticAnalysisService
from evaluation.metrics import compute_summary_metrics

DATASET_PATH = Path(__file__).parent / "dataset.json"
RESULTS_DIR = Path(__file__).parent / "results"
RESULTS_JSON_PATH = RESULTS_DIR / "evaluation_results.json"
SUMMARY_CSV_PATH = RESULTS_DIR / "summary_metrics.csv"


async def evaluate_all() -> dict[str, object]:
    """Run all three review approaches on the curated dataset and persist results."""
    settings = get_settings()
    dataset = json.loads(DATASET_PATH.read_text(encoding="utf-8"))

    ai_client = OpenAICodeReviewClient(settings=settings)
    ai_service = ReviewService(llm_client=ai_client, settings=settings)

    static_service = StaticAnalysisService(settings=settings)

    hybrid_llm_client = OpenAIHybridReviewClient(settings=settings)
    hybrid_service = HybridReviewService(
        settings=settings,
        static_service=static_service,
        hybrid_llm_client=hybrid_llm_client,
    )

    ai_rows: list[dict[str, object]] = []
    static_rows: list[dict[str, object]] = []
    hybrid_rows: list[dict[str, object]] = []

    for sample in dataset:
        sample_id = sample["id"]
        code = sample["code"]
        expected = sample["expected_findings"]

        # A. AI-only review
        t0 = time.perf_counter()
        ai_error: str | None = None
        ai_preds: list[dict[str, object]] = []
        try:
            ai_res = await ai_service.review_code(CodeReviewRequest(code=code))
            ai_preds = [
                {
                    "category": i.category.value,
                    "line_number": i.line_number,
                    "description": i.explanation,
                    "source": "AI Analysis",
                }
                for i in ai_res.issues
            ]
        except Exception as exc:
            ai_error = str(exc)
        ai_ms = (time.perf_counter() - t0) * 1000
        ai_rows.append(
            {
                "id": sample_id,
                "group": sample["group"],
                "expected_findings": expected,
                "predicted_findings": ai_preds,
                "ai_latency_ms": round(ai_ms, 2),
                "static_latency_ms": 0.0,
                "total_latency_ms": round(ai_ms, 2),
                "token_usage": ai_client.last_usage,
                "error": ai_error,
            }
        )

        # B. Static-only review
        t1 = time.perf_counter()
        static_res = await static_service.analyze_code(
            StaticAnalysisRequest(code=code)
        )
        static_ms = (time.perf_counter() - t1) * 1000
        static_preds = [
            {
                "category": f.category,
                "line_number": f.line_number,
                "description": f.description,
                "source": "Static Analysis",
            }
            for f in static_res.findings
        ]
        static_rows.append(
            {
                "id": sample_id,
                "group": sample["group"],
                "expected_findings": expected,
                "predicted_findings": static_preds,
                "ai_latency_ms": 0.0,
                "static_latency_ms": round(static_ms, 2),
                "total_latency_ms": round(static_ms, 2),
                "token_usage": None,
                "error": None,
            }
        )

        # C. Combined Hybrid review (measuring static vs AI latency separately)
        t_static_start = time.perf_counter()
        hybrid_static = await static_service.analyze_code(
            StaticAnalysisRequest(code=code)
        )
        h_static_ms = (time.perf_counter() - t_static_start) * 1000

        t_ai_start = time.perf_counter()
        hybrid_error: str | None = None
        try:
            prompt = build_hybrid_review_user_prompt(
                code=code, static_findings=hybrid_static.findings
            )
            ai_out = await hybrid_llm_client.review_with_context(
                system_prompt=HYBRID_REVIEW_SYSTEM_PROMPT,
                user_prompt=prompt,
            )
            merged = hybrid_service._merge_findings(
                static_findings=hybrid_static.findings,
                ai_output=ai_out,
            )
        except Exception as exc:
            hybrid_error = str(exc)
            merged = hybrid_service._merge_findings(
                static_findings=hybrid_static.findings,
                ai_output=None,
            )
        h_ai_ms = (time.perf_counter() - t_ai_start) * 1000
        hybrid_preds = [
            {
                "category": f.category,
                "line_number": f.line_number,
                "description": f.explanation,
                "source": f.source,
            }
            for f in merged
        ]
        hybrid_rows.append(
            {
                "id": sample_id,
                "group": sample["group"],
                "expected_findings": expected,
                "predicted_findings": hybrid_preds,
                "ai_latency_ms": round(h_ai_ms, 2),
                "static_latency_ms": round(h_static_ms, 2),
                "total_latency_ms": round(h_static_ms + h_ai_ms, 2),
                "token_usage": hybrid_llm_client.last_usage,
                "error": hybrid_error,
            }
        )

    summaries = [
        asdict(compute_summary_metrics(approach="AI-only", sample_results=ai_rows)),
        asdict(compute_summary_metrics(approach="Static-only", sample_results=static_rows)),
        asdict(compute_summary_metrics(approach="Combined Hybrid", sample_results=hybrid_rows)),
    ]

    output_payload: dict[str, object] = {
        "dataset_path": str(DATASET_PATH.name),
        "model": settings.openai_model,
        "total_samples": len(dataset),
        "summaries": summaries,
        "experiments": {
            "ai_only": ai_rows,
            "static_only": static_rows,
            "combined_hybrid": hybrid_rows,
        },
    }

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    RESULTS_JSON_PATH.write_text(
        json.dumps(output_payload, indent=2), encoding="utf-8"
    )
    _write_summary_csv(summaries)
    return output_payload


def _write_summary_csv(summaries: list[dict[str, object]]) -> None:
    fieldnames = [
        "approach",
        "total_samples",
        "clean_samples",
        "clean_samples_with_fp",
        "tp",
        "fp",
        "fn",
        "precision",
        "recall",
        "f1_score",
        "false_positive_rate",
        "avg_ai_latency_ms",
        "avg_static_latency_ms",
        "avg_total_latency_ms",
        "avg_total_tokens",
        "estimated_total_cost_usd",
    ]
    with SUMMARY_CSV_PATH.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in summaries:
            writer.writerow({k: row.get(k) for k in fieldnames})


if __name__ == "__main__":
    asyncio.run(evaluate_all())
