"""Python AST structural analyzer for static code inspection."""

import ast

from app.schemas.review import IssueSeverity
from app.schemas.static_analysis import StaticFinding

_COMPLEXITY_THRESHOLD_MEDIUM = 10
_COMPLEXITY_THRESHOLD_HIGH = 15
_MAX_NESTING_DEPTH = 4
_MAX_FUNCTION_ARGS = 6
_MUTABLE_DEFAULT_CALLS = {"list", "dict", "set"}
_TERMINAL_NODES = (ast.Return, ast.Raise, ast.Break, ast.Continue)


class ASTAnalyzer:
    """Inspects Python AST without compiling or executing submitted code."""

    def analyze(self, code: str) -> tuple[bool, list[StaticFinding]]:
        """Parse and analyze Python AST. Returns (syntax_valid, findings)."""
        if not code.strip():
            return False, []

        try:
            tree = ast.parse(code)
        except SyntaxError as exc:
            line = exc.lineno if isinstance(exc.lineno, int) and exc.lineno >= 1 else None
            msg = exc.msg or "Invalid Python syntax"
            return False, [
                StaticFinding(
                    tool="ast",
                    category="Syntax Error",
                    severity=IssueSeverity.HIGH,
                    line_number=line,
                    error_code="AST000",
                    description=f"SyntaxError: {msg}",
                )
            ]

        findings: list[StaticFinding] = []
        findings.extend(self._detect_unused_imports(tree))
        findings.extend(self._detect_unused_local_variables(tree))
        findings.extend(self._analyze_functions(tree))
        findings.extend(self._detect_bare_excepts(tree))
        return True, findings

    def _detect_unused_imports(self, tree: ast.Module) -> list[StaticFinding]:
        """Find imported names that are never referenced in the module."""
        imported: list[tuple[str, int, str]] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    bound = (alias.asname or alias.name.split(".")[0]).strip()
                    if bound and bound != "_":
                        imported.append((bound, node.lineno, alias.name))
            elif isinstance(node, ast.ImportFrom):
                if node.module == "__future__":
                    continue
                for alias in node.names:
                    if alias.name == "*":
                        continue
                    bound = (alias.asname or alias.name).strip()
                    if bound and bound != "_":
                        imported.append((bound, node.lineno, alias.name))

        loaded_names = {
            node.id
            for node in ast.walk(tree)
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
        }

        findings: list[StaticFinding] = []
        for bound_name, lineno, orig_name in imported:
            if bound_name not in loaded_names:
                findings.append(
                    StaticFinding(
                        tool="ast",
                        category="Unused Import",
                        severity=IssueSeverity.MEDIUM,
                        line_number=lineno,
                        error_code="AST001",
                        description=f"Unused import '{orig_name}'.",
                    )
                )
        return findings

    def _detect_unused_local_variables(
        self, tree: ast.Module
    ) -> list[StaticFinding]:
        """Find local variables assigned inside functions that are never read."""
        findings: list[StaticFinding] = []
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue

            param_names = self._get_param_names(node.args)
            nonlocal_or_global: set[str] = set()
            assigned: dict[str, int] = {}
            loaded: set[str] = set()

            for child in self._walk_function_body(node):
                if isinstance(child, (ast.Global, ast.Nonlocal)):
                    nonlocal_or_global.update(child.names)
                elif isinstance(child, ast.Name):
                    if isinstance(child.ctx, ast.Store):
                        if child.id not in assigned and not child.id.startswith("_"):
                            assigned[child.id] = child.lineno
                    elif isinstance(child.ctx, ast.Load):
                        loaded.add(child.id)

            for var_name, lineno in assigned.items():
                if (
                    var_name not in loaded
                    and var_name not in param_names
                    and var_name not in nonlocal_or_global
                ):
                    findings.append(
                        StaticFinding(
                            tool="ast",
                            category="Unused Variable",
                            severity=IssueSeverity.LOW,
                            line_number=lineno,
                            error_code="AST002",
                            description=f"Unused local variable '{var_name}' in function '{node.name}'.",
                        )
                    )
        return findings

    def _analyze_functions(self, tree: ast.Module) -> list[StaticFinding]:
        """Check complexity, nesting depth, mutable defaults, arg counts, and unreachable code."""
        findings: list[StaticFinding] = []
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue

            complexity = self._cyclomatic_complexity(node)
            if complexity > _COMPLEXITY_THRESHOLD_HIGH:
                findings.append(
                    StaticFinding(
                        tool="ast",
                        category="Complexity",
                        severity=IssueSeverity.HIGH,
                        line_number=node.lineno,
                        error_code="AST003",
                        description=(
                            f"Function '{node.name}' has high cyclomatic complexity ({complexity})."
                        ),
                    )
                )
            elif complexity > _COMPLEXITY_THRESHOLD_MEDIUM:
                findings.append(
                    StaticFinding(
                        tool="ast",
                        category="Complexity",
                        severity=IssueSeverity.MEDIUM,
                        line_number=node.lineno,
                        error_code="AST003",
                        description=(
                            f"Function '{node.name}' has elevated cyclomatic complexity ({complexity})."
                        ),
                    )
                )

            max_depth = self._max_nesting_depth(node.body)
            if max_depth > _MAX_NESTING_DEPTH:
                findings.append(
                    StaticFinding(
                        tool="ast",
                        category="Complexity",
                        severity=IssueSeverity.MEDIUM,
                        line_number=node.lineno,
                        error_code="AST004",
                        description=(
                            f"Function '{node.name}' has deep nesting (depth {max_depth})."
                        ),
                    )
                )

            findings.extend(self._check_mutable_defaults(node))

            total_args = len(node.args.posonlyargs) + len(node.args.args) + len(node.args.kwonlyargs)
            if total_args > _MAX_FUNCTION_ARGS:
                findings.append(
                    StaticFinding(
                        tool="ast",
                        category="Function Structure",
                        severity=IssueSeverity.LOW,
                        line_number=node.lineno,
                        error_code="AST007",
                        description=(
                            f"Function '{node.name}' accepts {total_args} arguments (recommended <= {_MAX_FUNCTION_ARGS})."
                        ),
                    )
                )

            findings.extend(self._check_unreachable_statements(node.body))
        return findings

    def _check_mutable_defaults(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef
    ) -> list[StaticFinding]:
        """Detect mutable default argument values in function definitions."""
        defaults: list[ast.expr] = [
            *node.args.defaults,
            *[d for d in node.args.kw_defaults if d is not None],
        ]
        findings: list[StaticFinding] = []
        for default in defaults:
            is_mutable = isinstance(default, (ast.List, ast.Dict, ast.Set)) or (
                isinstance(default, ast.Call)
                and isinstance(default.func, ast.Name)
                and default.func.id in _MUTABLE_DEFAULT_CALLS
            )
            if is_mutable:
                findings.append(
                    StaticFinding(
                        tool="ast",
                        category="Function Structure",
                        severity=IssueSeverity.HIGH,
                        line_number=default.lineno,
                        error_code="AST005",
                        description=(
                            f"Function '{node.name}' uses a mutable default argument."
                        ),
                    )
                )
        return findings

    def _check_unreachable_statements(
        self, statements: list[ast.stmt]
    ) -> list[StaticFinding]:
        """Detect statements appearing after return/raise/break/continue in a block."""
        findings: list[StaticFinding] = []
        for idx, stmt in enumerate(statements):
            if isinstance(stmt, _TERMINAL_NODES) and idx + 1 < len(statements):
                next_stmt = statements[idx + 1]
                findings.append(
                    StaticFinding(
                        tool="ast",
                        category="Function Structure",
                        severity=IssueSeverity.MEDIUM,
                        line_number=next_stmt.lineno,
                        error_code="AST008",
                        description="Unreachable code detected after control-flow termination.",
                    )
                )
                break
            for child_body in self._child_statement_lists(stmt):
                findings.extend(self._check_unreachable_statements(child_body))
        return findings

    @staticmethod
    def _detect_bare_excepts(tree: ast.Module) -> list[StaticFinding]:
        """Detect bare except clauses that swallow all exceptions."""
        return [
            StaticFinding(
                tool="ast",
                category="Function Structure",
                severity=IssueSeverity.MEDIUM,
                line_number=node.lineno,
                error_code="AST006",
                description="Bare 'except:' catches SystemExit and KeyboardInterrupt; catch specific exceptions.",
            )
            for node in ast.walk(tree)
            if isinstance(node, ast.ExceptHandler) and node.type is None
        ]

    @staticmethod
    def _get_param_names(args: ast.arguments) -> set[str]:
        names = {a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs)}
        if args.vararg:
            names.add(args.vararg.arg)
        if args.kwarg:
            names.add(args.kwarg.arg)
        return names

    @staticmethod
    def _walk_function_body(
        func: ast.FunctionDef | ast.AsyncFunctionDef,
    ) -> list[ast.AST]:
        """Walk statements inside a function without descending into nested functions/classes."""
        collected: list[ast.AST] = []
        stack: list[ast.AST] = list(func.body)
        while stack:
            current = stack.pop()
            if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            collected.append(current)
            stack.extend(ast.iter_child_nodes(current))
        return collected

    @staticmethod
    def _cyclomatic_complexity(
        func: ast.FunctionDef | ast.AsyncFunctionDef,
    ) -> int:
        complexity = 1
        for node in ast.walk(func):
            if isinstance(
                node,
                (
                    ast.If,
                    ast.For,
                    ast.AsyncFor,
                    ast.While,
                    ast.With,
                    ast.AsyncWith,
                    ast.ExceptHandler,
                    ast.IfExp,
                ),
            ):
                complexity += 1
            elif isinstance(node, ast.BoolOp):
                complexity += max(len(node.values) - 1, 0)
            elif isinstance(node, ast.comprehension):
                complexity += len(node.ifs)
        return complexity

    @classmethod
    def _max_nesting_depth(cls, statements: list[ast.stmt], depth: int = 0) -> int:
        max_seen = depth
        nesting_types = (
            ast.If,
            ast.For,
            ast.AsyncFor,
            ast.While,
            ast.With,
            ast.AsyncWith,
            ast.Try,
        )
        for stmt in statements:
            next_depth = depth + 1 if isinstance(stmt, nesting_types) else depth
            max_seen = max(max_seen, next_depth)
            for child_body in cls._child_statement_lists(stmt):
                max_seen = max(
                    max_seen, cls._max_nesting_depth(child_body, next_depth)
                )
        return max_seen

    @staticmethod
    def _child_statement_lists(stmt: ast.stmt) -> list[list[ast.stmt]]:
        lists: list[list[ast.stmt]] = []
        for attr in ("body", "orelse", "finalbody"):
            val = getattr(stmt, attr, None)
            if isinstance(val, list):
                lists.append(val)
        handlers = getattr(stmt, "handlers", None)
        if isinstance(handlers, list):
            for handler in handlers:
                if isinstance(handler, ast.ExceptHandler):
                    lists.append(handler.body)
        return lists
