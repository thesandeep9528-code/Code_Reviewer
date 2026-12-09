"""Hybrid Review Engine combining deterministic static analysis and AI review."""

from collections import defaultdict
import logging
import re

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
    classify_finding_group,
)
from app.schemas.review import IssueSeverity
from app.schemas.static_analysis import (
    AnalysisCheckStatus,
    StaticAnalysisRequest,
    StaticFinding,
)
from app.services.finding_enrichment import (
    build_suggested_code,
    build_unified_diff,
    is_language_mismatch,
    validate_and_extract_snippet,
)
from app.services.finding_normalizer import FindingNormalizer
from app.services.hybrid_llm_client import HybridLLMProtocol
from app.services.language_detection import get_documentation_line_numbers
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

_STATIC_FIX_GUIDANCE: dict[str, str] = {
    "ML_SEC001": "Remove the hardcoded credential and load it from a secret manager or protected environment setting; rotate it if it was real.",
    "ML_SEC002": "Replace the unsafe sink with a bounded or parameterized API appropriate to this language, and validate untrusted input.",
    "ML_SEC003": "Use a parameterized query and bind user-controlled values instead of concatenating them into SQL.",
    "ML_LOG001": "Use strict equality/inequality unless type coercion is intentional and documented.",
    "ML_LOG002": "Correct the bounds or boolean operator; this conjunction cannot be true as written.",
    "ML_EDGE001": "Handle a zero divisor explicitly before performing division.",
    "ML_EDGE002": "Use an exclusive upper bound for zero-based indexed iteration, or otherwise prove the inclusive bound is within the allocated range.",
    "ML_EDGE003": "Validate or guard the denominator on every reachable path and define the zero-input behavior.",
    "ML_PERF001": "Measure the input-size impact; consider a single-pass lookup or indexed collection if nested scans are not required.",
    "ML_QUAL003": "Handle the exception explicitly or log it; do not silently discard failures.",
}


class HybridReviewService:
    """Coordinates static analysis, LLM verification, deduplication, and scoring."""

    def __init__(
        self,
        settings: Settings,
        static_service: StaticAnalysisService,
        hybrid_llm_client: HybridLLMProtocol,
        normalizer: FindingNormalizer | None = None,
    ) -> None:
        self._settings = settings
        self._static_service = static_service
        self._hybrid_llm_client = hybrid_llm_client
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
            language=request.language,
        )

        quality_score, score_breakdown = compute_quality_score(merged_findings)
        by_severity = self._group_by_severity(merged_findings)
        by_category = self._group_by_category(merged_findings)
        by_group = self._group_by_finding_group(merged_findings)

        summary = (
            ai_output.summary
            if ai_output is not None
            else self._build_fallback_summary(merged_findings, static_result.syntax_valid)
        )
        improved_code = (
            ai_output.improved_code if ai_output is not None else request.code
        ) or request.code
        if ai_output is not None and (
            self._is_destructive_improved_code(request.code, improved_code)
            or is_language_mismatch(improved_code, request.language)
        ):
            improved_code = request.code
        if ai_output is not None and improved_code.strip() == request.code.strip():
            suggested_code = build_suggested_code(
                request.code,
                [finding.model_dump() for finding in merged_findings],
            )
            if suggested_code is not None:
                improved_code = suggested_code
            elif any(
                isinstance(f.suggested_replacement_code, str)
                and f.suggested_replacement_code.strip()
                != (f.original_code_snippet or "").strip()
                for f in merged_findings
            ):
                logger.warning(
                    "Corrected code matched original code despite valid replacement findings (filename=%s).",
                    request.filename or "<none>",
                )
                limitations.append(
                    "Full corrected file could not be assembled from unanchored or conflicting line ranges; inspect individual suggested fixes."
                )

        return HybridReviewResponse(
            summary=summary,
            quality_score=quality_score,
            score_breakdown=score_breakdown,
            syntax_valid=static_result.syntax_valid,
            ai_analysis_status=ai_status,
            analysis_checks=[
                *static_result.analysis_checks,
                self._ai_check_status(ai_status, ai_output is not None, len(merged_findings)),
            ],
            total_findings=len(merged_findings),
            findings=merged_findings,
            findings_by_severity=by_severity,
            findings_by_category=by_category,
            findings_by_group=by_group,
            improved_code=improved_code,
            corrected_code=improved_code,
            original_code=request.code,
            diff_output=build_unified_diff(
                request.code, improved_code, filename=request.filename or "source"
            ),
            analysis_limitations=limitations,
        )

    @staticmethod
    def _merge_findings(
        static_findings: list[StaticFinding],
        ai_output: HybridAIOutput | None,
        code: str | None = None,
        filename: str | None = None,
        language: str = "python",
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
                        suggested_fix=HybridReviewService._static_fix_guidance(sf),
                        confirmed=(
                            sf.tool != "pattern"
                            or sf.error_code in {"ML_LOG002", "ML_EDGE001"}
                        ),
                        ai_verification=(
                            "Potential Risk"
                            if sf.tool == "pattern"
                            and sf.error_code not in {"ML_LOG002", "ML_EDGE001"}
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
                if HybridReviewService._overlaps_static(ai_item, static_findings):
                    HybridReviewService._enrich_overlapping_static(ai_item, consolidated)
                    continue
                if HybridReviewService._is_destructive_or_false_positive_ai_finding(
                    ai_item
                ):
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
            doc_lines = get_documentation_line_numbers(code, language)
            code_lines = code.splitlines()
            filtered_consolidated: list[HybridFinding] = []
            for item in consolidated:
                raw_snippet = item.original_code_snippet
                line, end_line, snippet = validate_and_extract_snippet(
                    code=code,
                    line_number=item.line_number,
                    end_line_number=item.end_line_number,
                    original_code_snippet=raw_snippet,
                )
                if (
                    line is None
                    and isinstance(raw_snippet, str)
                    and raw_snippet.strip()
                ):
                    line, end_line, snippet = HybridReviewService._recover_unique_snippet_span(
                        code_lines, raw_snippet
                    )
                item.file_name = filename
                item.line_number = line
                item.end_line_number = end_line
                item.original_code_snippet = snippet
                if item.line_number is None:
                    item.end_line_number = None
                elif doc_lines and item.category.strip().lower() != "security":
                    span_end = item.end_line_number or item.line_number
                    if all(ln in doc_lines for ln in range(item.line_number, span_end + 1)):
                        continue
                filtered_consolidated.append(item)
            consolidated = filtered_consolidated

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
    def _static_fix_guidance(finding: StaticFinding) -> str:
        """Return actionable, language-neutral guidance without inventing code."""
        if finding.error_code in _STATIC_FIX_GUIDANCE:
            return _STATIC_FIX_GUIDANCE[finding.error_code]
        category_fixes = {
            "Syntax Error": "Correct the parser-reported syntax error and re-run analysis.",
            "Unused Import": "Remove the import if it is not required, or use it where intended.",
            "Unused Variable": "Remove the unused assignment or use the value as intended.",
            "Unused import": "Remove the import if it is not required, or use it where intended.",
            "Unused variable": "Remove the unused assignment or use the value as intended.",
            "Function Structure": "Review the reported control flow and handle all intended paths explicitly.",
            "Edge Case": "Define and handle the boundary input that triggers this condition.",
            "Runtime Error": "Add validation or a guard for the input that can trigger this runtime failure.",
            "Performance": "Measure the affected path and reduce repeated work when input size can grow.",
            "Security": "Validate untrusted input and use the safest language-appropriate API for this operation.",
        }
        return category_fixes.get(
            finding.category,
            "Review the finding in its surrounding code and apply the language-appropriate correction.",
        )

    @staticmethod
    def _overlaps_static(
        ai_item: AIAdditionalFinding, static_findings: list[StaticFinding]
    ) -> bool:
        """Only collapse an AI finding when its same-location explanation overlaps."""
        ai_cat = _CATEGORY_ALIASES.get(
            ai_item.category.strip().lower(), ai_item.category.strip().lower()
        )
        ai_text = HybridReviewService._meaningful_terms(
            " ".join(
                filter(
                    None,
                    (
                        ai_item.explanation,
                        ai_item.why_is_it_wrong,
                        ai_item.suggested_fix,
                    ),
                )
            )
        )
        for sf in static_findings:
            sf_cat = _CATEGORY_ALIASES.get(
                sf.category.strip().lower(), sf.category.strip().lower()
            )
            same_location = (
                ai_item.line_number is not None
                and ai_item.line_number == sf.line_number
            )
            same_category = ai_cat == sf_cat
            if not (same_location and same_category):
                continue
            static_terms = HybridReviewService._meaningful_terms(sf.description)
            shared = ai_text & static_terms
            if (
                len(shared) >= 2
                and len(shared) / min(len(ai_text), len(static_terms)) >= 0.5
            ):
                return True
        return False

    @staticmethod
    def _enrich_overlapping_static(
        ai_item: AIAdditionalFinding, consolidated: list[HybridFinding]
    ) -> None:
        """Preserve replacement code from an overlapping AI finding on the consolidated static finding."""
        if not ai_item.suggested_replacement_code:
            return
        for item in consolidated:
            if item.source != "Static Analysis":
                continue
            if item.line_number == ai_item.line_number and not item.suggested_replacement_code:
                item.suggested_replacement_code = ai_item.suggested_replacement_code
                if not item.original_code_snippet and ai_item.original_code_snippet:
                    item.original_code_snippet = ai_item.original_code_snippet
                if not item.end_line_number and ai_item.end_line_number:
                    item.end_line_number = ai_item.end_line_number
                if not item.why_is_it_wrong and ai_item.why_is_it_wrong:
                    item.why_is_it_wrong = ai_item.why_is_it_wrong
                if not item.why_replacement_is_better and ai_item.why_replacement_is_better:
                    item.why_replacement_is_better = ai_item.why_replacement_is_better
                break

    @staticmethod
    def _meaningful_terms(text: str) -> set[str]:
        """Normalize prose into evidence terms for conservative duplicate checks."""
        stop_words = {
            "a", "an", "and", "are", "as", "at", "be", "by", "can", "could",
            "for", "from", "in", "is", "it", "may", "of", "on", "or", "the",
            "this", "to", "use", "with", "would",
        }
        return {
            term
            for term in re.findall(r"[a-z0-9_]+", text.lower())
            if len(term) > 2 and term not in stop_words
        }

    @staticmethod
    def _ai_check_status(
        ai_status: str, completed: bool, finding_count: int
    ) -> AnalysisCheckStatus:
        """Report whether complete-source AI review ran successfully."""
        return AnalysisCheckStatus(
            name="ai_deep_review",
            status="completed" if completed else "unavailable",
            tools=["OpenAI"],
            findings_count=finding_count if completed else 0,
            detail=(
                "The full submitted source and deterministic findings were sent for AI review."
                if completed
                else f"AI review did not complete ({ai_status}); deterministic checks remain available."
            ),
        )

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
    def _group_by_finding_group(
        findings: list[HybridFinding],
    ) -> dict[str, list[HybridFinding]]:
        grouped: dict[str, list[HybridFinding]] = defaultdict(list)
        for finding in findings:
            group = finding.finding_group or classify_finding_group(finding.category)
            grouped[group].append(finding)
        return dict(grouped)

    @staticmethod
    def _is_destructive_or_false_positive_ai_finding(
        ai_item: AIAdditionalFinding,
    ) -> bool:
        """Reject only clearly destructive/style-only AI findings without suppressing real bugs or security fixes."""
        prose = " ".join(
            filter(
                None,
                (
                    ai_item.explanation,
                    ai_item.why_is_it_wrong,
                    ai_item.suggested_fix,
                ),
            )
        ).lower()
        snippet = (ai_item.original_code_snippet or "").strip()
        replacement = ai_item.suggested_replacement_code
        group = classify_finding_group(ai_item.category)

        # Never suppress Security Vulnerabilities, Actual Bugs, or Performance Issues
        # unless the finding is purely about deleting/complaining about a docstring or comment.
        is_pure_comment_or_docstring_snippet = bool(
            snippet
            and (
                snippet.startswith(('"""', "'''", "#", "//", "/*", "*"))
                or (
                    ('"""' in snippet or "'''" in snippet)
                    and "def " not in snippet
                    and "class " not in snippet
                )
            )
        )
        if is_pure_comment_or_docstring_snippet and any(
            kw in prose
            for kw in ("remove", "delete", "unused", "unnecessary", "docstring", "comment")
        ):
            return True

        # Reject findings that explicitly tell the user to delete a whole function/helper/docstring/comment
        # (unless it is a genuine unused import/variable or a security fix replacing an unsafe line).
        deletes_code = replacement is not None and replacement.strip() == ""
        if deletes_code and snippet:
            is_function_or_doc = bool(
                re.search(r"^\s*(?:async\s+def|def|class|function|fn|func)\b", snippet)
                or is_pure_comment_or_docstring_snippet
            )
            if is_function_or_doc:
                return True

        if group == "Code Quality / Suggestions" and (
            replacement is None or replacement.strip() == ""
        ):
            recommends_deleting_target = bool(
                re.search(
                    r"\b(remove|delete|drop)\s+(?:the\s+|this\s+)?(docstring|comment|documentation|helper function|utility function|database helper|auth function|password hashing|file-handling function)\b",
                    prose,
                )
            )
            if recommends_deleting_target and "unused import" not in prose and "unused variable" not in prose:
                return True

        # Never allow pure style preferences to be reported as Actual Bugs.
        if group == "Actual Bugs" and re.search(
            r"\b(missing docstring|line length|line exceeds|naming convention|formatting|whitespace|style preference)\b",
            prose,
        ):
            return True

        return False

    @staticmethod
    def _recover_unique_snippet_span(
        code_lines: list[str], raw_snippet: str
    ) -> tuple[int | None, int | None, str | None]:
        """Recover 1-based line span when an AI snippet uniquely matches despite a shifted line number."""
        snippet_lines = raw_snippet.splitlines()
        if not snippet_lines or len(snippet_lines) > len(code_lines):
            return None, None, None

        exact_matches = [
            idx
            for idx in range(len(code_lines) - len(snippet_lines) + 1)
            if code_lines[idx : idx + len(snippet_lines)] == snippet_lines
        ]
        if len(exact_matches) == 1:
            start = exact_matches[0] + 1
            end = start + len(snippet_lines) - 1
            return start, end, "\n".join(code_lines[start - 1 : end])

        stripped_target = [line.strip() for line in snippet_lines]
        if not any(stripped_target):
            return None, None, None
        stripped_matches = [
            idx
            for idx in range(len(code_lines) - len(snippet_lines) + 1)
            if [line.strip() for line in code_lines[idx : idx + len(snippet_lines)]]
            == stripped_target
        ]
        if len(stripped_matches) == 1:
            start = stripped_matches[0] + 1
            end = start + len(snippet_lines) - 1
            return start, end, "\n".join(code_lines[start - 1 : end])

        return None, None, None

    @staticmethod
    def _is_destructive_improved_code(original: str, improved: str) -> bool:
        """Detect when AI improved_code stripped entire functions/classes or wiped out docstrings."""
        orig_lines = [line for line in original.splitlines() if line.strip()]
        imp_lines = [line for line in improved.splitlines() if line.strip()]
        if not orig_lines or not imp_lines:
            return False

        # Reject only if function/class definitions were dropped without replacement
        orig_defs = len(re.findall(r"^\s*(?:async\s+def|def|class)\s+\w+", original, re.MULTILINE))
        imp_defs = len(re.findall(r"^\s*(?:async\s+def|def|class)\s+\w+", improved, re.MULTILINE))
        if orig_defs >= 2 and imp_defs < orig_defs:
            return True

        if len(orig_lines) >= 15 and len(imp_lines) < len(orig_lines) * 0.60:
            return True
        if len(orig_lines) >= 8 and len(imp_lines) < len(orig_lines) * 0.50:
            return True

        orig_imports = len(
            re.findall(
                r"^\s*(?:import\s+\w|from\s+\S+\s+import\s+|#include\s+[<\"])",
                original,
                re.MULTILINE,
            )
        )
        imp_imports = len(
            re.findall(
                r"^\s*(?:import\s+\w|from\s+\S+\s+import\s+|#include\s+[<\"])",
                improved,
                re.MULTILINE,
            )
        )
        if orig_imports >= 2 and (imp_imports == 0 or imp_imports < orig_imports * 0.30):
            return True

        placeholder_re = re.compile(
            r"(?m)^\s*(?:#\s*\.\.\.|//\s*\.\.\.|/\*\s*\.\.\.\s*\*/|\.\.\.\s*$)"
        )
        if placeholder_re.search(improved) and not placeholder_re.search(original):
            return True

        orig_docs = original.count('"""') + original.count("'''")
        imp_docs = improved.count('"""') + improved.count("'''")
        if orig_docs >= 2 and imp_docs == 0:
            return True

        return False

    @staticmethod
    def _build_fallback_summary(
        findings: list[HybridFinding], syntax_valid: bool
    ) -> str:
        if not syntax_valid:
            return "Static analysis detected syntax errors; AI enrichment was unavailable."
        if not findings:
            return "Static analysis completed with no issues found (AI enrichment unavailable)."
        return f"Static analysis detected {len(findings)} issue(s); AI enrichment was unavailable."
