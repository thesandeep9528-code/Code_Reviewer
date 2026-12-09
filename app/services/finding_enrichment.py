"""Shared helper for validating line numbers and extracting exact source snippets."""

from collections.abc import Mapping, Sequence
import difflib
from typing import Any

from app.services.language_detection import detect_source_language


def normalize_multiline_code(code: str) -> str:
    """Decode escaped newlines when code arrived as a single-line serialized value."""
    if not code:
        return ""
    if "\n" not in code and "\\n" in code:
        return code.replace("\\r\\n", "\n").replace("\\n", "\n").replace("\\t", "\t")
    return code


def validate_and_extract_snippet(
    *,
    code: str,
    line_number: int | None,
    end_line_number: int | None = None,
    original_code_snippet: str | None = None,
) -> tuple[int | None, int | None, str | None]:
    """Validate 1-based line numbers against code and extract the exact snippet.

    Returns (validated_line, validated_end_line, original_snippet).
    A supplied exact snippet can safely establish an omitted end line.
    """
    if (
        not isinstance(line_number, int)
        or isinstance(line_number, bool)
        or line_number < 1
    ):
        return None, None, None

    lines = code.splitlines()
    total_lines = len(lines)
    if line_number > total_lines:
        return None, None, None

    supplied_lines = (
        normalize_multiline_code(original_code_snippet).splitlines()
        if isinstance(original_code_snippet, str) and original_code_snippet.strip()
        else []
    )
    resolved_end = end_line_number
    if resolved_end is None and supplied_lines:
        resolved_end = line_number + len(supplied_lines) - 1

    if resolved_end is not None:
        if (
            not isinstance(resolved_end, int)
            or isinstance(resolved_end, bool)
            or resolved_end < line_number
            or resolved_end > total_lines
        ):
            return None, None, None
    else:
        resolved_end = line_number

    source_lines = lines[line_number - 1 : resolved_end]
    if supplied_lines and source_lines != supplied_lines:
        if [l.strip() for l in source_lines] != [l.strip() for l in supplied_lines]:
            return None, None, None
    snippet = "\n".join(source_lines)
    return line_number, resolved_end, snippet


def build_suggested_code(
    code: str, findings: Sequence[Mapping[str, Any]]
) -> str | None:
    """Apply only non-overlapping suggestions anchored to validated source lines."""
    normalized_code = normalize_multiline_code(code)
    original_lines = normalized_code.splitlines()
    patches: list[tuple[int, int, list[str]]] = []

    for finding in findings:
        replacement = finding.get("suggested_replacement_code")
        if not isinstance(replacement, str):
            continue

        replacement_lines = normalize_multiline_code(replacement).splitlines()
        start = finding.get("line_number")
        end = finding.get("end_line_number")
        original_snippet = finding.get("original_code_snippet")
        snippet_lines = (
            normalize_multiline_code(original_snippet).splitlines()
            if isinstance(original_snippet, str) and original_snippet.strip()
            else []
        )
        valid_start = (
            isinstance(start, int)
            and not isinstance(start, bool)
            and 1 <= start <= len(original_lines)
        )
        valid_range = (
            valid_start
            and isinstance(end, int)
            and not isinstance(end, bool)
            and start <= end <= len(original_lines)
        )

        if valid_range:
            source_lines = original_lines[start - 1 : end]
            if snippet_lines and [l.strip() for l in source_lines] != [
                l.strip() for l in snippet_lines
            ]:
                valid_range = False
        if not valid_range and valid_start and end is None:
            inferred_end = start + len(snippet_lines) - 1 if snippet_lines else start
            if inferred_end > len(original_lines):
                valid_range = False
            else:
                source_lines = original_lines[start - 1 : inferred_end]
                if snippet_lines and [l.strip() for l in source_lines] != [
                    l.strip() for l in snippet_lines
                ]:
                    valid_range = False
                else:
                    end = inferred_end
        if not valid_range:
            if not snippet_lines:
                continue
            matches = [
                index
                for index in range(len(original_lines) - len(snippet_lines) + 1)
                if original_lines[index : index + len(snippet_lines)] == snippet_lines
            ]
            if len(matches) != 1:
                stripped_target = [l.strip() for l in snippet_lines]
                matches = [
                    index
                    for index in range(len(original_lines) - len(snippet_lines) + 1)
                    if [l.strip() for l in original_lines[index : index + len(snippet_lines)]]
                    == stripped_target
                ]
            if len(matches) != 1:
                continue
            start = matches[0] + 1
            end = start + len(snippet_lines) - 1
            source_lines = original_lines[start - 1 : end]

        if (
            replacement_lines
            and replacement_lines[0].strip()
            and source_lines
            and not replacement_lines[0].startswith((" ", "\t"))
        ):
            leading_ws = source_lines[0][
                : len(source_lines[0]) - len(source_lines[0].lstrip(" \t"))
            ]
            if leading_ws:
                replacement_lines = [
                    f"{leading_ws}{line}"
                    if line.strip() and not line.startswith((" ", "\t"))
                    else line
                    for line in replacement_lines
                ]

        if source_lines == replacement_lines:
            continue
        if not isinstance(start, int) or not isinstance(end, int):
            continue
        patches.append((start, end, replacement_lines))

    if not patches:
        return None

    patches.sort(key=lambda patch: (patch[0], patch[1] - patch[0]))
    unique_patches: list[tuple[int, int, list[str]]] = []
    for patch in patches:
        if unique_patches and patch[0] <= unique_patches[-1][1]:
            # Skip overlapping/duplicate patches rather than discarding all valid fixes.
            continue
        unique_patches.append(patch)

    preview_lines: list[str] = []
    next_line = 1
    for start, end, replacement_lines in unique_patches:
        preview_lines.extend(original_lines[next_line - 1 : start - 1])
        preview_lines.extend(replacement_lines)
        next_line = end + 1
    preview_lines.extend(original_lines[next_line - 1 :])

    newline = "\r\n" if "\r\n" in normalized_code else "\n"
    preview = newline.join(preview_lines)
    if normalized_code.endswith(("\n", "\r")) and preview_lines:
        preview += newline
    if not preview.strip() or preview == normalized_code:
        return None
    return preview


def build_unified_diff(
    original_code: str, corrected_code: str, filename: str = "source"
) -> str:
    """Generate a standard unified diff between original and corrected source code."""
    if not original_code or not corrected_code:
        return ""
    if original_code.strip() == corrected_code.strip():
        return ""
    label = filename or "source"
    return "".join(
        difflib.unified_diff(
            original_code.splitlines(keepends=True),
            corrected_code.splitlines(keepends=True),
            fromfile=f"a/{label}",
            tofile=f"b/{label}",
            n=3,
        )
    )


def is_language_mismatch(code: str, expected_language: str) -> bool:
    """Return True when corrected code is confidently parsed as a different language."""
    if not code.strip():
        return False
    detection = detect_source_language(code, filename=None)
    if (
        detection.detected_language is not None
        and detection.detected_language != expected_language
        and expected_language not in detection.parser_candidates
    ):
        return True
    return False
