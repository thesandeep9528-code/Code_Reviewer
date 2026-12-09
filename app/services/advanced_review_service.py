"""Phase 5 Advanced Code Review orchestration service."""

from collections import defaultdict
import difflib
import logging

from app.core.config import Settings
from app.core.exceptions import CodeReviewerError, PayloadTooLargeError
from app.prompts.advanced_review import (
    ADVANCED_REVIEW_SYSTEM_PROMPT,
    build_advanced_review_user_prompt,
)
from app.schemas.advanced_review import (
    AdvancedAIOutput,
    AdvancedReviewRequest,
    AdvancedReviewResponse,
    BeforeAfterComparison,
)
from app.schemas.hybrid_review import (
    HybridAIOutput,
    HybridFinding,
)
from app.schemas.static_analysis import StaticAnalysisRequest
from app.services.advanced_llm_client import AdvancedLLMProtocol
from app.services.finding_normalizer import FindingNormalizer
from app.services.finding_enrichment import (
    build_suggested_code,
    is_language_mismatch,
)
from app.services.hybrid_review_service import HybridReviewService
from app.services.scoring import compute_dimensional_scores
from app.services.static_analysis_service import StaticAnalysisService

logger = logging.getLogger(__name__)


class AdvancedReviewService:
    """Combines deep static analysis, AI insights, before/after diff, and 4D scoring."""

    def __init__(
        self,
        settings: Settings,
        static_service: StaticAnalysisService,
        advanced_llm_client: AdvancedLLMProtocol,
        normalizer: FindingNormalizer | None = None,
    ) -> None:
        self._settings = settings
        self._static_service = static_service
        self._advanced_llm_client = advanced_llm_client
        self._normalizer = normalizer or FindingNormalizer()

    async def review_code(
        self, request: AdvancedReviewRequest
    ) -> AdvancedReviewResponse:
        """Execute Phase 5 advanced review without executing submitted code."""
        if len(request.code) > self._settings.max_code_length:
            raise PayloadTooLargeError(
                f"Submitted code exceeds maximum allowed length of "
                f"{self._settings.max_code_length} characters."
            )

        base_static = await self._static_service.analyze_code(
            StaticAnalysisRequest(
                code=request.code,
                language=request.language,
                filename=request.filename,
            )
        )
        combined_static = self._normalizer.normalize(
            list(base_static.findings)
        )

        limitations: list[str] = [
            "Static analysis and AST checks inspect single-file structure without runtime execution.",
            "Complexity estimates without runtime profiling assume typical input structures and may vary.",
            "Suggested code is not automatically applied; verify behavior before adopting changes.",
        ]
        if not base_static.syntax_valid:
            limitations.append(
                "Source code contains syntax errors; advanced AST and semantic checks may be incomplete."
            )

        ai_output: AdvancedAIOutput | None = None
        ai_status = "completed"

        user_prompt = build_advanced_review_user_prompt(
            code=request.code,
            static_findings=combined_static,
            filename=request.filename,
            language=request.language,
        )
        try:
            ai_output = await self._advanced_llm_client.review_advanced(
                system_prompt=ADVANCED_REVIEW_SYSTEM_PROMPT,
                user_prompt=user_prompt,
            )
            limitations.append(
                "Possible improvements (AI Analysis) are heuristic suggestions and are not deterministically verified."
            )
        except CodeReviewerError as exc:
            ai_status = "degraded"
            logger.warning(
                "Advanced AI enrichment degraded (%s): %s",
                exc.error_code,
                exc.message,
            )
            limitations.append(
                f"AI analysis unavailable or malformed ({exc.error_code}); report reflects deterministic static analysis only."
            )

        hybrid_ai_adapter: HybridAIOutput | None = None
        if ai_output is not None:
            hybrid_ai_adapter = HybridAIOutput(
                summary=ai_output.summary,
                static_assessments=ai_output.static_assessments,
                additional_findings=ai_output.additional_findings,
                improved_code=ai_output.improved_code,
            )

        merged_findings = HybridReviewService._merge_findings(
            static_findings=combined_static,
            ai_output=hybrid_ai_adapter,
            code=request.code,
            filename=request.filename,
            language=request.language,
        )

        confirmed_issues = [f for f in merged_findings if f.confirmed]
        possible_improvements = [f for f in merged_findings if not f.confirmed]

        scoring = compute_dimensional_scores(merged_findings)
        suggested_code = (
            (ai_output.improved_code or request.code)
            if ai_output is not None
            else request.code
        )
        if ai_output is not None and (
            HybridReviewService._is_destructive_improved_code(
                request.code, suggested_code
            )
            or is_language_mismatch(suggested_code, request.language)
        ):
            suggested_code = request.code
        if ai_output is not None and suggested_code.strip() == request.code.strip():
            patch_preview = build_suggested_code(
                request.code,
                [finding.model_dump() for finding in merged_findings],
            )
            if patch_preview is not None:
                suggested_code = patch_preview
            else:
                suggested_code = request.code
                if any(
                    isinstance(f.suggested_replacement_code, str)
                    and f.suggested_replacement_code.strip()
                    != (f.original_code_snippet or "").strip()
                    for f in merged_findings
                ):
                    logger.warning(
                        "Advanced review corrected code matched original code despite valid replacement findings (filename=%s).",
                        request.filename or "<none>",
                    )
                    limitations.append(
                        "Full corrected file could not be assembled from unanchored or conflicting line ranges; inspect individual suggested fixes."
                    )
        unified_diff = self._build_unified_diff(
            original_code=request.code,
            suggested_code=suggested_code,
            filename=request.filename or "snippet.py",
        )
        before_after = BeforeAfterComparison(
            original_code=request.code,
            suggested_code=suggested_code,
            unified_diff=unified_diff,
            change_explanations=(
                ai_output.change_explanations if ai_output is not None else []
            ),
        )

        by_severity: dict[str, list[HybridFinding]] = defaultdict(list)
        by_category: dict[str, list[HybridFinding]] = defaultdict(list)
        for item in merged_findings:
            by_severity[item.severity.value].append(item)
            by_category[item.category].append(item)

        summary = (
            ai_output.summary
            if ai_output is not None
            else f"Static and AST analysis found {len(confirmed_issues)} confirmed issue(s); AI enrichment unavailable."
        )

        return AdvancedReviewResponse(
            summary=summary,
            syntax_valid=base_static.syntax_valid,
            ai_analysis_status=ai_status,
            analysis_checks=[
                *base_static.analysis_checks,
                HybridReviewService._ai_check_status(
                    ai_status, ai_output is not None, len(merged_findings)
                ),
            ],
            quality_score=scoring.overall_score,
            scoring=scoring,
            total_findings=len(merged_findings),
            confirmed_issues=confirmed_issues,
            possible_improvements=possible_improvements,
            findings_by_severity=dict(by_severity),
            findings_by_category=dict(by_category),
            complexity_insights=(
                ai_output.complexity_insights if ai_output is not None else []
            ),
            before_after=before_after,
            analysis_limitations=limitations,
        )

    @staticmethod
    def _build_unified_diff(
        *, original_code: str, suggested_code: str, filename: str
    ) -> str:
        diff_lines = difflib.unified_diff(
            original_code.splitlines(keepends=True),
            suggested_code.splitlines(keepends=True),
            fromfile=f"a/{filename}",
            tofile=f"b/{filename}",
        )
        return "".join(diff_lines)
