"""Streamlit Evaluation Dashboard for CodeReviewer AI."""

import json
from pathlib import Path

import pandas as pd
import streamlit as st

RESULTS_JSON = Path(__file__).parent / "results" / "evaluation_results.json"

st.set_page_config(page_title="CodeReviewer AI — Evaluation", layout="wide")
st.title("CodeReviewer AI — Evaluation Dashboard")

if not RESULTS_JSON.exists():
    st.warning(
        "No evaluation results found yet. Run `python -m evaluation.run_evaluation` first."
    )
    st.stop()

data = json.loads(RESULTS_JSON.read_text(encoding="utf-8"))
summaries = data.get("summaries", [])
summary_df = pd.DataFrame(summaries)

st.caption(
    f"Dataset: `{data.get('dataset_path')}` | Model: `{data.get('model')}` | "
    f"Total Test Samples: **{data.get('total_samples')}**"
)

# Top-level comparison table
st.subheader("1. Approach Comparison (AI-only vs Static-only vs Combined Hybrid)")
display_cols = [
    "approach",
    "total_samples",
    "precision",
    "recall",
    "f1_score",
    "fp",
    "false_positive_rate",
    "avg_ai_latency_ms",
    "avg_static_latency_ms",
    "avg_total_latency_ms",
    "avg_total_tokens",
    "estimated_total_cost_usd",
]
st.dataframe(summary_df[display_cols], use_container_width=True)

col1, col2 = st.columns(2)
with col1:
    st.subheader("Precision / Recall / F1 Score")
    chart_df = summary_df.set_index("approach")[["precision", "recall", "f1_score"]]
    st.bar_chart(chart_df)

with col2:
    st.subheader("Average Latency (ms)")
    latency_df = summary_df.set_index("approach")[
        ["avg_static_latency_ms", "avg_ai_latency_ms", "avg_total_latency_ms"]
    ]
    st.bar_chart(latency_df)

# Category-wise performance
st.subheader("2. Category-Wise Detection Accuracy (Recall)")
cat_rows = []
for row in summaries:
    entry = {"approach": row["approach"]}
    entry.update(row.get("category_accuracy", {}))
    cat_rows.append(entry)
cat_df = pd.DataFrame(cat_rows).set_index("approach")
st.dataframe(cat_df, use_container_width=True)
st.bar_chart(cat_df)

# Per-sample inspection
st.subheader("3. Sample-Level Results")
selected_approach = st.selectbox(
    "Select Approach",
    ["ai_only", "static_only", "combined_hybrid"],
)
rows = data.get("experiments", {}).get(selected_approach, [])
st.json(rows)
