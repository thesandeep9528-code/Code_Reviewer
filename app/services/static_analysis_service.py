"""Orchestrator service for deterministic Python static code analysis."""

import asyncio
import logging

from app.core.config import Settings
from app.core.exceptions import PayloadTooLargeError
from app.schemas.static_analysis import (
    StaticAnalysisRequest,
    StaticAnalysisResponse,
)
from app.services.ast_analyzer import ASTAnalyzer
from app.services.bandit_analyzer import BanditAnalyzer
from app.services.finding_normalizer import FindingNormalizer
from app.services.multilang_static_analyzer import MultiLangPatternAnalyzer
from app.services.pylint_analyzer import PylintAnalyzer

logger = logging.getLogger(__name__)


class StaticAnalysisService:
    """Runs AST, Pylint, Bandit (Python) or pattern checks (other languages)."""

    def __init__(
        self,
        settings: Settings,
        ast_analyzer: ASTAnalyzer | None = None,
        pylint_analyzer: PylintAnalyzer | None = None,
        bandit_analyzer: BanditAnalyzer | None = None,
        normalizer: FindingNormalizer | None = None,
        multilang_analyzer: MultiLangPatternAnalyzer | None = None,
    ) -> None:
        self._settings = settings
        self._ast_analyzer = ast_analyzer or ASTAnalyzer()
        self._pylint_analyzer = pylint_analyzer or PylintAnalyzer()
        self._bandit_analyzer = bandit_analyzer or BanditAnalyzer()
        self._normalizer = normalizer or FindingNormalizer()
        self._multilang_analyzer = multilang_analyzer or MultiLangPatternAnalyzer()

    async def analyze_code(
        self, request: StaticAnalysisRequest
    ) -> StaticAnalysisResponse:
        """Run deterministic static analysis without executing submitted code."""
        if len(request.code) > self._settings.max_code_length:
            raise PayloadTooLargeError(
                f"Submitted code exceeds maximum allowed length of "
                f"{self._settings.max_code_length} characters."
            )

        if request.language != "python":
            syntax_valid, raw_findings = self._multilang_analyzer.analyze(
                request.code, request.language
            )
            normalized = self._normalizer.normalize(raw_findings)
            return StaticAnalysisResponse(
                syntax_valid=syntax_valid,
                tools_run=["parser", "pattern"],
                total_findings=len(normalized),
                findings=normalized,
            )

        syntax_valid, ast_findings = self._ast_analyzer.analyze(request.code)
        pylint_findings, bandit_findings = await asyncio.gather(
            asyncio.to_thread(
                self._pylint_analyzer.analyze, request.code, request.filename
            ),
            asyncio.to_thread(
                self._bandit_analyzer.analyze, request.code, request.filename
            ),
        )

        combined = [*ast_findings, *pylint_findings, *bandit_findings]
        normalized = self._normalizer.normalize(combined)

        logger.info(
            "Completed static analysis (syntax_valid=%s, raw=%d, normalized=%d)",
            syntax_valid,
            len(combined),
            len(normalized),
        )

        return StaticAnalysisResponse(
            syntax_valid=syntax_valid,
            tools_run=["ast", "pylint", "bandit"],
            total_findings=len(normalized),
            findings=normalized,
        )
