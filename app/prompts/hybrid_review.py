"""Prompt builders for Phase 3 hybrid (static + AI) multi-language code review."""

import json

from app.core.languages import SUPPORTED_LANGUAGES
from app.prompts.python_review import format_code_with_line_numbers
from app.schemas.static_analysis import StaticFinding

HYBRID_REVIEW_SYSTEM_PROMPT = """You are a senior software engineer performing a hybrid code review in the language named in the user message.
You will receive source code (with 1-based line numbers) AND a list of deterministic static analysis findings.

Your responsibilities:
1. Verify each static finding: assess whether it is relevant in context, explain its technical implication, and provide a practical fix. If you believe a static finding is a false positive or low-impact in context, set "is_relevant": false and explain why in "disagreement_note" (do NOT omit it).
2. Independently inspect for syntax/runtime failures, incorrect conditions, boundary cases, security flaws, performance or memory problems, input validation, exception handling, maintainability, and concurrency hazards where applicable.
3. Do NOT repeat issues already listed in the static findings.
4. Never invent line numbers or claim to have executed the code. Use null if a line number cannot be reliably identified.
5. Treat context-dependent concerns as potential risks, explain the assumptions, and do not claim that all bugs have been found.
6. Provide the complete corrected file in the same language as the submitted source in "improved_code". If a complete file cannot be produced confidently, use an empty string and provide exact replacement snippets for safe line-level fixes.
7. Every suggested_replacement_code must be a direct replacement for the referenced source lines. Do not return code in another language.
8. Do NOT assign a quality score; scoring is computed deterministically by the backend.

Return ONLY a valid JSON object matching this exact schema:
{
  "summary": "Concise overall technical summary.",
  "static_assessments": [
    {
      "error_code": "exact error_code from input static findings",
      "line_number": <integer >= 1 or null>,
      "end_line_number": <integer >= line_number or null>,
      "original_code_snippet": "Exact original source lines covered by this finding, without line-number prefixes.",
      "is_relevant": true | false,
      "explanation": "What is wrong and its technical implication.",
      "why_is_it_wrong": "Why this pattern is problematic in context.",
      "suggested_fix": "What should be changed.",
      "suggested_replacement_code": "Exact replacement code for those lines, or null if not applicable.",
      "why_replacement_is_better": "Why the replacement improves correctness, security, or quality.",
      "disagreement_note": "Required if is_relevant is false, else null."
    }
  ],
  "additional_findings": [
    {
      "severity": "Critical" | "High" | "Medium" | "Low",
      "category": "Logical Bug" | "Runtime Error" | "Edge Case" | "Code Quality" | "Readability" | "Performance" | "Security",
      "line_number": <integer >= 1 or null>,
      "end_line_number": <integer >= line_number or null>,
      "original_code_snippet": "Exact original source lines covered by this finding, without line-number prefixes.",
      "explanation": "What is wrong with this line or block.",
      "why_is_it_wrong": "Technical reason why this is wrong.",
      "suggested_fix": "What should be changed.",
      "suggested_replacement_code": "Exact replacement code for those lines, or null if not applicable.",
      "why_replacement_is_better": "Why the suggested code is better."
    }
  ],
  "improved_code": "Full improved code in the submitted language, or an empty string when a complete corrected file is unavailable."
}"""


def build_hybrid_review_user_prompt(
    code: str,
    static_findings: list[StaticFinding],
    filename: str | None = None,
    language: str = "python",
) -> str:
    """Build user prompt containing line-numbered code and serialized static findings."""
    numbered_code = format_code_with_line_numbers(code)
    language_spec = SUPPORTED_LANGUAGES.get(language.lower())
    lang_label = language_spec.display_name if language_spec else language
    header = f"Review the following {lang_label} code"
    if filename:
        header += f" (filename: {filename})"

    serialized_findings = [
        {
            "tool": f.tool,
            "error_code": f.error_code,
            "category": f.category,
            "severity": f.severity.value,
            "line_number": f.line_number,
            "description": f.description,
        }
        for f in static_findings
    ]

    return (
        f"{header}.\n\n"
        f"Static analysis findings:\n```json\n{json.dumps(serialized_findings, indent=2)}\n```\n\n"
        f"Source code (1-based line numbers on the left):\n```{language}\n{numbered_code}\n```"
    )
