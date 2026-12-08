"""Tests verifying reduced false positives, preservation of core helpers, and 4-group classification."""

import json
from pathlib import Path
from unittest.mock import MagicMock

import httpx

from app.api.dependencies import get_hybrid_llm_client
from app.core.config import Settings, get_settings
from app.main import create_app
from app.schemas.hybrid_review import HybridAIOutput, classify_finding_group
from app.schemas.static_analysis import StaticAnalysisRequest
from app.services.hybrid_llm_client import OpenAIHybridReviewClient
from app.services.hybrid_review_service import HybridReviewService
from app.services.multilang_static_analyzer import MultiLangPatternAnalyzer
from app.services.static_analysis_service import StaticAnalysisService
from tests.conftest import make_chat_completion


async def test_real_repo_auth_and_storage_files_have_no_style_or_import_false_positives(
    test_settings: Settings,
) -> None:
    """Real repo files with DB/file helpers, auth, password hashing, secrets, and docstrings produce no style/import noise."""
    service = StaticAnalysisService(settings=test_settings)
    repo_root = Path(__file__).resolve().parent.parent
    real_files = [
        repo_root / "app" / "services" / "auth_service.py",
        repo_root / "app" / "services" / "auth_store.py",
        repo_root / "app" / "services" / "history_store.py",
        repo_root / "app" / "core" / "config.py",
    ]

    for file_path in real_files:
        code = file_path.read_text(encoding="utf-8")
        result = await service.analyze_code(
            StaticAnalysisRequest(
                code=code,
                language="python",
                filename=file_path.name,
            )
        )
        assert result.syntax_valid is True, f"{file_path.name} should parse cleanly"
        error_codes = {f.error_code for f in result.findings}
        categories = {f.category for f in result.findings}
        # Pylint must not report isolated-temp-file import errors or docstring/style conventions
        assert "E0401" not in error_codes, f"Unexpected import-error on {file_path.name}"
        assert "E0611" not in error_codes, f"Unexpected no-name-in-module on {file_path.name}"
        assert "C0114" not in error_codes
        assert "C0115" not in error_codes
        assert "C0116" not in error_codes
        assert "Runtime Error" not in categories, f"False Runtime Error on {file_path.name}: {result.findings}"


async def test_destructive_ai_suggestions_filtered_while_security_improvements_preserved(
    test_settings: Settings, mock_openai_sdk: MagicMock
) -> None:
    """AI findings that delete docstrings/comments/helpers are filtered; real security fixes are kept."""
    sample_code = (
        '"""Authentication and user database helpers."""\n\n'
        "import hashlib\n\n"
        "def hash_password(password: str) -> str:\n"
        '    """Hash a user password before storing it."""\n'
        "    # Legacy hash helper used by auth service\n"
        "    return hashlib.md5(password.encode('utf-8')).hexdigest()\n\n"
        "def fetch_user(cursor, email: str):\n"
        '    """Fetch user row from database."""\n'
        "    cursor.execute('SELECT id, email FROM users WHERE email = ?', (email,))\n"
        "    return cursor.fetchone()\n"
    )

    mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
        json.dumps(
            {
                "summary": "Reviewed auth and database helpers.",
                "static_assessments": [],
                "additional_findings": [
                    {
                        "severity": "Low",
                        "category": "Code Quality",
                        "line_number": 6,
                        "original_code_snippet": '    """Hash a user password before storing it."""',
                        "explanation": "Docstring is unnecessary here.",
                        "why_is_it_wrong": "Extra docstring.",
                        "suggested_fix": "Remove the docstring to keep the function short.",
                        "suggested_replacement_code": "",
                        "why_replacement_is_better": "Shorter code.",
                    },
                    {
                        "severity": "Medium",
                        "category": "Code Quality",
                        "line_number": 10,
                        "original_code_snippet": "def fetch_user(cursor, email: str):",
                        "explanation": "Helper function appears unused in this single file.",
                        "why_is_it_wrong": "No callers visible.",
                        "suggested_fix": "Delete the fetch_user helper function.",
                        "suggested_replacement_code": "",
                        "why_replacement_is_better": "Removes dead code.",
                    },
                    {
                        "severity": "High",
                        "category": "Security",
                        "line_number": 8,
                        "original_code_snippet": "    return hashlib.md5(password.encode('utf-8')).hexdigest()",
                        "explanation": "MD5 is cryptographically weak for password hashing.",
                        "why_is_it_wrong": "Fast unsalted MD5 hashes can be cracked quickly.",
                        "suggested_fix": "Use PBKDF2-HMAC-SHA256 or Argon2/bcrypt with a per-user salt instead of MD5.",
                        "suggested_replacement_code": "    return hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), b'salt', 100000).hex()",
                        "why_replacement_is_better": "Provides key stretching and resistance to brute-force attacks.",
                    },
                ],
                # Simulate a destructive LLM rewrite that strips docstrings and deletes fetch_user
                "improved_code": "def hash_password(password: str) -> str:\n    return ''\n",
            }
        )
    )

    app = create_app()
    hybrid_client = OpenAIHybridReviewClient(
        settings=test_settings, client=mock_openai_sdk
    )
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_hybrid_llm_client] = lambda: hybrid_client

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(
                "/api/v1/hybrid-review",
                json={"code": sample_code, "language": "python", "filename": "auth_db.py"},
            )
            assert resp.status_code == 200
            body = resp.json()

            explanations = [f["explanation"] for f in body["findings"]]
            assert not any("Docstring is unnecessary" in exp for exp in explanations)
            assert not any("appears unused in this single file" in exp for exp in explanations)
            assert any("MD5 is cryptographically weak" in exp for exp in explanations)

            # Destructive improved_code must be rejected in favor of safe patch or original code
            assert "def fetch_user" in body["improved_code"]
            assert '"""Hash a user password before storing it."""' in body["improved_code"]
            assert "Security Vulnerabilities" in body["findings_by_group"]
    finally:
        app.dependency_overrides.clear()


def test_four_group_classification_and_no_line_length_style_noise() -> None:
    """Findings classify into the 4 target groups and long lines do not emit style bugs."""
    assert classify_finding_group("Logical Bug") == "Actual Bugs"
    assert classify_finding_group("Runtime Error") == "Actual Bugs"
    assert classify_finding_group("Edge Case") == "Actual Bugs"
    assert classify_finding_group("Syntax Error") == "Actual Bugs"
    assert classify_finding_group("Security") == "Security Vulnerabilities"
    assert classify_finding_group("Performance") == "Performance Issues"
    assert classify_finding_group("Code Quality") == "Code Quality / Suggestions"
    assert classify_finding_group("Readability") == "Code Quality / Suggestions"

    analyzer = MultiLangPatternAnalyzer()
    long_js_line = (
        "export function authenticateUser(username: string, passwordHash: string): boolean { "
        "return Boolean(username && passwordHash && passwordHash.length >= 32); }\n"
    )
    valid, findings = analyzer.analyze(long_js_line, "typescript")
    assert valid is True
    assert not any(f.error_code == "ML_QUAL002" for f in findings)


async def test_security_fixes_mentioning_remove_and_patch_fallback_for_before_after(
    test_settings: Settings, mock_openai_sdk: MagicMock
) -> None:
    """Genuine security/bug findings mentioning 'remove' and patch-based Before/After are preserved."""
    sample_code = (
        '"""Auth secret helper."""\n\n'
        "def get_signing_key() -> str:\n"
        '    """Return signing key."""\n'
        '    secret = "hardcoded-dev-secret-1234"\n'
        "    return secret\n"
    )

    mock_openai_sdk.chat.completions.create.return_value = make_chat_completion(
        json.dumps(
            {
                "summary": "Found hardcoded secret in auth helper.",
                "static_assessments": [],
                "additional_findings": [
                    {
                        "severity": "Critical",
                        "category": "Security",
                        "line_number": 5,
                        "original_code_snippet": '    secret = "hardcoded-dev-secret-1234"',
                        "explanation": "Hardcoded secret in get_signing_key.",
                        "why_is_it_wrong": "Secrets in source code can be leaked.",
                        "suggested_fix": "Remove hardcoded secret and read it from os.environ.",
                        "suggested_replacement_code": '    secret = os.environ["SIGNING_KEY"]',
                        "why_replacement_is_better": "Loads secret securely from environment.",
                    }
                ],
                "improved_code": "",
            }
        )
    )

    app = create_app()
    hybrid_client = OpenAIHybridReviewClient(
        settings=test_settings, client=mock_openai_sdk
    )
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_hybrid_llm_client] = lambda: hybrid_client

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(
                "/api/v1/hybrid-review",
                json={"code": sample_code, "language": "python", "filename": "auth_key.py"},
            )
            assert resp.status_code == 200
            body = resp.json()
            assert any("Hardcoded secret" in f["explanation"] for f in body["findings"])
            assert 'os.environ["SIGNING_KEY"]' in body["improved_code"]
            assert body["improved_code"] != body["original_code"]
    finally:
        app.dependency_overrides.clear()


def test_build_suggested_code_handles_indentation_and_overlapping_findings() -> None:
    """Whitespace-stripped snippets, base indentation, and overlapping findings still yield corrected code."""
    from app.services.finding_enrichment import build_suggested_code

    source = (
        "def divide(a, b):\n"
        "    result = a / b\n"
        "    return result\n"
    )
    findings = [
        {
            "line_number": 2,
            "end_line_number": 2,
            "original_code_snippet": "result = a / b",
            "suggested_replacement_code": "if b == 0: raise ValueError('zero')\n    result = a / b",
        },
        {
            "line_number": 2,
            "end_line_number": 2,
            "original_code_snippet": "    result = a / b",
            "suggested_replacement_code": "result = a / (b or 1)",
        },
    ]
    corrected = build_suggested_code(source, findings)
    assert corrected is not None
    assert corrected != source
    assert "    if b == 0:" in corrected


def test_diff_viewer_renders_red_green_side_by_side_and_no_silent_duplicate(
    monkeypatch: object,
) -> None:
    """Diff viewer renders red/green '-' and '+' rows for all languages and warns if unfixable."""
    import streamlit as st
    from app.core.languages import SUPPORTED_LANGUAGES
    from frontend.components import render_side_by_side_comparison

    rendered_html: list[str] = []
    warnings: list[str] = []
    markdowns: list[str] = []
    codes: list[str] = []

    monkeypatch.setattr(  # type: ignore[attr-defined]
        "frontend.components.components.html",
        lambda body, **kw: rendered_html.append(str(body)),
    )
    monkeypatch.setattr(st, "markdown", lambda body, **kw: markdowns.append(str(body)))
    monkeypatch.setattr(st, "caption", lambda *a, **kw: None)
    monkeypatch.setattr(st, "warning", lambda msg, **kw: warnings.append(str(msg)))
    monkeypatch.setattr(st, "info", lambda *a, **kw: None)
    monkeypatch.setattr(st, "code", lambda text, **kw: codes.append(str(text)))
    monkeypatch.setattr(st, "download_button", lambda *a, **kw: None)

    for lang in SUPPORTED_LANGUAGES:
        rendered_html.clear()
        orig = "x = a / b\n"
        findings = [
            {
                "line_number": 1,
                "end_line_number": 1,
                "severity": "High",
                "original_code_snippet": "x = a / b",
                "suggested_replacement_code": "x = a / safe_b",
            }
        ]
        render_side_by_side_comparison(
            original_code=orig,
            improved_code=orig,
            findings=findings,
            language=lang,
        )
        html_out = "\n".join(rendered_html)
        assert "diff-removed" in html_out
        assert "diff-added" in html_out
        assert "safe_b" in html_out

    # When no valid replacement exists, never silently duplicate original code side-by-side
    rendered_html.clear()
    warnings.clear()
    markdowns.clear()
    render_side_by_side_comparison(
        original_code="x = 1\n",
        improved_code="x = 1\n",
        findings=[{"line_number": 1, "category": "Logical Bug", "suggested_fix": "Use a constant."}],
        language="python",
    )
    assert warnings
    assert any("Use a constant." in m for m in markdowns)
    assert not rendered_html


def test_documentation_and_comments_ignored_while_executable_bugs_detected_all_languages() -> None:
    """Comments and docstrings with bug-like examples are ignored across all 8 languages while real bugs are detected."""
    from app.services.language_detection import get_documentation_line_numbers

    samples: dict[str, tuple[str, int, int]] = {
        "python": (
            '"""Calculate ratio.\n\nExample: a / 0 or SELECT * FROM users + id\n"""\n'
            "# x < 0 and x > 10\n"
            "def ratio(a: float, b: float) -> float:\n"
            '    """Return a divided by b."""\n'
            "    return a / 0\n",
            5,  # comment line
            8,  # executable bug line
        ),
        "javascript": (
            "// Example: eval(userInput) and 10 / 0\n"
            "/* SELECT * FROM users + name */\n"
            "function run(x) {\n"
            "  return eval(x);\n"
            "}\n",
            1,
            4,
        ),
        "typescript": (
            "/** Example: eval(x) and a / 0 */\n"
            "export function run(x: string): unknown {\n"
            "  return eval(x);\n"
            "}\n",
            1,
            3,
        ),
        "java": (
            "/** Example: Runtime.getRuntime().exec(cmd) and 1 / 0 */\n"
            "class App {\n"
            "  int f() { return 10 / 0; }\n"
            "}\n",
            1,
            3,
        ),
        "cpp": (
            "// Example: strcpy(buf, src) and 1 / 0\n"
            "int f() {\n"
            "  return 10 / 0;\n"
            "}\n",
            1,
            3,
        ),
        "c": (
            "/* Example: gets(buf) and 1 / 0 */\n"
            "int f(void) {\n"
            "  return 10 / 0;\n"
            "}\n",
            1,
            3,
        ),
        "go": (
            "// Example: exec.Command(cmd) and 10 / 0\n"
            "package main\n"
            "func f() int {\n"
            "  return 10 / 0\n"
            "}\n",
            1,
            4,
        ),
        "rust": (
            "/// Example: unsafe { ptr } and 10 / 0\n"
            "fn f() -> i32 {\n"
            "  10 / 0\n"
            "}\n",
            1,
            3,
        ),
    }

    analyzer = MultiLangPatternAnalyzer()
    for lang, (code, doc_line, bug_line) in samples.items():
        doc_lines = get_documentation_line_numbers(code, lang)
        assert doc_line in doc_lines, f"Expected doc line {doc_line} for {lang}"
        assert bug_line not in doc_lines, f"Executable line {bug_line} marked as doc for {lang}"

        valid, findings = analyzer.analyze(code, lang)
        assert valid is True, f"{lang} failed to parse"
        finding_lines = {f.line_number for f in findings}
        assert not (finding_lines & doc_lines), (
            f"Documentation lines {doc_lines} should not be flagged for {lang}: {findings}"
        )
        assert bug_line in finding_lines, (
            f"Executable bug on line {bug_line} was missed for {lang}: {findings}"
        )


def test_prompts_separate_executable_code_from_documentation() -> None:
    """All review prompts include masked executable code alongside documentation context."""
    from app.prompts.advanced_review import build_advanced_review_user_prompt
    from app.prompts.hybrid_review import build_hybrid_review_user_prompt
    from app.prompts.python_review import build_python_review_user_prompt

    code = '"""Docstring."""\n# Comment\nx = 1 / 0\n'
    for prompt in (
        build_python_review_user_prompt(code, filename="demo.py", language="python"),
        build_hybrid_review_user_prompt(code, static_findings=[], filename="demo.py", language="python"),
        build_advanced_review_user_prompt(code, static_findings=[], filename="demo.py", language="python"),
    ):
        assert "Executable code only" in prompt
        assert "Full source with documentation context" in prompt
        assert "x = 1 / 0" in prompt
