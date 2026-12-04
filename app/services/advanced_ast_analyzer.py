"""Advanced AST analyzer for performance, duplication, and edge-case patterns."""

import ast
from collections import defaultdict

from app.schemas.review import IssueSeverity
from app.schemas.static_analysis import StaticFinding

_LOOP_NODES = (ast.For, ast.AsyncFor, ast.While)
_EXPENSIVE_LOOP_CALLS = {"sorted", "set", "list", "dict"}


class AdvancedASTAnalyzer:
    """Detects performance anti-patterns, duplicated blocks, and edge-case risks via AST."""

    def analyze(self, code: str) -> list[StaticFinding]:
        """Parse AST safely without executing code and return normalized findings."""
        if not code.strip():
            return []

        try:
            tree = ast.parse(code)
        except SyntaxError:
            return []

        findings: list[StaticFinding] = []
        findings.extend(self._detect_performance_patterns(tree))
        findings.extend(self._detect_code_duplication(tree))
        findings.extend(self._detect_edge_case_risks(tree))
        return findings

    def _detect_performance_patterns(
        self, tree: ast.Module
    ) -> list[StaticFinding]:
        """Detect nested loops, string += in loops, and repeated invariant calls."""
        findings: list[StaticFinding] = []
        seen_nested: set[int] = set()
        seen_concat: set[int] = set()
        seen_calls: set[int] = set()

        for node in ast.walk(tree):
            if not isinstance(node, _LOOP_NODES):
                continue

            for child in self._walk_loop_body(node):
                if isinstance(child, _LOOP_NODES) and child.lineno not in seen_nested:
                    seen_nested.add(child.lineno)
                    findings.append(
                        StaticFinding(
                            tool="ast",
                            category="Performance",
                            severity=IssueSeverity.MEDIUM,
                            line_number=child.lineno,
                            error_code="AST101",
                            description=(
                                "Nested loop detected; may lead to quadratic time complexity "
                                "depending on input sizes."
                            ),
                        )
                    )
                elif (
                    isinstance(child, ast.AugAssign)
                    and isinstance(child.op, ast.Add)
                    and isinstance(child.value, (ast.Constant, ast.JoinedStr))
                    and (
                        isinstance(child.value, ast.JoinedStr)
                        or isinstance(child.value.value, str)
                    )
                    and child.lineno not in seen_concat
                ):
                    seen_concat.add(child.lineno)
                    findings.append(
                        StaticFinding(
                            tool="ast",
                            category="Performance",
                            severity=IssueSeverity.LOW,
                            line_number=child.lineno,
                            error_code="AST102",
                            description=(
                                "String concatenation inside a loop; consider collecting parts "
                                "and using ''.join()."
                            ),
                        )
                    )
                elif (
                    isinstance(child, ast.Call)
                    and isinstance(child.func, ast.Name)
                    and child.func.id in _EXPENSIVE_LOOP_CALLS
                    and child.lineno not in seen_calls
                ):
                    if child.func.id == "sorted":
                        seen_calls.add(child.lineno)
                        findings.append(
                            StaticFinding(
                                tool="ast",
                                category="Performance",
                                severity=IssueSeverity.MEDIUM,
                                line_number=child.lineno,
                                error_code="AST103",
                                description=(
                                    "sorted() called inside a loop; hoist invariant sorting "
                                    "outside the loop if the collection does not change."
                                ),
                            )
                        )
        return findings

    def _detect_code_duplication(self, tree: ast.Module) -> list[StaticFinding]:
        """Detect structurally identical functions or repeated multi-statement blocks."""
        findings: list[StaticFinding] = []
        body_dumps: dict[str, list[tuple[str, int]]] = defaultdict(list)

        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                stmts = [
                    s
                    for s in node.body
                    if not (
                        isinstance(s, ast.Expr)
                        and isinstance(s.value, ast.Constant)
                        and isinstance(s.value.value, str)
                    )
                ]
                if len(stmts) >= 2:
                    signature = "|".join(
                        ast.dump(s, include_attributes=False) for s in stmts
                    )
                    body_dumps[signature].append((node.name, node.lineno))

        for matches in body_dumps.values():
            if len(matches) >= 2:
                first_name, _ = matches[0]
                for dup_name, dup_line in matches[1:]:
                    findings.append(
                        StaticFinding(
                            tool="ast",
                            category="Code Duplication",
                            severity=IssueSeverity.MEDIUM,
                            line_number=dup_line,
                            error_code="AST201",
                            description=(
                                f"Function '{dup_name}' duplicates the logic of '{first_name}'; "
                                "consider extracting a shared reusable function."
                            ),
                        )
                    )

        # Also check repeated multi-statement sequences (window=3) within blocks
        window_dumps: dict[str, list[int]] = defaultdict(list)
        for node in ast.walk(tree):
            body = getattr(node, "body", None)
            if not isinstance(body, list) or len(body) < 3:
                continue
            for idx in range(len(body) - 2):
                window = body[idx : idx + 3]
                key = "|".join(
                    ast.dump(stmt, include_attributes=False) for stmt in window
                )
                window_dumps[key].append(window[0].lineno)

        reported_lines: set[int] = set()
        for lines in window_dumps.values():
            if len(lines) >= 2:
                for dup_line in lines[1:]:
                    if dup_line not in reported_lines:
                        reported_lines.add(dup_line)
                        findings.append(
                            StaticFinding(
                                tool="ast",
                                category="Code Duplication",
                                severity=IssueSeverity.LOW,
                                line_number=dup_line,
                                error_code="AST202",
                                description=(
                                    "Repeated multi-statement code block detected; consider "
                                    "extracting a reusable helper function."
                                ),
                            )
                        )

        return findings

    def _detect_edge_case_risks(self, tree: ast.Module) -> list[StaticFinding]:
        """Detect unguarded division by variable and risky range(1, len(...)) patterns."""
        findings: list[StaticFinding] = []
        seen_div: set[int] = set()
        seen_off_by_one: set[int] = set()

        for node in ast.walk(tree):
            if (
                isinstance(node, ast.BinOp)
                and isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod))
                and not (
                    isinstance(node.right, ast.Constant)
                    and isinstance(node.right.value, (int, float))
                    and node.right.value != 0
                )
                and node.lineno not in seen_div
            ):
                seen_div.add(node.lineno)
                findings.append(
                    StaticFinding(
                        tool="ast",
                        category="Edge Case",
                        severity=IssueSeverity.MEDIUM,
                        line_number=node.lineno,
                        error_code="AST301",
                        description=(
                            "Division or modulo by a dynamic expression without an inline "
                            "constant non-zero divisor; verify zero/empty-input guards."
                        ),
                    )
                )

            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "range"
                and len(node.args) >= 2
                and isinstance(node.args[0], ast.Constant)
                and node.args[0].value == 1
                and isinstance(node.args[1], ast.Call)
                and isinstance(node.args[1].func, ast.Name)
                and node.args[1].func.id == "len"
                and node.lineno not in seen_off_by_one
            ):
                seen_off_by_one.add(node.lineno)
                findings.append(
                    StaticFinding(
                        tool="ast",
                        category="Edge Case",
                        severity=IssueSeverity.MEDIUM,
                        line_number=node.lineno,
                        error_code="AST302",
                        description=(
                            "range(1, len(...)) skips index 0; verify this is not an "
                            "off-by-one boundary error."
                        ),
                    )
                )
        return findings

    @staticmethod
    def _walk_loop_body(loop_node: ast.AST) -> list[ast.AST]:
        collected: list[ast.AST] = []
        stack: list[ast.AST] = list(getattr(loop_node, "body", []))
        while stack:
            current = stack.pop()
            if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            collected.append(current)
            if not isinstance(current, _LOOP_NODES):
                stack.extend(ast.iter_child_nodes(current))
        return collected
