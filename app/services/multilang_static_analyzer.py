"""Deterministic static pattern analyzer for non-Python programming languages."""

import re

from app.schemas.review import IssueSeverity
from app.schemas.static_analysis import StaticFinding
from app.services.language_detection import mask_comments, parse_source

_SECRET_PATTERN = re.compile(
    r"""(?i)(api_key|apikey|secret|password|passwd|token)\s*[:=]\s*["'][^"']{4,}["']"""
)
_DANGEROUS_SINKS: dict[str, tuple[re.Pattern[str], str]] = {
    "javascript": (
        re.compile(r"\b(eval|Function)\s*\(|dangerouslySetInnerHTML"),
        "Dynamic code/HTML evaluation sink detected; sanitize inputs or avoid eval().",
    ),
    "typescript": (
        re.compile(r"\b(eval|Function)\s*\(|dangerouslySetInnerHTML"),
        "Dynamic code/HTML evaluation sink detected; sanitize inputs or avoid eval().",
    ),
    "java": (
        re.compile(r"Runtime\.getRuntime\(\)\.exec\(|ProcessBuilder\("),
        "OS command execution sink detected; validate/escape arguments strictly.",
    ),
    "cpp": (
        re.compile(r"\b(gets|strcpy|strcat|sprintf|system)\s*\("),
        "Unsafe C/C++ buffer or command function detected; use bounded alternatives.",
    ),
    "c": (
        re.compile(r"\b(gets|strcpy|strcat|sprintf|system)\s*\("),
        "Unsafe C buffer or command function detected; use bounded alternatives (fgets, snprintf).",
    ),
    "go": (
        re.compile(r"exec\.Command\(|unsafe\.Pointer"),
        "Command execution or unsafe pointer usage detected; verify input validation.",
    ),
    "rust": (
        re.compile(r"\bunsafe\s*\{"),
        "Unsafe Rust block detected; ensure memory-safety invariants are documented.",
    ),
}
_DEBUG_PATTERN = re.compile(
    r"\b(console\.log|System\.out\.print(ln)?|fmt\.Print(ln|f)?|println!)\s*\("
)
_EMPTY_CATCH_PATTERN = re.compile(r"\bcatch\s*(\([^)]*\))?\s*\{\s*\}")
_SQL_CONCAT_PATTERN = re.compile(
    r"""(?i)\b(SELECT|INSERT|UPDATE|DELETE)\b[^;\n]*(\+|\$\{)"""
)
_LOOSE_EQ_PATTERN = re.compile(r"(?<![=!<>])(==|!=)(?!=)")
_ZERO_DIV_PATTERN = re.compile(r"(?<![/])/(?![/*])\s*0\b")


class MultiLangPatternAnalyzer:
    """Runs deterministic lexical and structural checks for non-Python languages."""

    def analyze(
        self, code: str, language: str
    ) -> tuple[bool, list[StaticFinding]]:
        """Analyze source code and return (syntax_balanced, findings)."""
        if not code.strip():
            return False, []

        findings: list[StaticFinding] = []
        syntax_valid, syntax_error_line = parse_source(code, language)
        code_without_comments = mask_comments(code, language)
        lines = code_without_comments.splitlines()

        for lineno, line in enumerate(lines, start=1):
            if _SECRET_PATTERN.search(line):
                findings.append(
                    StaticFinding(
                        tool="pattern",
                        category="Security",
                        severity=IssueSeverity.HIGH,
                        line_number=lineno,
                        error_code="ML_SEC001",
                        description="Possible hardcoded credential or API token in source code.",
                    )
                )

            sink_rule = _DANGEROUS_SINKS.get(language)
            if sink_rule and sink_rule[0].search(line):
                findings.append(
                    StaticFinding(
                        tool="pattern",
                        category="Security",
                        severity=IssueSeverity.HIGH,
                        line_number=lineno,
                        error_code="ML_SEC002",
                        description=sink_rule[1],
                    )
                )

            if _DEBUG_PATTERN.search(line):
                findings.append(
                    StaticFinding(
                        tool="pattern",
                        category="Code Quality",
                        severity=IssueSeverity.LOW,
                        line_number=lineno,
                        error_code="ML_QUAL001",
                        description="Debug print/log statement found; remove or use structured logging.",
                    )
                )

            if len(line) > 120:
                findings.append(
                    StaticFinding(
                        tool="pattern",
                        category="Readability",
                        severity=IssueSeverity.LOW,
                        line_number=lineno,
                        error_code="ML_QUAL002",
                        description=f"Line exceeds 120 characters ({len(line)} chars).",
                    )
                )

            if _SQL_CONCAT_PATTERN.search(line):
                findings.append(
                    StaticFinding(
                        tool="pattern",
                        category="Security",
                        severity=IssueSeverity.HIGH,
                        line_number=lineno,
                        error_code="ML_SEC003",
                        description="Possible SQL injection via string concatenation/interpolation; use parameterized queries.",
                    )
                )

            if language in {"javascript", "typescript"} and _LOOSE_EQ_PATTERN.search(line):
                findings.append(
                    StaticFinding(
                        tool="pattern",
                        category="Logical Bug",
                        severity=IssueSeverity.LOW,
                        line_number=lineno,
                        error_code="ML_LOG001",
                        description="Loose equality (== or !=) can cause type-coercion bugs; prefer === or !==.",
                    )
                )

            if _ZERO_DIV_PATTERN.search(line):
                findings.append(
                    StaticFinding(
                        tool="pattern",
                        category="Edge Case",
                        severity=IssueSeverity.HIGH,
                        line_number=lineno,
                        error_code="ML_EDGE001",
                        description="Division by zero literal detected.",
                    )
                )

        for match in _EMPTY_CATCH_PATTERN.finditer(code_without_comments):
            lineno = code_without_comments[: match.start()].count("\n") + 1
            findings.append(
                StaticFinding(
                    tool="pattern",
                    category="Code Quality",
                    severity=IssueSeverity.MEDIUM,
                    line_number=lineno,
                    error_code="ML_QUAL003",
                    description="Empty catch block swallows errors silently.",
                )
            )

        if not syntax_valid:
            findings.append(
                StaticFinding(
                    tool="parser",
                    category="Syntax Error",
                    severity=IssueSeverity.HIGH,
                    line_number=syntax_error_line,
                    error_code="ML_SYN001",
                    description="Tree-sitter found a syntax error in the submitted source.",
                )
            )

        return syntax_valid, findings
