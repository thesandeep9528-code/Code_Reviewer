<div align="center">

# CodeReviewer AI

**Hybrid AI + Deterministic Static Analysis Platform for Multi-Language Code & GitHub Repositories**

[![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)](#)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110%2B-009688?logo=fastapi&logoColor=white)](#)
[![OpenAI](https://img.shields.io/badge/OpenAI-SDK-412991?logo=openai&logoColor=white)](#)
[![Streamlit](https://img.shields.io/badge/Streamlit-UI-FF4B4B?logo=streamlit&logoColor=white)](#)
[![Tests](https://img.shields.io/badge/Pytest-56%20Passed-2EA44F)](#)

*Combines **Pylint**, **Bandit**, **Python AST**, and **Multi-Language Static Pattern Analysis** (`Python`, `JavaScript`, `TypeScript`, `Java`, `C++`, `C`, `Go`, `Rust`) with **OpenAI LLM** verification to deliver line-accurate, deterministically scored code reviews and side-by-side Before/After diffs — without ever executing submitted code.*

</div>

---

## Table of Contents

- [Key Features](#key-features)
- [Tech Stack](#tech-stack)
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
| **Multi-Language Static & AI Review** | Supports **Python, JavaScript, TypeScript, Java, C++, C, Go, and Rust** — using Python AST + Pylint + Bandit, Tree-sitter parsing and syntax checks for all supported languages, deterministic security/quality patterns, and AI deep review. |
| **Language & Filename Validation** | Detects language from file extensions and source content before review, blocks unresolved mismatches, and suggests an appropriate filename extension. GitHub filenames remain unchanged unless renamed. |
| **Finding Confidence & Limits** | Identifies parser/tool findings separately from heuristic pattern risks and AI suggestions. Each result includes validated line references where available; the analysis is not an exhaustive guarantee. |
| **Hybrid & Advanced Review** | Merges static findings with AI verification, preserves provenance (`Static Analysis` vs `AI Analysis`), validates line numbers & extracts exact snippets, generates side-by-side Before/After diffs, and computes deterministic 0–100 & 4D scores. |
| **GitHub Repo Review & Push** | Fetches public repository trees via GitHub REST API, filters out `.venv`, `node_modules`, `.git`, caches, binaries, and large generated files, reviews selected source files concurrently, and lets users explicitly commit & push suggested fixes back to GitHub. |
| **Review History** | Persists completed reviews to JSON and lets users reopen full historical reports from the UI or API. |
| **Evaluation & Dashboard** | Curated 12-sample benchmark dataset comparing AI-only, Static-only, and Combined Hybrid on Precision, Recall, F1, Clean-Sample FPR, Latency, and Token Cost. |

---

## Tech Stack

| Technology / Library | Category | Purpose in CodeReviewer AI |
| :--- | :--- | :--- |
| **Python 3.12+** | Core Language | Powers the backend services, AST/pattern analyzers, evaluation pipeline, and UI. |
| **FastAPI & Uvicorn** | Backend & ASGI | Exposes async REST endpoints (`/review`, `/static-review`, `/hybrid-review`, `/advanced-review`, `/github-review`, `/history`) with auto-generated Swagger docs (`/docs`). |
| **Pydantic v2 & `pydantic-settings`** | Validation & Config | Validates request payloads, enforces strict structured JSON schemas on AI outputs, and loads `.env` settings (`python-dotenv`). |
| **Official OpenAI SDK (`AsyncOpenAI`)** | AI Engine | Executes async LLM code reviews, static finding verification, and edge-case/logic analysis in `json_object` mode. |
| **Python `ast` & `difflib`** | Static & Diff Engine | Performs zero-execution Python AST checks (complexity, unused imports/vars, duplication, edge cases) and generates aligned Before/After diffs. |
| **Tree-sitter Language Pack** | Parsing & Validation | Parses all eight supported languages without executing submitted code; provides syntax diagnostics and source-language evidence. |
| **Pylint & Bandit** | Static & Security | Runs isolated subprocess checks for Python code quality/runtime issues (`Pylint`) and security vulnerabilities/hardcoded secrets (`Bandit`). |
| **HTTPX** | HTTP Client | Powers async GitHub REST API v3 calls (fetching trees/files and committing fixes with retries) and Streamlit-to-FastAPI communication. |
| **Streamlit** | Frontend & Dashboard | Renders the 4-section developer UI (`frontend/app.py`) and the interactive benchmark evaluation dashboard (`evaluation/dashboard.py`). |
| **Pygments** | Syntax Highlighting | Provides `github-dark` syntax highlighting across all 8 supported languages in the code viewer and Before/After diff. |
| **Pandas** | Data Processing | Formats benchmark comparison tables and category-wise metrics in the Streamlit evaluation dashboard. |
| **Pytest & `pytest-asyncio`** | Testing | Runs the 56-test unit and integration suite using mocked OpenAI and GitHub `MockTransport` responses. |
| **Docker** | Deployment | Packages the FastAPI backend and Streamlit frontend into a reproducible container (`Dockerfile`). |

---

## End-to-End Working Workflow

> *Interactive 2D diagrams below support zoom in/out and pan left/right directly on GitHub.*

### 1. Direct & Hybrid Code Review Workflow

```mermaid
%%{init: {'theme': 'base', 'themeVariables': { 'fontSize': '18px', 'fontFamily': 'Segoe UI, Inter, Arial, sans-serif', 'primaryTextColor': '#ffffff', 'lineColor': '#64748b' }}}%%
flowchart TD
    A["1. User / Streamlit UI<br/>Paste source code"]:::ui --> A1["Detect language & validate filename<br/>Resolve mismatch before review"]:::ui
    A1 --> B["2. FastAPI Validation<br/>Supported language & size check"]:::api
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
        API-->>UI: 4. Return Filtered Supported-Language Files
    end

    rect rgb(245, 243, 255)
        User->>UI: 5. Select Files & Inspect
        UI->>API: 6. POST /api/v1/github-review/inspect
        API->>GH: Fetch Selected UTF-8 File Content
        API->>API: Detect language, syntax & filename suggestion
        API-->>UI: Return inspection evidence
        User->>UI: Resolve language & optionally rename
        UI->>API: 7. POST /api/v1/github-review (validated selection)
        loop Each Selected Source File
            API->>GH: Fetch Original GitHub Path
            API->>Engine: Run Static + AI + Deterministic Score
        end
    end

    rect rgb(236, 253, 245)
        API-->>UI: 8. Repo Score, Severity Breakdown & File Reports
    end
```

### 3. Safety & Execution Guarantee
- **Zero Code Execution**: Submitted snippets and repository files are parsed strictly as text/AST or scanned in isolated temporary directories by Pylint/Bandit subprocesses. User code is **never** imported, `eval()`ed, or executed.
- **Credential Isolation**: `OPENAI_API_KEY` is read exclusively from environment variables (`.env`) and never logged or returned in API responses.

---

## Project Structure

```text
code Reviewer/
├── .streamlit/
│   └── config.toml                    # Native dark theme configuration
├── app/
│   ├── main.py                        # FastAPI app factory & domain exception handlers
│   ├── api/
│   │   ├── dependencies.py            # Dependency injection providers
│   │   └── routes/                    # health, review, static_review, hybrid_review, advanced_review, github_review, history
│   ├── core/                          # config.py, exceptions.py, languages.py, logging.py
│   ├── prompts/                       # python_review.py, hybrid_review.py, advanced_review.py
│   ├── schemas/                       # Pydantic v2 request/response schemas (review, static, hybrid, advanced, github)
│   └── services/
│       ├── ast_analyzer.py            # Python AST structural checks
│       ├── advanced_ast_analyzer.py   # Performance, duplication & edge-case AST checks
│       ├── multilang_static_analyzer.py # Deterministic pattern checks for JS/TS/Java/C++/C/Go/Rust
│       ├── pylint_analyzer.py         # Isolated Pylint JSON runner
│       ├── bandit_analyzer.py         # Isolated Bandit JSON security scanner
│       ├── finding_normalizer.py      # Cross-tool deduplication & sorting
│       ├── finding_enrichment.py      # Line-number validation & exact snippet extraction
│       ├── llm_client.py              # OpenAI AI-only client
│       ├── hybrid_llm_client.py       # OpenAI hybrid verification client
│       ├── advanced_llm_client.py     # OpenAI advanced review client
│       ├── review_service.py          # AI-only review orchestration
│       ├── static_analysis_service.py # Multi-language static analysis orchestration
│       ├── hybrid_review_service.py   # Consolidated static + AI merger
│       ├── advanced_review_service.py # Deep review + unified diff + 4D scoring
│       ├── github_client.py           # GitHub REST API client (fetch + commit/push)
│       ├── github_review_service.py   # Concurrent repo review & aggregation
│       ├── history_store.py           # JSON-backed review history persistence
│       ├── scoring.py                 # Deterministic 0-100 & 4D quality scoring
│       └── temp_file.py               # Safe isolated TemporaryDirectory helper
├── evaluation/
│   ├── dataset.json                   # 12 manually verified Python evaluation samples
│   ├── metrics.py                     # Precision, Recall, F1, FPR, latency, token/cost metrics
│   ├── run_evaluation.py              # Reproducible 3-way experiment runner
│   ├── dashboard.py                   # Streamlit evaluation dashboard
│   └── results/                       # evaluation_results.json & summary_metrics.csv
├── frontend/
│   ├── app.py                         # 4-section developer-tool Streamlit UI
│   └── components.py                  # Syntax-highlighted IDE viewer, issue cards & Before/After diff
├── tests/                             # 56 automated pytest tests across 8 test modules
├── .env.example                       # Environment variable template
├── Dockerfile                         # Containerized deployment setup
└── requirements.txt                   # Python dependencies
```

---

## Engineering Decisions & Problem Solving

| Decision | Issue / Challenge | Solution / Fix |
| :--- | :--- | :--- |
| **Isolated JSON Clipboard Payload in Diff UI** (`frontend/components.py`) | Embedding `improved_code` inside an inline `onclick='navigator.clipboard.writeText(...)'` HTML attribute broke whenever the suggested code contained single quotes (`'`), causing raw HTML, JS, CSS, and code to spill into the page as one paragraph. | Moved the serialized code into `<script type="application/json" id="cr-copy-payload">` with `addEventListener`, wrapped code cells in `overflow-x:auto` containers with `white-space:pre`, and added `_normalize_multiline_code` for escaped single-line strings. |
| **GitHub Retry & Bounded Concurrency** (`github_client.py`, `github_review_service.py`) | `api.github.com` intermittently closed connections mid-request (`RemoteProtocolError`), and sequential 10-file repo analysis exceeded the 120s frontend timeout. | Added 3-attempt `GET` retries with backoff in `GitHubClient._request_json`, parallelized per-file analysis with `asyncio.Semaphore(6)`, and raised frontend `REQUEST_TIMEOUT` to 300s. |
| **Scoped Widget Keys & Session Persistence** (`frontend/app.py`, `frontend/components.py`) | Opening multi-file GitHub reports in Review History raised `StreamlitDuplicateElementKey` on `sev_filter_global`, and widget interactions collapsed the opened report on rerun. | Scoped filter keys with per-file `key_prefix`, persisted `opened_history_entry` in `st.session_state`, and unified GitHub report rendering outside collapsed expanders. |
| **Cross-Tool Deduplication & Provenance** (`finding_normalizer.py`, `hybrid_review_service.py`) | AST, Pylint, Bandit, and OpenAI frequently flagged the same bug on the same line under different codes/categories (`W0611` vs `AST001`, `B307` vs `W0123`, or AI echoing static warnings), while the LLM could also dispute valid static findings or fail mid-request. | Implemented canonical concept-key deduplication in `FindingNormalizer` and line/category overlap matching in `HybridReviewService._overlaps_static`, preserved disputed static findings with `disagreement_note`, and degraded gracefully (`ai_analysis_status="degraded"`) on AI failure. |
| **Isolated Subprocess Static Analysis** (`pylint_analyzer.py`, `bandit_analyzer.py`, `temp_file.py`) | Direct `pylint`/`bandit` CLI calls failed because user-site `Scripts/` was missing from Windows `PATH`, and `NamedTemporaryFile` locks files on Windows while open—blocking subprocesses from reading snippets safely without executing them. | Executed `sys.executable -m pylint` and `sys.executable -m bandit` with JSON output and 15s timeouts inside `tempfile.TemporaryDirectory`, ensuring unlocked file reads, guaranteed cleanup, and zero code execution. |
| **Async ASGI Test Harness** (`tests/conftest.py`, `tests/test_review_api.py`) | `starlette 0.36.3`'s `TestClient(app)` crashed with `TypeError` (`app` kwarg removed in `httpx 0.28.1`), and `pytest-asyncio` `asyncio.run()` deadlocked on Windows `socketpair()` inside the restricted sandbox. | Migrated test fixtures to `httpx.AsyncClient(transport=httpx.ASGITransport(app=app))` with `pytest-asyncio` and `httpx.MockTransport`, and ran the async suite outside the restricted sandbox (`56/56` passing). |
| **Strict Schema Validation & Deterministic Scoring** (`llm_client.py`, `advanced_review.py`, `scoring.py`) | LLM outputs varied in score consistency and could return malformed JSON/refusals, while `AdvancedAIOutput.validate_non_blank` stripped trailing newlines from `improved_code`, breaking `difflib` diff alignment and test assertions. | Enforced Pydantic validation with mapped HTTP errors (`502`/`504`/`429`), updated `validate_non_blank` to validate `value.strip()` while returning the unstripped `value`, and replaced LLM-assigned scores with deterministic `severity_weight * source_weight` scoring. |
| **Line-Number Validation & Snippet Extraction** (`finding_enrichment.py`) | LLMs can hallucinate out-of-bounds line numbers beyond the submitted snippet length or misquote problematic lines. | Added `validate_and_extract_snippet` to verify every `line_number`/`end_line_number` against `code.splitlines()` (clearing invalid lines to `None`) and extract `original_code_snippet` directly from the source. |
| **Legacy History Compatibility** (`frontend/components.py`, `hybrid_review_service.py`) | Reports saved before `original_code` was added to `HybridReviewResponse` showed an empty diff notice instead of the saved `improved_code`. | Persisted `original_code` on all new review responses and updated `render_side_by_side_comparison` to display the saved `improved_code` with a clear caption when `original_code` is absent. |
| **GitHub 403 Rate-Limit vs Auth Disambiguation** (`github_client.py`) | GitHub REST API returns HTTP `403` for both permission errors and exhausted unauthenticated rate limits (`60 req/hr`). | Inspected `X-RateLimit-Remaining == "0"` and response body to map rate limits to `429`, missing/private repos to `404`/`502`, and attached `GITHUB_TOKEN` on `GET` requests when configured for `5,000 req/hr`. |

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
| `POST` | `/api/v1/github-review/files` | Discover supported source files in a public GitHub repo |
| `POST` | `/api/v1/github-review/inspect` | Inspect selected GitHub files for language and syntax before review |
| `POST` | `/api/v1/github-review` | Run hybrid review on selected GitHub repository files |
| `POST` | `/api/v1/github-review/commit` | Commit and push suggested code fixes to a GitHub repository |
| `GET` | `/api/v1/history` | List saved review summaries |
| `GET` | `/api/v1/history/{review_id}` | Retrieve a full saved review report |

---

## Deterministic Scoring Formula

The quality score is calculated by code, not selected by the AI. The implementation is in [`app/services/scoring.py`](app/services/scoring.py). Every finding contributes a deduction based on its severity and source:

```text
finding deduction = severity points × source multiplier
total deduction   = round(sum of all finding deductions, 2)
unclamped score   = round(100 - total deduction)
final score       = max(0, min(100, unclamped score))
```

The score starts at **100**. More or more-severe findings increase the deduction and lower the score. The final clamp keeps the result between **0 and 100**; no findings therefore produce 100.

### Severity points

These are points deducted for a finding, not probabilities or percentages.

| Severity | Points deducted | Meaning |
| :--- | :---: | :--- |
| **Critical** | 25 | Most serious impact; largest deduction |
| **High** | 15 | Serious issue with a substantial deduction |
| **Medium** | 7 | Moderate issue |
| **Low** | 2 | Lower-impact issue |

### Source multipliers

| Finding source | Multiplier | How it affects the deduction |
| :--- | :---: | :--- |
| **Static Analysis** | 1.00 | Applies the full severity deduction |
| **AI Analysis** | 0.75 | Applies 75% of the severity deduction |

For example, a **High** static finding deducts `15 × 1.00 = 15` points. A **Medium** AI finding deducts `7 × 0.75 = 5.25` points. Together they deduct `20.25`, so the score is `round(100 - 20.25) = 80`. If an unrecognized severity or source reaches the scorer, it uses the code's fallback values: 2 severity points or a 1.00 source multiplier.

### Advanced review: four dimension scores

Advanced review reports the same overall score plus a separate score for each dimension. Each dimension starts at 100 and applies the same severity and source formula, but only to findings assigned to that dimension. The dimension scores are **not averaged** to calculate the overall score.

| Dimension | Finding categories counted |
| :--- | :--- |
| **Correctness** | Logical bug, runtime error, edge case, syntax error |
| **Maintainability** | Code quality, readability, complexity, function structure, unused import, unused variable, code duplication |
| **Security** | Security |
| **Performance** | Performance |

A dimension with no mapped findings receives 100. The overall score still counts all findings, including any category not assigned to one of these four dimensions.

---

## Evaluation Results

The benchmark compares **AI-only**, **Static-only**, and **Combined Hybrid** review on the same 12 curated Python samples from [`evaluation/dataset.json`](evaluation/dataset.json). The dataset contains **17 manually verified expected findings** and **2 clean samples** (samples expected to have no findings). The recorded run used `gpt-4o-mini`. Run it with [`evaluation/run_evaluation.py`](evaluation/run_evaluation.py); metric calculations are in [`evaluation/metrics.py`](evaluation/metrics.py). Full outputs are stored in [`evaluation/results/evaluation_results.json`](evaluation/results/evaluation_results.json) and [`evaluation/results/summary_metrics.csv`](evaluation/results/summary_metrics.csv).

### How findings are matched

Before calculating the metrics, each predicted finding is matched **greedily and one-to-one** with an expected finding. Categories are normalized so equivalent labels line up; Logical Bug, Runtime Error, and Edge Case are also treated as compatible categories. When both findings have line numbers, they match only if the line numbers are within **one line** of each other. If either line number is missing, the line-number check is skipped. A prediction or expected finding can be matched only once.

- **True Positive (TP):** a predicted finding matched an expected finding.
- **False Positive (FP):** a predicted finding did not match any expected finding.
- **False Negative (FN):** an expected finding was not detected.

### Metric formulas

```text
Precision = TP / (TP + FP)
Recall    = TP / (TP + FN)
F1        = 2 × Precision × Recall / (Precision + Recall)
```

Precision answers: *Of the findings reported, what fraction matched the expected findings?* Recall answers: *Of the expected findings, what fraction were detected?* F1 balances precision and recall. If a formula's denominator is zero, the implementation reports 0.

For Combined Hybrid, `TP = 15`, `FP = 2`, and `FN = 2`: precision is `15 / (15 + 2) = 0.8824`, recall is `15 / (15 + 2) = 0.8824`, and F1 is `0.8824`. In plain terms, it matched 15 expected findings, missed 2, and produced 2 extra unmatched predictions.

**Clean-Sample FPR** is measured at the sample level, not per line or per finding:

```text
Clean-Sample FPR =
    clean samples with at least one false positive / all clean samples
```

There are only two clean samples in this benchmark, so this metric moves in increments of 0.50. For example, `0.50` means one of the two clean samples had at least one false positive.

**Category recall** is the matched expected findings in a category divided by all expected findings in that category. **Average latency** is the arithmetic mean of the recorded static-analysis, AI, or total time per sample. Total time is the measured static time plus AI time. **Average tokens** is the average recorded total-token usage for samples with token data; Static-only uses no AI tokens.

**Estimated total cost** uses the recorded prompt and completion tokens and these rates in the evaluator:

```text
estimated cost (USD) =
    (prompt tokens × $0.15 + completion tokens × $0.60) / 1,000,000
```

This is the estimated cost for the benchmark run, not the cost per sample. It uses the evaluator's configured `gpt-4o-mini` rates and can differ from actual billing.

### Overall Benchmark Comparison

| Approach | TP | FP | FN | Precision | Recall | F1 | Clean-Sample FPR | Avg Static (ms/sample) | Avg AI (ms/sample) | Avg Total (ms/sample) | Avg Tokens / Recorded Sample | Est. Total Cost (USD) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **AI-only** | 12 | 2 | 5 | 0.8571 | 0.7059 | 0.7742 | 0.50 | 0.00 | 4721.71 | 4721.71 | 844.25 | \$0.002677 |
| **Static-only** | 9 | 1 | 8 | **0.9000** | 0.5294 | 0.6667 | **0.00** | 2555.50 | 0.00 | **2555.50** | 0.00 | \$0.000000 |
| **Combined Hybrid** | **15** | 2 | **2** | 0.8824 | **0.8824** | **0.8824** | 0.50 | 3600.60 | 4266.55 | 7867.15 | 855.75 | \$0.002915 |

### Recall by Finding Category

| Expected-finding category | Expected findings | AI-only | Static-only | Combined Hybrid |
| :--- | :---: | :---: | :---: | :---: |
| **Code Quality** | 5 | 40.0% | **100.0%** | **100.0%** |
| **Edge Case** | 3 | 66.7% | 0.0% | 66.7% |
| **Logical Bug** | 2 | **100.0%** | 0.0% | **100.0%** |
| **Performance** | 1 | **100.0%** | 0.0% | **100.0%** |
| **Runtime Error** | 1 | **100.0%** | 0.0% | **100.0%** |
| **Security** | 5 | 80.0% | 80.0% | 80.0% |

### Key Takeaways

- **Best balance of precision and recall:** Combined Hybrid has the highest F1 (`0.8824`): it matched 15 expected findings, missed 2, and reported 2 unmatched findings.
- **Different strengths:** Static-only has the highest precision (`0.9000`), 100% Code Quality recall, and no false positives in the two clean samples. AI-only and Combined Hybrid detect more of the expected logical, runtime, and performance findings in this dataset.
- **Small-sample caution:** These are results for 12 curated samples, including only 2 clean samples—not a guarantee of performance on all code. In particular, one clean sample changes Clean-Sample FPR by 0.50.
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

### Streamlit Community Cloud
```bash
python -m streamlit run frontend/app.py
```

Set the Streamlit Cloud **Main file path** to `frontend/app.py`. The frontend
calls the FastAPI app in-process, so no separate API host or `BACKEND_API_URL`
is required. Add application settings under **App settings > Secrets**, for
example:

```toml
OPENAI_API_KEY = "your-openai-api-key"
AUTH_SECRET_KEY = "replace-with-a-long-random-secret"
```

The public demo credentials and click-to-fill button are enabled by default.
Set `DEMO_LOGIN_ENABLED = false` in Secrets if you want to disable demo access.
The app stores user accounts and review history in local JSON files; Streamlit
Cloud may discard those files when the app restarts.

---

## Testing

```bash
python -m pytest -v
```
- **83/83 tests passing** with mocked OpenAI and GitHub API responses, plus real Pylint, Bandit, Python AST, Tree-sitter parsing, language-validation flows, and Before/After rendering tests.

---

## Known Limitations

- Deep AST + Pylint + Bandit analysis targets **Python**; **JavaScript, TypeScript, Java, C++, C, Go, and Rust** use deterministic lexical/security pattern analysis plus AI review.
- Repository reading supports **public** GitHub repositories; committing fixes requires a `GITHUB_TOKEN` (PAT) with write access.
- Static analysis inspects single-file syntax and patterns without cross-file symbol resolution or runtime execution.
- AI review findings are heuristic suggestions and do not guarantee detection of every bug.
- Evaluation dataset contains 12 curated samples (including 2 clean samples), so single-sample variance affects Clean-Sample FPR.
