"""Deterministic static pattern analyzer for non-Python programming languages."""

import re

from tree_sitter import Node

from app.schemas.review import IssueSeverity
from app.schemas.static_analysis import StaticFinding
from app.services.language_detection import mask_comments, parse_source
from app.services.language_detection import parse_source_tree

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
_IDENTIFIER = r"[A-Za-z_$][\w$]*"
_INDEX_ACCESS_PATTERN = re.compile(r"\[\s*{index}\s*\]")
_C_STYLE_INDEX_LOOP = re.compile(
    rf"\bfor\s*\(\s*(?:[\w:*&<>]+\s+)*(?P<index>{_IDENTIFIER})\s*=\s*0\s*;"
    rf"\s*(?P=index)\s*<=\s*(?P<bound>[^;]+);"
)
_GO_INDEX_LOOP = re.compile(
    rf"\bfor\s+(?P<index>{_IDENTIFIER})\s*:=\s*0\s*;"
    rf"\s*(?P=index)\s*<=\s*(?P<bound>[^;]+);"
)
_RUST_INDEX_LOOP = re.compile(
    rf"\bfor\s+(?P<index>{_IDENTIFIER})\s+in\s+0\s*\.\.\s*=\s*(?P<bound>[^\s{{]+)"
)
_PYTHON_INDEX_LOOP = re.compile(
    rf"\bfor\s+(?P<index>{_IDENTIFIER})\s+in\s+range\s*\([^)]*"
    rf"(?:len\s*\([^)]*\)|\b(?:length|size|count)\b)\s*\+\s*1"
)
_DYNAMIC_DIVISOR = re.compile(
    rf"(?:/|%)\s*(?P<denominator>{_IDENTIFIER}(?:\s*\.\s*{_IDENTIFIER})*"
    rf"(?:\s*\([^()]*\))?)\s*$"
)
_CONTRADICTORY_COMPARISONS = re.compile(
    rf"\b(?P<name>{_IDENTIFIER})\s*<\s*(?P<left>-?\d+)\s*"
    rf"(?:&&|\band\b)\s*(?P=name)\s*>\s*(?P<right>-?\d+)\b"
    rf"|\b(?P<name2>{_IDENTIFIER})\s*>\s*(?P<left2>-?\d+)\s*"
    rf"(?:&&|\band\b)\s*(?P=name2)\s*<\s*(?P<right2>-?\d+)\b"
)
_LOOP_NODE_TYPES = {
    "for_statement",
    "for_expression",
    "while_statement",
    "while_expression",
    "loop_expression",
}


class MultiLangPatternAnalyzer:
    """Runs language-aware Tree-sitter and conservative pattern checks."""

    def analyze(
        self, code: str, language: str
    ) -> tuple[bool, list[StaticFinding]]:
        """Analyze source code and return (parsed_without_errors, findings)."""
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

        findings.extend(self._detect_index_boundaries(code_without_comments, language))
        findings.extend(self._detect_dynamic_divisors(code, language))
        findings.extend(self._detect_contradictory_conditions(code, language))
        findings.extend(self._detect_nested_loops(code, language))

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

    def _detect_index_boundaries(
        self, code: str, language: str
    ) -> list[StaticFinding]:
        """Flag indexed loops whose inclusive upper bound commonly overruns a sequence."""
        tree = parse_source_tree(code, language)
        patterns = {
            "python": _PYTHON_INDEX_LOOP,
            "javascript": _C_STYLE_INDEX_LOOP,
            "typescript": _C_STYLE_INDEX_LOOP,
            "java": _C_STYLE_INDEX_LOOP,
            "cpp": _C_STYLE_INDEX_LOOP,
            "c": _C_STYLE_INDEX_LOOP,
            "go": _GO_INDEX_LOOP,
            "rust": _RUST_INDEX_LOOP,
        }
        pattern = patterns.get(language)
        if pattern is None:
            return []

        findings: list[StaticFinding] = []
        seen_lines: set[int] = set()
        for node in self._walk_nodes(tree.root_node):
            if node.type not in _LOOP_NODE_TYPES:
                continue
            loop_text = node.text.decode("utf-8", errors="replace")
            match = pattern.search(loop_text)
            if match is None:
                continue
            index_name = match.group("index")
            access_pattern = re.compile(
                _INDEX_ACCESS_PATTERN.pattern.format(index=re.escape(index_name))
            )
            if not access_pattern.search(loop_text):
                continue
            line_number = node.start_point.row + 1
            if line_number in seen_lines:
                continue
            seen_lines.add(line_number)
            findings.append(
                StaticFinding(
                    tool="pattern",
                    category="Edge Case",
                    severity=IssueSeverity.MEDIUM,
                    line_number=line_number,
                    error_code="ML_EDGE002",
                    description=(
                        "Indexed loop includes its upper bound "
                        f"({match.groupdict().get('bound') or 'range limit'}); "
                        "zero-based sequences commonly end at length - 1. Verify this does not access "
                        "one element past the end."
                    ),
                )
            )
        return findings

    def _detect_dynamic_divisors(
        self, code: str, language: str
    ) -> list[StaticFinding]:
        """Flag non-literal divisors as runtime risks requiring a zero-value guard."""
        tree = parse_source_tree(code, language)
        findings: list[StaticFinding] = []
        seen_lines: set[int] = set()
        for node in self._walk_nodes(tree.root_node):
            if node.type not in {"binary_expression", "binary_operator"}:
                continue
            expression = node.text.decode("utf-8", errors="replace").strip()
            match = _DYNAMIC_DIVISOR.search(expression)
            if match is None:
                continue
            denominator = match.group("denominator").strip()
            if denominator.isdigit() or denominator in {"true", "false"}:
                continue
            line_number = node.start_point.row + 1
            if line_number in seen_lines:
                continue
            seen_lines.add(line_number)
            findings.append(
                StaticFinding(
                    tool="pattern",
                    category="Runtime Error",
                    severity=IssueSeverity.MEDIUM,
                    line_number=line_number,
                    error_code="ML_EDGE003",
                    description=(
                        f"Division or modulo uses dynamic denominator '{denominator}'; "
                        "verify every reachable path excludes zero."
                    ),
                )
            )
        return findings

    def _detect_contradictory_conditions(
        self, code: str, language: str
    ) -> list[StaticFinding]:
        """Detect simple, provably contradictory numeric comparisons in one condition."""
        tree = parse_source_tree(code, language)
        findings: list[StaticFinding] = []
        seen_lines: set[int] = set()
        for node in self._walk_nodes(tree.root_node):
            if node.type not in {"binary_expression", "boolean_operator"}:
                continue
            condition = node.text.decode("utf-8", errors="replace")
            match = _CONTRADICTORY_COMPARISONS.search(condition)
            if match is None:
                continue
            if match.group("name") is not None:
                contradictory = int(match.group("right")) >= int(match.group("left"))
            else:
                contradictory = int(match.group("left2")) >= int(match.group("right2"))
            if not contradictory:
                continue
            line_number = node.start_point.row + 1
            if line_number in seen_lines:
                continue
            seen_lines.add(line_number)
            findings.append(
                StaticFinding(
                    tool="pattern",
                    category="Logical Bug",
                    severity=IssueSeverity.HIGH,
                    line_number=line_number,
                    error_code="ML_LOG002",
                    description=(
                        "A conjunction requires the same value to be below a lower bound "
                        "and above an equal or higher bound, so the condition can never be true."
                    ),
                )
            )
        return findings

    def _detect_nested_loops(self, code: str, language: str) -> list[StaticFinding]:
        """Flag nested loops as a potential input-sensitive performance risk."""
        tree = parse_source_tree(code, language)
        findings: list[StaticFinding] = []
        seen_lines: set[int] = set()
        for node in self._walk_nodes(tree.root_node):
            if node.type not in _LOOP_NODE_TYPES:
                continue
            parent = node.parent
            while parent is not None:
                if parent.type in _LOOP_NODE_TYPES:
                    line_number = node.start_point.row + 1
                    if line_number not in seen_lines:
                        seen_lines.add(line_number)
                        findings.append(
                            StaticFinding(
                                tool="pattern",
                                category="Performance",
                                severity=IssueSeverity.LOW,
                                line_number=line_number,
                                error_code="ML_PERF001",
                                description=(
                                    "Nested loops may make runtime grow with the product of "
                                    "input sizes; confirm those sizes are bounded."
                                ),
                            )
                        )
                    break
                parent = parent.parent
        return findings

    @staticmethod
    def _walk_nodes(root: Node) -> list[Node]:
        """Return a preorder traversal of Tree-sitter nodes."""
        nodes: list[Node] = []
        stack = [root]
        while stack:
            node = stack.pop()
            nodes.append(node)
            stack.extend(reversed(node.children))
        return nodes
