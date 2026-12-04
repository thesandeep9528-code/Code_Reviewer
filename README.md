# CodeReviewer AI

An AI-powered and deterministic static Python code review platform built with **FastAPI**, **OpenAI SDK**, **Pylint**, **Bandit**, **Python AST**, and **Streamlit**.

## Architecture

```text
Streamlit Frontend (frontend/app.py)
   │  HTTP (BACKEND_API_URL)
   ▼
FastAPI Backend (app/main.py)
   ├── /api/v1/review           ──► AI-Only Review (OpenAI SDK)
   ├── /api/v1/static-review    ──► Pylint + Bandit + AST + Normalizer
   ├── /api/v1/hybrid-review    ──► Static Analysis + AI Verification + Deterministic Score
   ├── /api/v1/advanced-review  ──► Deep AST (Perf/Dup/Edge) + Before/After Diff + 4D Scoring
   ├── /api/v1/github-review    ──► Public GitHub REST API + Per-File Hybrid Review
   └── /api/v1/history          ──► Persisted Review History (JSON Store)
```

## Features

- **Direct Code Review**:
  - AI-only analysis for logical bugs, runtime errors, edge cases, code quality, readability, performance, and security.
  - Deterministic static analysis using Pylint, Bandit, and Python AST with cross-tool deduplication.
  - Hybrid review engine combining static findings and AI verification, preserving provenance (`Static Analysis` vs `AI Analysis`) and never discarding disputed static findings.
  - Advanced review with performance/duplication/edge-case AST checks, `difflib` before/after comparison, and 4-dimensional deterministic scoring (`Correctness`, `Maintainability`, `Security`, `Performance`).
- **Public GitHub Repository Review**:
  - Validates `https://github.com/<owner>/<repo>` URLs, fetches repository metadata and recursive file tree via GitHub REST API, ignores `.venv`, `node_modules`, `.git`, caches, build folders, binaries, and large generated files, and lets users select Python files to review.
- **Review History**:
  - Automatically saves completed direct and repository reviews and allows reopening past reports.
- **Evaluation Framework & Dashboard**:
  - Curated 12-sample dataset (`evaluation/dataset.json`) with Precision, Recall, F1, Clean-Sample FPR, Latency, and Token/Cost metrics (`evaluation/run_evaluation.py`, `evaluation/dashboard.py`).
- **Safety Guarantees**:
  - Submitted code and repository files are **never executed**.
  - API credentials are loaded exclusively from environment variables.

## Setup

1. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```
2. **Configure environment variables**:
   ```bash
   cp .env.example .env
   # Edit .env and set OPENAI_API_KEY
   ```
3. **Run the FastAPI backend**:
   ```bash
   python -m uvicorn app.main:app --reload
   ```
4. **Run the Streamlit frontend** (in a separate terminal):
   ```bash
   python -m streamlit run frontend/app.py
   ```
5. **(Optional) Run the Evaluation Dashboard**:
   ```bash
   python -m streamlit run evaluation/dashboard.py
   ```

## API Documentation

Interactive OpenAPI docs are available at `http://127.0.0.1:8000/docs` when the backend is running.

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/health` | Service health check |
| `POST` | `/api/v1/review` | AI-only Python code review |
| `POST` | `/api/v1/static-review` | Deterministic Pylint + Bandit + AST review |
| `POST` | `/api/v1/hybrid-review` | Consolidated static + AI review with deterministic score |
| `POST` | `/api/v1/advanced-review` | Deep analysis, before/after diff, and 4D scoring |
| `POST` | `/api/v1/github-review/files` | List supported `.py` files in a public GitHub repo |
| `POST` | `/api/v1/github-review` | Run hybrid review on selected GitHub repo files |
| `GET` | `/api/v1/history` | List saved review summaries |
| `GET` | `/api/v1/history/{review_id}` | Open a full saved review report |

## Evaluation Results (`gpt-4o-mini`, 12 Curated Samples)

Results reproduced from `python -m evaluation.run_evaluation` and saved in `evaluation/results/summary_metrics.csv`:

| Approach | TP | FP | FN | Precision | Recall | F1 Score | Clean-Sample FPR | Avg Latency (ms) | Est. Cost (USD) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **AI-only** | 12 | 2 | 5 | 0.8571 | 0.7059 | 0.7742 | 0.50 | 4721.71 | \$0.002677 |
| **Static-only** | 9 | 1 | 8 | 0.9000 | 0.5294 | 0.6667 | 0.00 | 2555.50 | \$0.000000 |
| **Combined Hybrid** | 15 | 2 | 2 | 0.8824 | 0.8824 | **0.8824** | 0.50 | 7867.15 | \$0.002915 |

## Deployment

### Docker
```bash
docker build -t codereviewer-ai .
docker run --env-file .env -p 8000:8000 codereviewer-ai
```
To run the Streamlit frontend against a deployed backend, set `BACKEND_API_URL=https://your-backend-url` and run:
```bash
python -m streamlit run frontend/app.py --server.port 8501 --server.address 0.0.0.0
```

## Testing

```bash
python -m pytest -v
```

## Known Limitations

- Supports **Python** source code and **public** GitHub repositories only.
- Static analysis inspects single-file AST/patterns without cross-file symbol resolution or runtime execution.
- AI review findings are heuristic suggestions and do not guarantee detection of every bug.
- Curated evaluation dataset has 12 samples (including 2 clean samples), so per-sample variance affects Clean-Sample FPR.

## UI Preview

- **Streamlit Frontend (`frontend/app.py`)**: Sidebar navigation with **Direct Code Review**, **GitHub Repository Review**, and **Review History**.
- **Evaluation Dashboard (`evaluation/dashboard.py`)**: Bar charts and tables comparing AI-only, Static-only, and Combined Hybrid metrics.
