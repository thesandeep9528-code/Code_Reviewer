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
| **Multi-Language Static & AI Review** | Supports **Python, JavaScript, TypeScript, Java, C++, C, Go, and Rust** — running AST + Pylint + Bandit for Python and deterministic security/quality pattern checks for other languages, paired with OpenAI SDK (`json_object` + Pydantic validation). |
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
| `POST` | `/api/v1/github-review` | Run hybrid review on selected GitHub repository files |
| `POST` | `/api/v1/github-review/commit` | Commit and push suggested code fixes to a GitHub repository |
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
- **56/56 tests passing** with mocked OpenAI and GitHub API responses, plus real Pylint, Bandit, Python AST, multi-language pattern checks, and Before/After rendering tests.

---

## Known Limitations

- Deep AST + Pylint + Bandit analysis targets **Python**; **JavaScript, TypeScript, Java, C++, C, Go, and Rust** use deterministic lexical/security pattern analysis plus AI review.
- Repository reading supports **public** GitHub repositories; committing fixes requires a `GITHUB_TOKEN` (PAT) with write access.
- Static analysis inspects single-file syntax and patterns without cross-file symbol resolution or runtime execution.
- AI review findings are heuristic suggestions and do not guarantee detection of every bug.
- Evaluation dataset contains 12 curated samples (including 2 clean samples), so single-sample variance affects Clean-Sample FPR.
