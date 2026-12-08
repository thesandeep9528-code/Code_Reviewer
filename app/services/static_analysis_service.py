"""Orchestrator for deterministic, multi-pass static analysis."""

import asyncio
import logging
import shutil

from app.core.config import Settings
from app.core.exceptions import PayloadTooLargeError
from app.schemas.static_analysis import (
    AnalysisCheckStatus,
    StaticAnalysisRequest,
    StaticAnalysisResponse,
    StaticFinding,
)
from app.services.ast_analyzer import ASTAnalyzer
from app.services.advanced_ast_analyzer import AdvancedASTAnalyzer
from app.services.bandit_analyzer import BanditAnalyzer
from app.services.finding_normalizer import FindingNormalizer
from app.services.multilang_static_analyzer import MultiLangPatternAnalyzer
from app.services.pylint_analyzer import PylintAnalyzer

logger = logging.getLogger(__name__)

_LANGUAGE_TOOLING: dict[str, tuple[str, ...]] = {
    "javascript": ("eslint",),
    "typescript": ("eslint", "tsc"),
    "java": ("spotbugs", "checkstyle"),
    "cpp": ("clang-tidy",),
    "c": ("clang-tidy",),
    "go": ("go vet",),
    "rust": ("cargo clippy",),
}


class StaticAnalysisService:
    """Orchestrates parsing and deterministic, language-aware static passes."""

    def __init__(
        self,
        settings: Settings,
        ast_analyzer: ASTAnalyzer | None = None,
        pylint_analyzer: PylintAnalyzer | None = None,
        bandit_analyzer: BanditAnalyzer | None = None,
        normalizer: FindingNormalizer | None = None,
        multilang_analyzer: MultiLangPatternAnalyzer | None = None,
        advanced_ast_analyzer: AdvancedASTAnalyzer | None = None,
    ) -> None:
        self._settings = settings
        self._ast_analyzer = ast_analyzer or ASTAnalyzer()
        self._pylint_analyzer = pylint_analyzer or PylintAnalyzer()
        self._bandit_analyzer = bandit_analyzer or BanditAnalyzer()
        self._normalizer = normalizer or FindingNormalizer()
        self._multilang_analyzer = multilang_analyzer or MultiLangPatternAnalyzer()
        self._advanced_ast_analyzer = advanced_ast_analyzer or AdvancedASTAnalyzer()

    async def analyze_code(
        self, request: StaticAnalysisRequest
    ) -> StaticAnalysisResponse:
        """Run deterministic static analysis without executing submitted code."""
        if len(request.code) > self._settings.max_code_length:
            raise PayloadTooLargeError(
                f"Submitted code exceeds maximum allowed length of "
                f"{self._settings.max_code_length} characters."
            )

        parser_valid, language_findings = self._multilang_analyzer.analyze(
            request.code, request.language
        )
        tools_run = ["tree-sitter", "pattern"]
        raw_findings = list(language_findings)
        tool_checks: list[AnalysisCheckStatus] = []
        if request.language == "python":
            ast_valid, ast_findings = self._ast_analyzer.analyze(request.code)
            (pylint_findings, pylint_error), (bandit_findings, bandit_error) = (
                await asyncio.gather(
                    asyncio.to_thread(
                    self._pylint_analyzer.analyze_with_status,
                    request.code,
                    request.filename,
                    ),
                    asyncio.to_thread(
                    self._bandit_analyzer.analyze_with_status,
                    request.code,
                    request.filename,
                    ),
                )
            )
            raw_findings.extend([*ast_findings, *pylint_findings, *bandit_findings])
            raw_findings.extend(self._advanced_ast_analyzer.analyze(request.code))
            tools_run.extend(["ast", "advanced_ast", "pylint", "bandit"])
            syntax_valid = parser_valid and ast_valid
            tool_checks.extend(
                [
                    self._tool_status("pylint", pylint_error, len(pylint_findings)),
                    self._tool_status("bandit", bandit_error, len(bandit_findings)),
                ]
            )
        else:
            syntax_valid = parser_valid

        normalized = self._normalizer.normalize(raw_findings)
        checks = [
            AnalysisCheckStatus(
                name="syntax_parse",
                status="completed",
                tools=["tree-sitter"] + (["python ast"] if request.language == "python" else []),
                detail=(
                    "Parsing completed successfully."
                    if syntax_valid
                    else "Syntax errors were reported; semantic checks may be incomplete."
                ),
                findings_count=sum(item.category == "Syntax Error" for item in normalized),
            ),
            AnalysisCheckStatus(
                name="language_static",
                status="completed",
                tools=(
                    [
                        "Python AST",
                        "Advanced Python AST",
                        "Pylint",
                        "Bandit",
                        "Tree-sitter rules",
                    ]
                    if request.language == "python"
                    else ["Tree-sitter rules"]
                ),
                detail="Deterministic language-specific checks completed.",
                findings_count=len(normalized),
            ),
            self._category_status("logical_bug_checks", normalized, {"Logical Bug"}),
            self._category_status(
                "edge_runtime_checks", normalized, {"Edge Case", "Runtime Error"}
            ),
            self._category_status("security_checks", normalized, {"Security"}),
            self._category_status(
                "performance_memory_checks", normalized, {"Performance"}
            ),
            *tool_checks,
            *self._external_tool_status(request.language),
        ]

        logger.info(
            "Completed static analysis (syntax_valid=%s, raw=%d, normalized=%d)",
            syntax_valid,
            len(raw_findings),
            len(normalized),
        )

        return StaticAnalysisResponse(
            syntax_valid=syntax_valid,
            tools_run=tools_run,
            analysis_checks=checks,
            total_findings=len(normalized),
            findings=normalized,
        )

    @staticmethod
    def _tool_status(
        tool: str, error: str | None, findings_count: int
    ) -> AnalysisCheckStatus:
        """Report tool execution state without implying that an empty result is a pass."""
        return AnalysisCheckStatus(
            name=tool,
            status="completed" if error is None else "unavailable",
            tools=[tool],
            findings_count=findings_count,
            detail=error or f"{tool} completed and returned {findings_count} finding(s).",
        )

    @staticmethod
    def _category_status(
        name: str,
        findings: list[StaticFinding],
        categories: set[str],
    ) -> AnalysisCheckStatus:
        """Describe a deterministic check group and count its findings."""
        count = sum(item.category in categories for item in findings)
        return AnalysisCheckStatus(
            name=name,
            status="completed",
            tools=["Tree-sitter rule checks", "Python AST"]
            if name in {"edge_runtime_checks", "performance_memory_checks"}
            else ["Tree-sitter rule checks"],
            findings_count=count,
            detail=(
                f"Checks completed; {count} finding(s) matched."
                if count
                else "Checks completed; no matching patterns were found."
            )
            + (
                " Memory ownership and runtime behavior still require language-specific tooling or execution."
                if name == "performance_memory_checks"
                else ""
            ),
        )

    @staticmethod
    def _external_tool_status(language: str) -> list[AnalysisCheckStatus]:
        """Report external analyzers available for a language but not run on submitted code."""
        tools = _LANGUAGE_TOOLING.get(language, ())
        if not tools:
            return []
        unavailable = [tool for tool in tools if shutil.which(tool.split()[0]) is None]
        available = [tool for tool in tools if tool not in unavailable]
        statuses: list[AnalysisCheckStatus] = []
        if unavailable:
            statuses.append(
                AnalysisCheckStatus(
                    name="optional_language_tooling",
                    status="unavailable",
                    tools=unavailable,
                    detail=(
                        "Optional external tools are not installed in this runtime; "
                        "Tree-sitter checks still ran."
                    ),
                )
            )
        if available:
            statuses.append(
                AnalysisCheckStatus(
                    name="optional_language_tooling",
                    status="skipped",
                    tools=available,
                    detail=(
                        "These tools are installed but are not invoked by this service; "
                        "Tree-sitter checks were used instead."
                    ),
                )
            )
        return statuses
