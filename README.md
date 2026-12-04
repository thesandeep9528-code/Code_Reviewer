<div align="center">

# CodeReviewer AI

**Hybrid AI + Deterministic Static Analysis Platform for Python Code & GitHub Repositories**

[![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)](#)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110%2B-009688?logo=fastapi&logoColor=white)](#)
[![OpenAI](https://img.shields.io/badge/OpenAI-SDK-412991?logo=openai&logoColor=white)](#)
[![Streamlit](https://img.shields.io/badge/Streamlit-UI-FF4B4B?logo=streamlit&logoColor=white)](#)
[![Tests](https://img.shields.io/badge/Pytest-50%20Passed-2EA44F)](#)

*Combines **Pylint**, **Bandit**, and **Python AST** with **OpenAI LLM** verification to deliver explainable, line-accurate, and deterministically scored code reviews — without ever executing submitted code.*

</div>

---

## Table of Contents

- [Key Features](#key-features)
- [End-to-End Working Workflow](#end-to-end-working-workflow)
- [System Architecture](#system-architecture)
- [Project Structure](#project-structure)
- [Quick Start](#quick-start)
- [API Reference](#api-reference)
- [Deterministic Scoring Formula](#deterministic-scoring-formula)
- [Evaluation Results](#evaluation-results)
- [Deployment](#deployment)
- [Testing](#testing)
- [Known Limitations](#known-limitations)

---

## Key Features

| Capability | Description |
| :--- | :--- |
| **AI Code Review** | Analyzes logical bugs, runtime errors, edge cases, code quality, readability, performance, and security via OpenAI SDK (`json_object` mode + Pydantic validation). |
| **Deterministic Static Analysis** | Runs **Pylint** (quality/style), **Bandit** (security), and **Python AST** (unused imports/vars, cyclomatic complexity, nesting, mutable defaults, bare `except`, unreachable code) with cross-tool deduplication. |
| **Hybrid Review Engine** | Merges static findings with AI verification, preserves finding provenance (`Static Analysis` vs `AI Analysis`), never discards disputed static findings, and degrades gracefully if the AI API fails. |
| **Advanced Deep Review** | Detects nested-loop/string-concat performance patterns, duplicated functions/blocks, and division/off-by-one edge cases; produces `difflib` before/after diffs and 4D scores (`Correctness`, `Maintainability`, `Security`, `Performance`). |
| **GitHub Repo Review** | Fetches public repository trees via GitHub REST API, filters out `.venv`, `node_modules`, `.git`, caches, binaries, and large generated files, lets users pick Python files, and aggregates repo-wide metrics. |
| **Review History** | Persists completed reviews to JSON and lets users reopen full historical reports from the UI or API. |
| **Evaluation & Dashboard** | Curated 12-sample benchmark dataset comparing AI-only, Static-only, and Combined Hybrid on Precision, Recall, F1, Clean-Sample FPR, Latency, and Token Cost. |

---

## End-to-End Working Workflow

<div align="center">

![CodeReviewer AI 3D End-to-End Workflow](docs/workflow-3d.jpg)

</div>

### 1. Direct & Hybrid Code Review Workflow

```text
  [1] User / Streamlit UI
         │  POST /api/v1/hybrid-review (or /review, /advanced-review)
         ▼
  [2] FastAPI Route & Pydantic Validation
         │  Checks: non-empty Python code, <= max_code_length
         ▼
  [3] Deterministic Static Analysis (Never Executes Code)
         ├──► AST Analyzer      (unused imports/vars, complexity, edge cases)
         ├──► Pylint Subprocess (code quality, style, runtime checks)
         └──► Bandit Subprocess (security vulnerabilities, hardcoded secrets)
         │
         ▼
  [4] Finding Normalizer & Deduplicator
         │  Collapses duplicate issues across AST, Pylint, and Bandit
         ▼
  [5] OpenAI LLM Verification & Enrichment
         │  Verifies static findings, explains impact, finds logical/edge bugs
         ▼
  [6] Merger + Deterministic Quality Scorer (0–100)
         │  Preserves provenance (Static Analysis vs AI Analysis), never drops disputed static issues
         ▼
  [7] Save to Review History & Return Structured JSON Report
```

<details>
<summary>Interactive Mermaid Flowchart (renders on GitHub)</summary>

```mermaid
flowchart LR
    A["User / Streamlit UI"] -->|"POST Python Code"| B["FastAPI Route & Pydantic Validation"]
    B -->|"Non-empty, Python-only, <= max_code_length"| C["Static Analysis Service"]
    C --> C1["AST Analyzer"]
    C --> C2["Pylint Subprocess"]
    C --> C3["Bandit Subprocess"]
    C1 & C2 & C3 --> D["Finding Normalizer & Deduplicator"]
    D --> E["Hybrid LLM Prompt Builder (Line-Numbered Code + Static Findings)"]
    E -->|"AsyncOpenAI"| F["AI Verification & Edge/Logic Analysis"]
    F --> G["Merger & Provenance Tagging (Confirmed / Disputed / AI Suggestion)"]
    G --> H["Deterministic Quality Scorer (0-100)"]
    H --> I["Save to Review History & Return JSON Report"]
```

</details>

### 2. GitHub Repository Review Workflow

```text
  [1] User enters public GitHub URL in Streamlit UI
         │
         ▼
  [2] POST /api/v1/github-review/files
         │  Fetches default branch + recursive tree via GitHub REST API
         │  Ignores .venv, node_modules, .git, __pycache__, build/dist, binaries, large files
         ▼
  [3] User selects Python (.py) files in UI & clicks "Start Repository Review"
         │
         ▼
  [4] POST /api/v1/github-review (selected_files)
         │  Fetches each selected file's UTF-8 content -> runs Hybrid Review Engine
         ▼
  [5] Aggregates Repo Quality Score, Severity Distribution & Most Problematic Files
         │  Saves report to Review History & renders file-wise findings in UI
```

<details>
<summary>Interactive Mermaid Sequence Diagram (renders on GitHub)</summary>

```mermaid
sequenceDiagram
    actor User
    participant UI as Streamlit Frontend
    participant API as FastAPI Backend
    participant GH as GitHub REST API
    participant Engine as Hybrid Review Engine

    User->>UI: Enter public GitHub URL
    UI->>API: POST /api/v1/github-review/files
    API->>GH: GET /repos/{owner}/{repo} & /git/trees/{branch}?recursive=1
    GH-->>API: Default branch + file tree metadata
    API-->>UI: Filtered list of supported .py files
    User->>UI: Select Python files & click Start Review
    UI->>API: POST /api/v1/github-review (selected_files)
    loop For each selected file
        API->>GH: GET /contents/{file_path}?ref={branch}
        API->>Engine: Run Hybrid Review (Static + AI + Score)
    end
    API-->>UI: Aggregated Repo Score, Severity Distribution & File Reports
```

</details>

### 3. Safety & Execution Guarantee
- **Zero Code Execution**: Submitted snippets and repository files are parsed strictly as text/AST or scanned in isolated temporary directories by Pylint/Bandit subprocesses. User code is **never** imported, `eval()`ed, or executed.
- **Credential Isolation**: `OPENAI_API_KEY` is read exclusively from environment variables (`.env`) and never logged or returned in API responses.

---

## System Architecture

```text
Streamlit Frontend (frontend/app.py)
   │  HTTP (BACKEND_API_URL)
   ▼
FastAPI Backend (app/main.py)
   ├── /api/v1/review              ──► AI-Only Review (OpenAI SDK)
   ├── /api/v1/static-review       ──► Pylint + Bandit + AST + FindingNormalizer
   ├── /api/v1/hybrid-review       ──► Static Analysis + AI Verification + Deterministic Score
   ├── /api/v1/advanced-review     ──► Deep AST (Perf/Dup/Edge) + Before/After Diff + 4D Scoring
   ├── /api/v1/github-review/files ──► Public GitHub Tree Filter (.py files)
   ├── /api/v1/github-review       ──► Per-File Hybrid Review + Repo Aggregation
   └── /api/v1/history             ──► JSON-Backed Review History Store
```

---

## Project Structure

```text
code Reviewer/
├── app/
│   ├── main.py                        # FastAPI app factory & domain exception handlers
│   ├── api/
│   │   ├── dependencies.py            # Dependency injection providers
│   │   └── routes/                    # health, review, static_review, hybrid_review, advanced_review, github_review, history
│   ├── core/                          # config.py (env settings), exceptions.py, logging.py
│   ├── prompts/                       # python_review.py, hybrid_review.py, advanced_review.py
│   ├── schemas/                       # Pydantic v2 request/response schemas
│   └── services/                      # Analyzers, LLM clients, normalizer, scoring, GitHub client, history store
├── evaluation/
│   ├── dataset.json                   # 12 manually verified Python evaluation samples
│   ├── metrics.py                     # Precision, Recall, F1, FPR, latency, token/cost metrics
│   ├── run_evaluation.py              # Reproducible 3-way experiment runner
│   ├── dashboard.py                   # Streamlit evaluation dashboard
│   └── results/                       # evaluation_results.json & summary_metrics.csv
├── frontend/
│   └── app.py                         # Minimal 3-section Streamlit UI
├── tests/                             # 50 automated pytest tests (mocked LLM & GitHub API)
├── .env.example                       # Environment variable template
├── Dockerfile                         # Containerized deployment setup
└── requirements.txt                   # Python dependencies
```

---

## Quick Start

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Configure Environment Variables
```bash
cp .env.example .env
```
Edit `.env` and set your `OPENAI_API_KEY` (and optionally `OPENAI_MODEL`, default `gpt-4o-mini`).

### 3. Run the FastAPI Backend
```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
- **API Base**: `http://127.0.0.1:8000`
- **Swagger UI**: `http://127.0.0.1:8000/docs`

### 4. Run the Streamlit Frontend
In a separate terminal:
```bash
python -m streamlit run frontend/app.py
```

### 5. (Optional) Run the Evaluation Dashboard
```bash
python -m streamlit run evaluation/dashboard.py
```

---

## API Reference

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | Service health check |
| `POST` | `/api/v1/review` | AI-only Python code review |
| `POST` | `/api/v1/static-review` | Deterministic Pylint + Bandit + AST analysis |
| `POST` | `/api/v1/hybrid-review` | Consolidated static + AI review with deterministic score |
| `POST` | `/api/v1/advanced-review` | Deep AST checks, unified before/after diff, and 4D scoring |
| `POST` | `/api/v1/github-review/files` | Discover supported `.py` files in a public GitHub repo |
| `POST` | `/api/v1/github-review` | Run hybrid review on selected GitHub repository files |
| `GET` | `/api/v1/history` | List saved review summaries |
| `GET` | `/api/v1/history/{review_id}` | Retrieve a full saved review report |

---

## Deterministic Scoring Formula

Quality scores are **never** generated by the LLM; they are computed deterministically in [`app/services/scoring.py`](app/services/scoring.py):

$$\text{score} = \text{clamp}\Big(0,\ 100,\ \text{round}\big(100 - \sum (\text{severity\_weight} \times \text{source\_weight})\big)\Big)$$

- **Severity Weights**: `Critical = 25`, `High = 15`, `Medium = 7`, `Low = 2`
- **Source Weights**: `Static Analysis = 1.0`, `AI Analysis = 0.75`
- **Advanced 4D Scoring**: Computes independent `0–100` scores for **Correctness**, **Maintainability**, **Security**, and **Performance**.

---

## Evaluation Results

Measured on `evaluation/dataset.json` (12 curated samples, `gpt-4o-mini`) via `python -m evaluation.run_evaluation`:

| Approach | TP | FP | FN | Precision | Recall | F1 Score | Clean-Sample FPR | Avg Latency (ms) | Est. Cost (USD) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **AI-only** | 12 | 2 | 5 | 0.8571 | 0.7059 | 0.7742 | 0.50 | 4721.71 | \$0.002677 |
| **Static-only** | 9 | 1 | 8 | 0.9000 | 0.5294 | 0.6667 | 0.00 | 2555.50 | \$0.000000 |
| **Combined Hybrid** | 15 | 2 | 2 | 0.8824 | 0.8824 | **0.8824** | 0.50 | 7867.15 | \$0.002915 |

> **Key Takeaway**: Combining deterministic static analysis with AI verification improved **Recall** from `0.5294` (Static-only) and `0.7059` (AI-only) to **`0.8824`**, achieving the highest overall **F1 Score (`0.8824`)**.

---

## Deployment

### Docker
```bash
docker build -t codereviewer-ai .
docker run --env-file .env -p 8000:8000 codereviewer-ai
```

### Streamlit Frontend (Connected to Deployed Backend)
```bash
BACKEND_API_URL=https://your-backend-url python -m streamlit run frontend/app.py --server.port 8501 --server.address 0.0.0.0
```

---

## Testing

```bash
python -m pytest -v
```
- **50/50 tests passing** with mocked OpenAI and GitHub API responses, plus real Pylint, Bandit, and Python AST execution.

---

## Known Limitations

- Supports **Python** source code and **public** GitHub repositories only.
- Static analysis inspects single-file syntax and patterns without cross-file symbol resolution or runtime execution.
- AI review findings are heuristic suggestions and do not guarantee detection of every bug.
- Evaluation dataset contains 12 curated samples (including 2 clean samples), so single-sample variance affects Clean-Sample FPR.
