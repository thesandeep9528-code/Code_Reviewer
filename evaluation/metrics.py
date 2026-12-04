"""Evaluation metrics calculation for CodeReviewer AI experiments."""

from dataclasses import dataclass, field

# Canonical category mapping so equivalent labels across tools/AI align fairly.
_CANONICAL_CATEGORY: dict[str, str] = {
    "logical bug": "Logical Bug",
    "runtime error": "Runtime Error",
    "edge case": "Edge Case",
    "security": "Security",
    "performance": "Performance",
    "code quality": "Code Quality",
    "readability": "Code Quality",
    "unused import": "Code Quality",
    "unused variable": "Code Quality",
    "complexity": "Code Quality",
    "function structure": "Code Quality",
    "code duplication": "Code Quality",
    "syntax error": "Syntax Error",
}

# Compatible category pairs (e.g. division by zero may be labeled Runtime Error or Edge Case).
_COMPATIBLE_CATEGORIES: dict[str, set[str]] = {
    "Runtime Error": {"Runtime Error", "Edge Case", "Logical Bug"},
    "Edge Case": {"Edge Case", "Runtime Error", "Logical Bug"},
    "Logical Bug": {"Logical Bug", "Edge Case", "Runtime Error"},
    "Code Quality": {"Code Quality"},
    "Security": {"Security"},
    "Performance": {"Performance"},
}


def canonicalize_category(category: str) -> str:
    """Map tool/AI category labels into canonical evaluation categories."""
    return _CANONICAL_CATEGORY.get(category.strip().lower(), category.strip())


@dataclass
class ExpectedFinding:
    """Ground-truth finding from the manually curated dataset."""

    category: str
    line_number: int | None
    description: str


@dataclass
class PredictedFinding:
    """Normalized predicted finding from an evaluated review approach."""

    category: str
    line_number: int | None
    description: str
    source: str


@dataclass
class EvaluationSummary:
    """Aggregated evaluation metrics for one review approach."""

    approach: str
    total_samples: int
    clean_samples: int
    clean_samples_with_fp: int
    tp: int
    fp: int
    fn: int
    precision: float
    recall: float
    f1_score: float
    false_positive_rate: float
    category_accuracy: dict[str, float] = field(default_factory=dict)
    avg_ai_latency_ms: float = 0.0
    avg_static_latency_ms: float = 0.0
    avg_total_latency_ms: float = 0.0
    avg_prompt_tokens: float = 0.0
    avg_completion_tokens: float = 0.0
    avg_total_tokens: float = 0.0
    estimated_total_cost_usd: float = 0.0


def match_findings(
    expected: list[ExpectedFinding],
    predicted: list[PredictedFinding],
    line_tolerance: int = 1,
) -> tuple[int, int, int, dict[str, tuple[int, int]]]:
    """Match predicted findings to expected findings greedily 1-to-1.

    Returns (tp, fp, fn, per_category_counts) where per_category_counts maps
    canonical expected category -> (matched_tp, total_expected).
    """
    matched_expected: set[int] = set()
    matched_predicted: set[int] = set()
    cat_totals: dict[str, int] = {}
    cat_hits: dict[str, int] = {}

    for exp in expected:
        exp_cat = canonicalize_category(exp.category)
        cat_totals[exp_cat] = cat_totals.get(exp_cat, 0) + 1

    for pred_idx, pred in enumerate(predicted):
        pred_cat = canonicalize_category(pred.category)
        for exp_idx, exp in enumerate(expected):
            if exp_idx in matched_expected:
                continue
            exp_cat = canonicalize_category(exp.category)
            compatible = _COMPATIBLE_CATEGORIES.get(exp_cat, {exp_cat})
            if pred_cat not in compatible:
                continue

            if (
                exp.line_number is not None
                and pred.line_number is not None
                and abs(exp.line_number - pred.line_number) > line_tolerance
            ):
                continue

            matched_expected.add(exp_idx)
            matched_predicted.add(pred_idx)
            cat_hits[exp_cat] = cat_hits.get(exp_cat, 0) + 1
            break

    tp = len(matched_expected)
    fp = len(predicted) - len(matched_predicted)
    fn = len(expected) - len(matched_expected)
    per_cat = {
        cat: (cat_hits.get(cat, 0), total) for cat, total in cat_totals.items()
    }
    return tp, fp, fn, per_cat


def compute_summary_metrics(
    *,
    approach: str,
    sample_results: list[dict[str, object]],
) -> EvaluationSummary:
    """Compute Precision, Recall, F1, False Positive Rate, Category Accuracy, Latency, and Cost."""
    total_tp = 0
    total_fp = 0
    total_fn = 0
    clean_samples = 0
    clean_samples_with_fp = 0
    cat_hits: dict[str, int] = {}
    cat_totals: dict[str, int] = {}

    ai_latencies: list[float] = []
    static_latencies: list[float] = []
    total_latencies: list[float] = []
    prompt_tokens: list[int] = []
    completion_tokens: list[int] = []
    total_tokens: list[int] = []

    for row in sample_results:
        expected = [ExpectedFinding(**e) for e in row["expected_findings"]]  # type: ignore[arg-type]
        predicted = [PredictedFinding(**p) for p in row["predicted_findings"]]  # type: ignore[arg-type]

        tp, fp, fn, per_cat = match_findings(expected, predicted)
        total_tp += tp
        total_fp += fp
        total_fn += fn

        if not expected:
            clean_samples += 1
            if fp > 0:
                clean_samples_with_fp += 1

        for cat, (hits, total) in per_cat.items():
            cat_hits[cat] = cat_hits.get(cat, 0) + hits
            cat_totals[cat] = cat_totals.get(cat, 0) + total

        ai_latencies.append(float(row.get("ai_latency_ms", 0.0)))
        static_latencies.append(float(row.get("static_latency_ms", 0.0)))
        total_latencies.append(float(row.get("total_latency_ms", 0.0)))

        usage = row.get("token_usage")
        if isinstance(usage, dict):
            prompt_tokens.append(int(usage.get("prompt_tokens", 0)))
            completion_tokens.append(int(usage.get("completion_tokens", 0)))
            total_tokens.append(int(usage.get("total_tokens", 0)))

    precision = total_tp / (total_tp + total_fp) if (total_tp + total_fp) > 0 else 0.0
    recall = total_tp / (total_tp + total_fn) if (total_tp + total_fn) > 0 else 0.0
    f1 = (
        2 * precision * recall / (precision + recall)
        if (precision + recall) > 0
        else 0.0
    )
    # False Positive Rate measured over clean (negative) samples: clean_samples_with_fp / clean_samples
    fpr = clean_samples_with_fp / clean_samples if clean_samples > 0 else 0.0

    category_accuracy = {
        cat: round(cat_hits.get(cat, 0) / total, 4)
        for cat, total in sorted(cat_totals.items())
        if total > 0
    }

    n = max(len(sample_results), 1)
    sum_prompt = sum(prompt_tokens)
    sum_completion = sum(completion_tokens)
    # Estimated gpt-4o-mini rates: $0.15 / 1M input tokens, $0.60 / 1M output tokens
    est_cost = (sum_prompt * 0.15 + sum_completion * 0.60) / 1_000_000

    return EvaluationSummary(
        approach=approach,
        total_samples=len(sample_results),
        clean_samples=clean_samples,
        clean_samples_with_fp=clean_samples_with_fp,
        tp=total_tp,
        fp=total_fp,
        fn=total_fn,
        precision=round(precision, 4),
        recall=round(recall, 4),
        f1_score=round(f1, 4),
        false_positive_rate=round(fpr, 4),
        category_accuracy=category_accuracy,
        avg_ai_latency_ms=round(sum(ai_latencies) / n, 2),
        avg_static_latency_ms=round(sum(static_latencies) / n, 2),
        avg_total_latency_ms=round(sum(total_latencies) / n, 2),
        avg_prompt_tokens=round(sum_prompt / len(prompt_tokens), 2) if prompt_tokens else 0.0,
        avg_completion_tokens=round(sum_completion / len(completion_tokens), 2) if completion_tokens else 0.0,
        avg_total_tokens=round(sum(total_tokens) / len(total_tokens), 2) if total_tokens else 0.0,
        estimated_total_cost_usd=round(est_cost, 6),
    )
