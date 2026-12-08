"""Content- and parser-based validation for supported source languages."""

import ast
from dataclasses import dataclass
from pathlib import PurePosixPath
import re

from tree_sitter import Tree
from tree_sitter_language_pack import get_parser

from app.core.languages import SUPPORTED_LANGUAGES, detect_language_from_path

_LANGUAGE_MARKERS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "typescript",
        re.compile(
            r"\b(interface|enum)\s+\w+|\btype\s+\w+\s*=|"
            r":\s*(string|number|boolean|unknown|any|void)\b"
        ),
    ),
    (
        "javascript",
        re.compile(r"\b(function|const|let|var)\s+\w+|=>|console\."),
    ),
    ("go", re.compile(r"(?m)^\s*package\s+\w+|\bfunc\s+\w+\s*\(")),
    ("rust", re.compile(r"\bfn\s+\w+\s*\(|\blet\s+mut\b|println!\s*!")),
    ("python", re.compile(r"(?m)^\s*(async\s+def|def|from\s+\S+\s+import)\s")),
    ("cpp", re.compile(r"#include\s*<iostream>|std::|namespace\s+\w+|template\s*<")),
    (
        "java",
        re.compile(
            r"\b(public|private|protected)\s+(class|interface|enum)\b|"
            r"System\.out\.|^\s*package\s+[\w.]+;",
            re.MULTILINE,
        ),
    ),
    (
        "c",
        re.compile(
            r"#include\s*<(stdio|stdlib|string|unistd)\.h>|"
            r"\bint\s+main\s*\(\s*(void|int)\s*\)"
        ),
    ),
)


@dataclass(frozen=True)
class LanguageDetection:
    """Language evidence for a source file."""

    detected_language: str | None
    extension_language: str | None
    parser_candidates: tuple[str, ...]
    syntax_valid: bool | None
    syntax_error_line: int | None


def parse_source(code: str, language: str) -> tuple[bool, int | None]:
    """Parse source without executing it; return validity and first error line."""
    tree = parse_source_tree(code, language)
    root = tree.root_node
    if not root.has_error:
        return True, None

    nodes = [root]
    while nodes:
        node = nodes.pop()
        if node.is_error or node.is_missing:
            return False, node.start_point.row + 1
        nodes.extend(reversed(node.children))
    return False, root.start_point.row + 1


def parse_source_tree(code: str, language: str) -> Tree:
    """Return a Tree-sitter syntax tree for source code."""
    return get_parser(language).parse(code.encode("utf-8"))


def mask_comments(code: str, language: str) -> str:
    """Blank comment bytes while preserving source lines and columns."""
    source = bytearray(code.encode("utf-8"))
    root = parse_source_tree(code, language).root_node
    nodes = [root]
    while nodes:
        node = nodes.pop()
        if "comment" in node.type:
            for index in range(node.start_byte, node.end_byte):
                if source[index] not in (10, 13):
                    source[index] = 32
        else:
            nodes.extend(node.children)
    return source.decode("utf-8")


def _blank_python_docstrings(code: str) -> str:
    """Blank Python module, class, and function docstrings while preserving line numbers."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code

    lines = code.splitlines(keepends=True)
    line_starts: list[int] = []
    offset = 0
    for line in lines:
        line_starts.append(offset)
        offset += len(line.encode("utf-8"))

    source = bytearray(code.encode("utf-8"))

    def _blank_span(stmt: ast.stmt) -> None:
        if (
            isinstance(stmt, ast.Expr)
            and isinstance(stmt.value, ast.Constant)
            and isinstance(stmt.value.value, str)
            and stmt.lineno >= 1
            and stmt.end_lineno is not None
            and stmt.end_col_offset is not None
        ):
            start_idx = line_starts[stmt.lineno - 1] + stmt.col_offset
            end_idx = line_starts[stmt.end_lineno - 1] + stmt.end_col_offset
            for idx in range(max(0, start_idx), min(len(source), end_idx)):
                if source[idx] not in (10, 13):
                    source[idx] = 32

    if tree.body:
        _blank_span(tree.body[0])
    for node in ast.walk(tree):
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            _blank_span(node.body[0])

    return source.decode("utf-8")


def mask_documentation(code: str, language: str) -> str:
    """Blank both comments and documentation blocks while preserving line numbers."""
    masked = mask_comments(code, language)
    if language == "python":
        masked = _blank_python_docstrings(masked)
    return masked


def get_documentation_line_numbers(code: str, language: str) -> set[int]:
    """Return 1-based line numbers that contain only comments or docstrings."""
    if not code.strip():
        return set()
    masked = mask_documentation(code, language)
    orig_lines = code.splitlines()
    masked_lines = masked.splitlines()
    doc_lines: set[int] = set()
    for lineno, (orig, exec_only) in enumerate(zip(orig_lines, masked_lines), start=1):
        if orig.strip() and not exec_only.strip():
            doc_lines.add(lineno)
    return doc_lines


def detect_source_language(code: str, filename: str | None = None) -> LanguageDetection:
    """Resolve language from extension and successful parsers, preserving ambiguity."""
    extension_language = detect_language_from_path(filename or "")
    if not code.strip():
        return LanguageDetection(
            detected_language=extension_language,
            extension_language=extension_language,
            parser_candidates=(),
            syntax_valid=None,
            syntax_error_line=None,
        )

    valid_languages: list[str] = []
    parse_results: dict[str, tuple[bool, int | None]] = {}
    for language in SUPPORTED_LANGUAGES:
        result = parse_source(code, language)
        parse_results[language] = result
        if result[0]:
            valid_languages.append(language)

    if extension_language in valid_languages:
        detected_language = extension_language
    elif len(valid_languages) == 1:
        detected_language = valid_languages[0]
    elif valid_languages:
        detected_language = next(
            (
                language
                for language, marker in _LANGUAGE_MARKERS
                if language in valid_languages and marker.search(code)
            ),
            None,
        )
    elif extension_language is not None:
        marker_languages = [
            language
            for language, marker in _LANGUAGE_MARKERS
            if marker.search(code)
        ]
        detected_language = (
            marker_languages[0]
            if len(marker_languages) == 1
            else extension_language
        )
    else:
        detected_language = None

    syntax_result = parse_results.get(detected_language) if detected_language else None
    return LanguageDetection(
        detected_language=detected_language,
        extension_language=extension_language,
        parser_candidates=tuple(valid_languages),
        syntax_valid=syntax_result[0] if syntax_result else None,
        syntax_error_line=syntax_result[1] if syntax_result else None,
    )


def suggest_filename(filename: str, language: str) -> str:
    """Replace a filename's extension with the preferred extension for a language."""
    spec = SUPPORTED_LANGUAGES[language]
    path = PurePosixPath(filename.replace("\\", "/"))
    suffix = spec.extensions[0]
    stem = path.name[: -len(path.suffix)] if path.suffix else path.name
    suggested_name = f"{stem or 'snippet'}{suffix}"
    return str(path.parent / suggested_name) if str(path.parent) != "." else suggested_name
