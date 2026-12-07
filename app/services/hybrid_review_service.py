"""Hybrid Review Engine combining deterministic static analysis and AI review."""

from collections import defaultdict
import logging

from app.core.config import Settings
from app.core.exceptions import CodeReviewerError, PayloadTooLargeError
from app.prompts.hybrid_review import (
    HYBRID_REVIEW_SYSTEM_PROMPT,
    build_hybrid_review_user_prompt,
)
from app.schemas.hybrid_review import (
    AIAdditionalFinding,
    AIStaticAssessment,
    HybridAIOutput,
    HybridFinding,
    HybridReviewRequest,
    HybridReviewResponse,
)
from app.schemas.review import IssueSeverity
from app.schemas.static_analysis import StaticAnalysisRequest, StaticFinding
from app.services.advanced_ast_analyzer import AdvancedASTAnalyzer
from app.services.finding_enrichment import (
    build_suggested_code,
    validate_and_extract_snippet,
)
from app.services.finding_normalizer import FindingNormalizer
from app.services.hybrid_llm_client import HybridLLMProtocol
from app.services.scoring import compute_quality_score
from app.services.static_analysis_service import StaticAnalysisService

logger = logging.getLogger(__name__)

_SEVERITY_RANK: dict[IssueSeverity, int] = {
    IssueSeverity.CRITICAL: 0,
    IssueSeverity.HIGH: 1,
    IssueSeverity.MEDIUM: 2,
    IssueSeverity.LOW: 3,
}

_CATEGORY_ALIASES: dict[str, str] = {
    "unused import": "unused_import",
    "unused variable": "unused_variable",
    "syntax error": "syntax_error",
    "security": "security",
    "complexity": "complexity",
    "function structure": "function_structure",
    "code quality": "code_quality",
    "readability": "readability",
    "runtime error": "runtime_error",
    "logical bug": "logical_bug",
    "edge case": "edge_case",
    "performance": "performance",
}


class HybridReviewService:
    """Coordinates static analysis, LLM verification, deduplication, and scoring."""

    def __init__(
        self,
        settings: Settings,
        static_service: StaticAnalysisService,
        hybrid_llm_client: HybridLLMProtocol,
        advanced_ast_analyzer: AdvancedASTAnalyzer | None = None,
        normalizer: FindingNormalizer | None = None,
    ) -> None:
        self._settings = settings
        self._static_service = static_service
        self._hybrid_llm_client = hybrid_llm_client
        self._advanced_ast_analyzer = advanced_ast_analyzer or AdvancedASTAnalyzer()
        self._normalizer = normalizer or FindingNormalizer()

    async def review_code(
        self, request: HybridReviewRequest
    ) -> HybridReviewResponse:
        """Execute the full Phase 3 hybrid review workflow."""
        if len(request.code) > self._settings.max_code_length:
            raise PayloadTooLargeError(
                f"Submitted code exceeds maximum allowed length of "
                f"{self._settings.max_code_length} characters."
            )

        static_result = await self._static_service.analyze_code(
            StaticAnalysisRequest(
                code=request.code,
                language=request.language,
                filename=request.filename,
            )
        )
        static_findings = static_result.findings
        if request.language == "python":
            adv_findings = self._advanced_ast_analyzer.analyze(request.code)
            if adv_findings:
                static_findings = self._normalizer.normalize(
                    [*static_findings, *adv_findings]
                )

        limitations: list[str] = [
            "Static analysis inspects single-file syntax and patterns without cross-file or runtime context.",
            "Submitted code is never executed; runtime behavior and external dependencies are not tested.",
        ]
        if not static_result.syntax_valid:
            limitations.append(
                "Source code contains syntax errors; some static and semantic checks may be incomplete."
            )

        ai_output: HybridAIOutput | None = None
        ai_status = "completed"

        user_prompt = build_hybrid_review_user_prompt(
            code=request.code,
            static_findings=static_findings,
            filename=request.filename,
            language=request.language,
        )
        try:
            ai_output = await self._hybrid_llm_client.review_with_context(
                system_prompt=HYBRID_REVIEW_SYSTEM_PROMPT,
                user_prompt=user_prompt,
            )
            limitations.append(
                "AI Analysis findings are heuristic suggestions and are not deterministically verified."
            )
        except CodeReviewerError as exc:
            ai_status = "degraded"
            logger.warning(
                "Hybrid AI enrichment degraded (%s): %s", exc.error_code, exc.message
            )
            limitations.append(
                f"AI analysis unavailable or malformed ({exc.error_code}); report contains deterministic static findings only."
            )

        merged_findings = self._merge_findings(
            static_findings=static_findings,
            ai_output=ai_output,
            code=request.code,
            filename=request.filename,
        )

        quality_score, score_breakdown = compute_quality_score(merged_findings)
        by_severity = self._group_by_severity(merged_findings)
        by_category = self._group_by_category(merged_findings)

        summary = (
            ai_output.summary
            if ai_output is not None
            else self._build_fallback_summary(merged_findings, static_result.syntax_valid)
        )
        improved_code = (
            ai_output.improved_code if ai_output is not None else request.code
        ) or request.code
        if ai_output is not None and improved_code.strip() == request.code.strip():
            suggested_code = build_suggested_code(
                request.code,
                [finding.model_dump() for finding in merged_findings],
            )
            if suggested_code is not None:
                improved_code = suggested_code

        return HybridReviewResponse(
            summary=summary,
            quality_score=quality_score,
            score_breakdown=score_breakdown,
            syntax_valid=static_result.syntax_valid,
            ai_analysis_status=ai_status,
            total_findings=len(merged_findings),
            findings=merged_findings,
            findings_by_severity=by_severity,
            findings_by_category=by_category,
            improved_code=improved_code,
            original_code=request.code,
            analysis_limitations=limitations,
        )

    def _merge_findings(
        self,
        static_findings: list[StaticFinding],
        ai_output: HybridAIOutput | None,
        code: str | None = None,
        filename: str | None = None,
    ) -> list[HybridFinding]:
        """Combine static findings (never discarded) with deduplicated AI findings."""
        assessments = (
            ai_output.static_assessments if ai_output is not None else []
        )
        assessment_by_key: dict[tuple[str, int | None], AIStaticAssessment] = {}
        assessment_by_code: dict[str, AIStaticAssessment] = {}
        for item in assessments:
            assessment_by_key[(item.error_code, item.line_number)] = item
            assessment_by_code.setdefault(item.error_code, item)

        consolidated: list[HybridFinding] = []
        for sf in static_findings:
            matched = assessment_by_key.get(
                (sf.error_code, sf.line_number)
            ) or assessment_by_code.get(sf.error_code)

            if matched is None:
                consolidated.append(
                    HybridFinding(
                        source="Static Analysis",
                        tool=sf.tool,
                        category=sf.category,
                        severity=sf.severity,
                        line_number=sf.line_number,
                        error_code=sf.error_code,
                        explanation=sf.description,
                        suggested_fix=f"Address {sf.tool} {sf.error_code} on the referenced line.",
                        confirmed=sf.tool != "pattern",
                        ai_verification=(
                            "Potential Risk"
                            if sf.tool == "pattern"
                            else "Not Assessed"
                        ),
                        disagreement_note=None,
                    )
                )
            elif matched.is_relevant:
                consolidated.append(
                    HybridFinding(
                        source="Static Analysis",
                        tool=sf.tool,
                        category=sf.category,
                        severity=sf.severity,
                        file_name=filename,
                        line_number=sf.line_number,
                        end_line_number=matched.end_line_number,
                        original_code_snippet=matched.original_code_snippet,
                        error_code=sf.error_code,
                        explanation=f"{sf.description} {matched.explanation}".strip(),
                        why_is_it_wrong=matched.why_is_it_wrong,
                        suggested_fix=matched.suggested_fix,
                        suggested_replacement_code=matched.suggested_replacement_code,
                        why_replacement_is_better=matched.why_replacement_is_better,
                        confirmed=True,
                        ai_verification="Confirmed",
                        disagreement_note=None,
                    )
                )
            else:
                # Never discard a static finding when the LLM disagrees.
                consolidated.append(
                    HybridFinding(
                        source="Static Analysis",
                        tool=sf.tool,
                        category=sf.category,
                        severity=sf.severity,
                        line_number=sf.line_number,
                        error_code=sf.error_code,
                        explanation=sf.description,
                        suggested_fix=matched.suggested_fix,
                        confirmed=sf.tool != "pattern",
                        ai_verification="Disputed",
                        disagreement_note=(
                            matched.disagreement_note
                            or matched.explanation
                        ),
                    )
                )

        if ai_output is not None:
            for ai_item in ai_output.additional_findings:
                if self._overlaps_static(ai_item, static_findings):
                    continue
                consolidated.append(
                    HybridFinding(
                        source="AI Analysis",
                        tool="openai",
                        category=ai_item.category,
                        severity=ai_item.severity,
                        file_name=filename,
                        line_number=ai_item.line_number,
                        end_line_number=ai_item.end_line_number,
                        original_code_snippet=ai_item.original_code_snippet,
                        error_code=None,
                        explanation=ai_item.explanation,
                        why_is_it_wrong=ai_item.why_is_it_wrong,
                        suggested_fix=ai_item.suggested_fix,
                        suggested_replacement_code=ai_item.suggested_replacement_code,
                        why_replacement_is_better=ai_item.why_replacement_is_better,
                        confirmed=False,
                        ai_verification="AI Suggestion",
                        disagreement_note=None,
                    )
                )

        if code is not None:
            for item in consolidated:
                line, end_line, snippet = validate_and_extract_snippet(
                    code=code,
                    line_number=item.line_number,
                    end_line_number=item.end_line_number,
                    original_code_snippet=item.original_code_snippet,
                )
                item.file_name = filename
                item.line_number = line
                item.end_line_number = end_line
                item.original_code_snippet = snippet

        return sorted(
            consolidated,
            key=lambda item: (
                item.line_number if item.line_number is not None else 0,
                _SEVERITY_RANK[item.severity],
                0 if item.source == "Static Analysis" else 1,
                item.tool,
            ),
        )

    @staticmethod
    def _overlaps_static(
        ai_item: AIAdditionalFinding, static_findings: list[StaticFinding]
    ) -> bool:
        """Detect whether an AI finding duplicates an existing static finding."""
        ai_cat = _CATEGORY_ALIASES.get(
            ai_item.category.strip().lower(), ai_item.category.strip().lower()
        )
        for sf in static_findings:
            if ai_item.line_number != sf.line_number:
                continue
            sf_cat = _CATEGORY_ALIASES.get(
                sf.category.strip().lower(), sf.category.strip().lower()
            )
            if ai_cat == sf_cat:
                return True
            if ai_cat in {"runtime_error", "code_quality"} and sf_cat in {
                "unused_import",
                "unused_variable",
                "function_structure",
                "syntax_error",
            }:
                if any(
                    word in ai_item.explanation.lower()
                    for word in sf.description.lower().split()[:3]
                    if len(word) > 3
                ):
                    return True
        return False

    @staticmethod
    def _group_by_severity(
        findings: list[HybridFinding],
    ) -> dict[str, list[HybridFinding]]:
        grouped: dict[str, list[HybridFinding]] = defaultdict(list)
        for finding in findings:
            grouped[finding.severity.value].append(finding)
        return dict(grouped)

    @staticmethod
    def _group_by_category(
        findings: list[HybridFinding],
    ) -> dict[str, list[HybridFinding]]:
        grouped: dict[str, list[HybridFinding]] = defaultdict(list)
        for finding in findings:
            grouped[finding.category].append(finding)
        return dict(grouped)

    @staticmethod
    def _build_fallback_summary(
        findings: list[HybridFinding], syntax_valid: bool
    ) -> str:
        if not syntax_valid:
            return "Static analysis detected syntax errors; AI enrichment was unavailable."
        if not findings:
            return "Static analysis completed with no issues found (AI enrichment unavailable)."
        return f"Static analysis detected {len(findings)} issue(s); AI enrichment was unavailable."
