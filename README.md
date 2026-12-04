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
- [Project Structure](#project-structure)
- [Engineering Decisions & Problem Solving](#engineering-decisions--problem-solving)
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

> *Interactive 2D diagrams below support zoom in/out and pan left/right directly on GitHub.*

### 1. Direct & Hybrid Code Review Workflow

```mermaid
%%{init: {'theme': 'base', 'themeVariables': { 'fontSize': '18px', 'fontFamily': 'Segoe UI, Inter, Arial, sans-serif', 'primaryTextColor': '#ffffff', 'lineColor': '#64748b' }}}%%
flowchart TD
    A["1. User / Streamlit UI<br/>Paste Python Code"]:::ui --> B["2. FastAPI Validation<br/>Non-empty Python & Size Check"]:::api
    B --> C["3. Static Analysis Engine<br/>(Never Executes Code)"]:::static

    C --> C1["AST Analyzer<br/>Complexity, Unused, Edge Cases"]:::tool
    C --> C2["Pylint Subprocess<br/>Code Quality & Style"]:::tool
    C --> C3["Bandit Subprocess<br/>Security & Secrets"]:::tool

    C1 & C2 & C3 --> D["4. Normalizer & Deduplicator<br/>Merge Duplicate Tool Findings"]:::norm
    D --> E["5. Hybrid Prompt Builder<br/>Line-Numbered Code + Static Findings"]:::ai
    E --> F["6. OpenAI LLM Verification<br/>Verify Static + Find Logic/Edge Bugs"]:::ai
    F --> G["7. Merger & Provenance<br/>Confirmed | Disputed | AI Suggestion"]:::merge
    G --> H["8. Deterministic Scorer (0-100)<br/>Transparent Severity x Source Weights"]:::score
    H --> I["9. Save to History & Return JSON"]:::output

    classDef ui fill:#2563eb,stroke:#1d4ed8,stroke-width:2px,color:#ffffff
    classDef api fill:#0891b2,stroke:#0e7490,stroke-width:2px,color:#ffffff
    classDef static fill:#d97706,stroke:#b45309,stroke-width:2px,color:#ffffff
    classDef tool fill:#f59e0b,stroke:#d97706,stroke-width:2px,color:#111827
    classDef norm fill:#ea580c,stroke:#c2410c,stroke-width:2px,color:#ffffff
    classDef ai fill:#7c3aed,stroke:#6d28d9,stroke-width:2px,color:#ffffff
    classDef merge fill:#db2777,stroke:#be185d,stroke-width:2px,color:#ffffff
    classDef score fill:#059669,stroke:#047857,stroke-width:2px,color:#ffffff
    classDef output fill:#16a34a,stroke:#15803d,stroke-width:2px,color:#ffffff
```

### 2. GitHub Repository Review Workflow

```mermaid
%%{init: {'theme': 'base', 'themeVariables': { 'fontSize': '16px', 'fontFamily': 'Segoe UI, Inter, Arial, sans-serif', 'actorBkg': '#2563eb', 'actorBorder': '#1d4ed8', 'actorTextColor': '#ffffff', 'noteBkgColor': '#fef3c7', 'noteTextColor': '#111827', 'signalColor': '#334155', 'signalTextColor': '#0f172a' }}}%%
sequenceDiagram
    actor User
    participant UI as Streamlit UI
    participant API as FastAPI Backend
    participant GH as GitHub REST API
    participant Engine as Hybrid Engine

    rect rgb(239, 246, 255)
        User->>UI: 1. Enter Public GitHub Repo URL
        UI->>API: 2. POST /api/v1/github-review/files
        API->>GH: 3. Fetch Default Branch & File Tree
        GH-->>API: Tree Metadata (.py, .venv, node_modules, etc.)
        API-->>UI: 4. Return Filtered Python (.py) Files
    end

    rect rgb(245, 243, 255)
        User->>UI: 5. Select Files & Click Start Review
        UI->>API: 6. POST /api/v1/github-review (selected_files)
        loop Each Selected Python File
            API->>GH: Fetch UTF-8 File Content
            API->>Engine: Run Static + AI + Deterministic Score
        end
    end

    rect rgb(236, 253, 245)
        API-->>UI: 7. Repo Score, Severity Breakdown & File Reports
    end
```

### 3. Safety & Execution Guarantee
- **Zero Code Execution**: Submitted snippets and repository files are parsed strictly as text/AST or scanned in isolated temporary directories by Pylint/Bandit subprocesses. User code is **never** imported, `eval()`ed, or executed.
- **Credential Isolation**: `OPENAI_API_KEY` is read exclusively from environment variables (`.env`) and never logged or returned in API responses.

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

## Engineering Decisions & Problem Solving

| Decision | Issue / Challenge | Solution / Fix |
| :--- | :--- | :--- |
| **Structured OpenAI Integration** (`AsyncOpenAI` with `json_object` mode + Pydantic v2 validation in `llm_client.py`) | LLMs can return non-JSON text, empty choices, refusals, or invalid enum values; additionally, `AdvancedAIOutput.validate_non_blank` stripped trailing newlines from `improved_code`, breaking exact diff checks. | Mapped JSON/Pydantic validation errors and OpenAI SDK exceptions (`APITimeoutError`, `RateLimitError`, `AuthenticationError`, `APIConnectionError`) to explicit HTTP error codes (`502`/`504`/`429`), and updated `validate_non_blank` in `app/schemas/advanced_review.py` to check `value.strip()` while returning the unstripped string. |
| **Isolated Subprocess Static Analysis** (`sys.executable -m pylint` / `bandit` + `ast.parse` in `temp_file.py`) | User-installed `pylint.exe` and `bandit.exe` scripts were not on Windows `PATH`, and `NamedTemporaryFile` locks files on Windows while open; submitted code also must never be executed. | Invoked `sys.executable -m pylint` and `sys.executable -m bandit` with JSON output and 15s timeouts, writing untrusted snippets inside `tempfile.TemporaryDirectory` so files are unlocked and reliably cleaned up. |
| **Cross-Tool Deduplication & Provenance** (`finding_normalizer.py` & `hybrid_review_service.py`) | Multiple tools reported the same issue on the same line (e.g., Pylint `W0611` + AST `AST001`, Bandit `B307` + Pylint `W0123`, or AI repeating static findings), and AI could disagree with valid static warnings or fail mid-request. | Added canonical concept-key deduplication in `FindingNormalizer` and line/category overlap checks in `HybridReviewService._overlaps_static`, preserved disputed static findings with `disagreement_note`, and degraded gracefully (`ai_analysis_status="degraded"`) on AI failure. |
| **Deterministic Multi-Dimensional Scoring** (`scoring.py`) | LLM-assigned quality scores are non-deterministic and do not distinguish confirmed static issues from heuristic AI suggestions. | Implemented `compute_quality_score` and `compute_dimensional_scores` (`Correctness`, `Maintainability`, `Security`, `Performance`) using fixed weights (`Critical: 25`, `High: 15`, `Medium: 7`, `Low: 2`; `Static Analysis: 1.0`, `AI Analysis: 0.75`) with transparent `score_breakdown`. |
| **Selective GitHub Tree Fetching** (`github_client.py` & `github_review_service.py`) | Repositories include `.venv`, `node_modules`, `.git`, caches, `build` artifacts, binaries, and large generated files (`*_pb2.py`), alongside GitHub `404`/`403`/`429` rate-limit responses. | Fetched only repo metadata and recursive git tree first, filtered out ignored directories/binaries/oversized files, enforced `GITHUB_MAX_FILES` and `GITHUB_MAX_FILE_SIZE_BYTES`, and fetched only user-selected `.py` files. |
| **Async ASGI Test Harness** (`httpx.ASGITransport` + `MockTransport` in `tests/`) | `starlette 0.36.3`'s `TestClient(app)` failed with `TypeError` on `httpx 0.28.1` (`app` kwarg removed), and `asyncio` event loops hung inside the restricted Windows sandbox due to `socketpair` restrictions. | Switched API test fixtures to `httpx.AsyncClient(transport=httpx.ASGITransport(app=app))` with `pytest-asyncio`, mocked OpenAI and GitHub transports, and ran the suite outside the restricted sandbox (`50/50` passing). |
| **Environment Credential Hygiene** (`.env`, `.env.example`, `.gitignore`) | A real `OPENAI_API_KEY` was initially placed in tracked `.env.example` while `.env` did not exist, risking credential exposure in Git. | Moved the key to gitignored `.env`, restored `.env.example` to its placeholder value, and verified live OpenAI connectivity without logging or committing secrets. |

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

Benchmarked on `evaluation/dataset.json` (**12 curated Python samples**, **17 manually verified expected findings**, model: `gpt-4o-mini`) using `python -m evaluation.run_evaluation`. Full reproducible outputs are stored in [`evaluation/results/evaluation_results.json`](evaluation/results/evaluation_results.json) and [`evaluation/results/summary_metrics.csv`](evaluation/results/summary_metrics.csv).

### Overall Benchmark Comparison

| Approach | TP | FP | FN | Precision | Recall | F1 Score | Clean-Sample FPR | Avg Static (ms) | Avg AI (ms) | Avg Total (ms) | Avg Tokens | Est. Cost (USD) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **AI-only** | 12 | 2 | 5 | 0.8571 | 0.7059 | 0.7742 | 0.50 | 0.00 | 4721.71 | 4721.71 | 844.25 | \$0.002677 |
| **Static-only** | 9 | 1 | 8 | **0.9000** | 0.5294 | 0.6667 | **0.00** | 2555.50 | 0.00 | **2555.50** | 0 | \$0.000000 |
| **Combined Hybrid** | **15** | 2 | **2** | 0.8824 | **0.8824** | **0.8824** | 0.50 | 3600.60 | 4266.55 | 7867.15 | 855.75 | \$0.002915 |

### Category-Wise Detection Accuracy (Recall)

| Category | AI-only | Static-only | Combined Hybrid |
| :--- | :---: | :---: | :---: |
| **Code Quality** | 40.0% | **100.0%** | **100.0%** |
| **Logical Bug** | **100.0%** | 0.0% | **100.0%** |
| **Performance** | **100.0%** | 0.0% | **100.0%** |
| **Runtime Error** | **100.0%** | 0.0% | **100.0%** |
| **Security** | 80.0% | 80.0% | 80.0% |
| **Edge Case** | 66.7% | 0.0% | 66.7% |

### Key Takeaways

- **Highest Overall Accuracy**: **Combined Hybrid** achieved the best **F1 Score (`0.8824`)** and **Recall (`0.8824`)**, catching 15/17 expected issues (vs. 12/17 for AI-only and 9/17 for Static-only).
- **Complementary Strengths**: Static analysis achieved **100% recall on Code Quality** and **0% False Positive Rate on clean code** at zero token cost, while AI analysis captured semantic **Logical Bugs, Runtime Errors, and Performance issues** (`100%` recall).
- **Reproduce & Visualize**:
  ```bash
  python -m evaluation.run_evaluation
  python -m streamlit run evaluation/dashboard.py
  ```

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
