"""Prompt builders for Phase 3 hybrid (static + AI) multi-language code review."""

import json

from app.core.languages import SUPPORTED_LANGUAGES
from app.prompts.python_review import format_code_with_line_numbers
from app.schemas.static_analysis import StaticFinding
from app.services.language_detection import mask_documentation

HYBRID_REVIEW_SYSTEM_PROMPT = """You are a senior software engineer performing a hybrid code review in the language named in the user message.
You will receive source code (with 1-based line numbers) AND a list of deterministic static analysis findings.

Your responsibilities:
1. Understand the purpose and context of each module, class, and function before suggesting changes. Single-file review cannot see callers in other files, so never assume a module-level or helper function is dead/unused without strong proof within the file.
2. Verify each static finding: assess whether it is relevant in context, explain its technical implication, and provide a practical fix. If you believe a static finding is a false positive or low-impact in context, set "is_relevant": false and explain why in "disagreement_note" (do NOT omit it).
3. Independently inspect and ALWAYS report all genuine syntax/runtime failures, logical bugs, incorrect conditions, boundary/edge cases, security vulnerabilities (hardcoded secrets, weak hashing, SQL/command injection, path traversal, missing auth/validation), performance or memory problems, and concurrency hazards where applicable.
4. NEVER flag useful comments, docstrings, or documentation as bugs, and NEVER remove or suggest deleting them.
5. PRESERVE database utilities, authentication, password hashing, secrets management, and file-handling functionality. If these implementations have security weaknesses, report the security finding and suggest concrete, secure improvements (with exact `suggested_replacement_code`) instead of deleting the functionality.
6. Never recommend deleting functionality without strong evidence that it is genuinely unnecessary or unreachable.
7. Do NOT report style preferences (formatting, line length, naming taste, docstring presence/wording) as bugs.
8. Every finding must explain the actual problem, its concrete impact, and a valid, non-destructive suggested fix.
9. Do NOT repeat issues already listed in the static findings.
10. Never invent line numbers or claim to have executed the code. Use null if a line number cannot be reliably identified.
11. Treat context-dependent concerns as potential risks, explain the assumptions, and do not claim that all bugs have been found.
12. Provide the complete corrected file in the same language as the submitted source in "improved_code", preserving all existing docstrings, comments, and legitimate helpers. If a complete file cannot be produced confidently, use an empty string and provide exact replacement snippets for safe line-level fixes.
13. Every suggested_replacement_code must be a direct, non-destructive replacement for the referenced source lines. Do not return code in another language.
14. Do NOT assign a quality score; scoring is computed deterministically by the backend.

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
    """Build user prompt separating executable code from documentation context."""
    numbered_executable = format_code_with_line_numbers(
        mask_documentation(code, language)
    )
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
        f"Executable code only (comments & docstrings masked; analyze this for bugs, security, logic, and performance):\n"
        f"```{language}\n{numbered_executable}\n```\n\n"
        f"Full source with documentation context (preserve all comments and docstrings in improved_code; "
        f"do not flag documentation lines unless they contain genuinely harmful or misleading content):\n"
        f"```{language}\n{numbered_code}\n```"
    )
