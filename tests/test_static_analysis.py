"""Automated tests for Phase 2 deterministic static code analysis."""

import httpx

from app.schemas.review import IssueSeverity
from app.schemas.static_analysis import StaticFinding
from app.services.ast_analyzer import ASTAnalyzer
from app.services.bandit_analyzer import BanditAnalyzer
from app.services.finding_normalizer import FindingNormalizer
from app.services.pylint_analyzer import PylintAnalyzer


def test_clean_python_code_ast_and_bandit() -> None:
    """Clean, documented Python code produces no AST or Bandit findings."""
    clean_code = (
        '"""Simple arithmetic helper."""\n\n\n'
        "def add(a: int, b: int) -> int:\n"
        '    """Return the sum of two integers."""\n'
        "    return a + b\n"
    )
    syntax_valid, ast_findings = ASTAnalyzer().analyze(clean_code)
    bandit_findings = BanditAnalyzer().analyze(clean_code)
    pylint_findings = PylintAnalyzer().analyze(clean_code)

    assert syntax_valid is True
    assert ast_findings == []
    assert bandit_findings == []
    assert pylint_findings == []


def test_unused_imports_and_variables_detected() -> None:
    """AST and Pylint detect unused imports and unused local variables."""
    code = (
        '"""Sample with unused import and variable."""\n\n'
        "import os\n\n\n"
        "def compute(x: int) -> int:\n"
        '    """Compute doubled value."""\n'
        "    unused_temp = 42\n"
        "    return x * 2\n"
    )
    syntax_valid, ast_findings = ASTAnalyzer().analyze(code)
    pylint_findings = PylintAnalyzer().analyze(code)
    normalized = FindingNormalizer().normalize([*ast_findings, *pylint_findings])

    assert syntax_valid is True
    categories = {f.category for f in normalized}
    assert "Unused Import" in categories
    assert "Unused Variable" in categories
    # Deduplication ensures unused import on line 3 is reported once, not twice.
    unused_import_findings = [f for f in normalized if f.category == "Unused Import"]
    assert len(unused_import_findings) == 1


def test_syntax_errors_handled_gracefully() -> None:
    """Syntax errors are reported as findings without raising exceptions."""
    broken_code = "def broken(:\n    return 1\n"
    syntax_valid, ast_findings = ASTAnalyzer().analyze(broken_code)
    pylint_findings = PylintAnalyzer().analyze(broken_code)
    bandit_findings = BanditAnalyzer().analyze(broken_code)
    normalized = FindingNormalizer().normalize(
        [*ast_findings, *pylint_findings, *bandit_findings]
    )

    assert syntax_valid is False
    assert any(f.category == "Syntax Error" for f in normalized)
    syntax_findings = [f for f in normalized if f.category == "Syntax Error"]
    assert len(syntax_findings) == 1


def test_hardcoded_credentials_detected_by_bandit() -> None:
    """Bandit detects hardcoded password strings."""
    code = 'DB_PASSWORD = "super_secret_password_123"\n'
    bandit_findings = BanditAnalyzer().analyze(code)

    assert len(bandit_findings) >= 1
    assert any(f.tool == "bandit" and f.error_code == "B105" for f in bandit_findings)
    assert all(f.source == "static" for f in bandit_findings)


def test_dangerous_function_usage_detected() -> None:
    """Bandit and Pylint detect dangerous eval() usage without executing code."""
    code = (
        '"""Dangerous eval example."""\n\n\n'
        "def run_expr(expr: str) -> object:\n"
        '    """Evaluate expression."""\n'
        "    return eval(expr)\n"
    )
    bandit_findings = BanditAnalyzer().analyze(code)
    pylint_findings = PylintAnalyzer().analyze(code)
    normalized = FindingNormalizer().normalize([*bandit_findings, *pylint_findings])

    assert any(f.category == "Security" for f in normalized)
    eval_line_findings = [f for f in normalized if f.line_number == 6 and f.category == "Security"]
    assert len(eval_line_findings) == 1
    assert eval_line_findings[0].tool == "bandit"


def test_ast_complexity_and_problematic_structures() -> None:
    """AST detects mutable defaults, bare except, and unreachable code."""
    code = (
        "def risky(items=[]):\n"
        "    try:\n"
        "        return items[0]\n"
        "        unreachable = 1\n"
        "    except:\n"
        "        return None\n"
    )
    syntax_valid, findings = ASTAnalyzer().analyze(code)
    assert syntax_valid is True
    codes = {f.error_code for f in findings}
    assert "AST005" in codes  # mutable default
    assert "AST006" in codes  # bare except
    assert "AST008" in codes  # unreachable statement


def test_duplicate_findings_deduplicated_by_normalizer() -> None:
    """Normalizer collapses equivalent findings from multiple tools on the same line."""
    raw = [
        StaticFinding(
            tool="pylint",
            category="Unused Import",
            severity=IssueSeverity.MEDIUM,
            line_number=1,
            error_code="W0611",
            description="Unused import os",
        ),
        StaticFinding(
            tool="ast",
            category="Unused Import",
            severity=IssueSeverity.MEDIUM,
            line_number=1,
            error_code="AST001",
            description="Unused import 'os'.",
        ),
    ]
    normalized = FindingNormalizer().normalize(raw)
    assert len(normalized) == 1
    assert normalized[0].tool == "ast"


async def test_static_review_endpoint_empty_code_rejected(
    api_client: httpx.AsyncClient,
) -> None:
    """Empty code returns HTTP 422 on /api/v1/static-review."""
    response = await api_client.post("/api/v1/static-review", json={"code": "   "})
    assert response.status_code == 422


async def test_static_review_endpoint_returns_static_findings(
    api_client: httpx.AsyncClient,
) -> None:
    """POST /api/v1/static-review returns normalized static findings distinct from AI."""
    code = (
        "import json\n"
        'API_TOKEN = "hardcoded_secret_token"\n'
        "def f(x=[]):\n"
        "    return eval('1+1')\n"
    )
    response = await api_client.post("/api/v1/static-review", json={"code": code})

    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "static"
    assert body["syntax_valid"] is True
    assert body["tools_run"] == [
        "tree-sitter",
        "pattern",
        "ast",
        "advanced_ast",
        "pylint",
        "bandit",
    ]
    assert body["total_findings"] == len(body["findings"])
    assert body["total_findings"] >= 3
    assert all(item["source"] == "static" for item in body["findings"])
    checks = {item["name"]: item for item in body["analysis_checks"]}
    assert {
        "syntax_parse",
        "language_static",
        "logical_bug_checks",
        "edge_runtime_checks",
        "security_checks",
        "performance_memory_checks",
        "pylint",
        "bandit",
    }.issubset(checks)
    assert checks["syntax_parse"]["status"] == "completed"
    assert checks["pylint"]["status"] == "completed"


async def test_static_review_reports_unavailable_python_tools(
    api_client: httpx.AsyncClient, monkeypatch
) -> None:
    def unavailable(_self, _code: str, _filename: str | None = None):
        del _self, _code, _filename
        return [], "test executable is unavailable"

    monkeypatch.setattr(PylintAnalyzer, "analyze_with_status", unavailable)
    monkeypatch.setattr(BanditAnalyzer, "analyze_with_status", unavailable)

    response = await api_client.post(
        "/api/v1/static-review", json={"code": "value = 1\n"}
    )

    assert response.status_code == 200
    checks = {item["name"]: item for item in response.json()["analysis_checks"]}
    assert checks["pylint"]["status"] == "unavailable"
    assert checks["bandit"]["status"] == "unavailable"
    assert checks["syntax_parse"]["status"] == "completed"
