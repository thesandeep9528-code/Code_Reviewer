"""Shared helper for validating line numbers and extracting exact source snippets."""


def validate_and_extract_snippet(
    *,
    code: str,
    line_number: int | None,
    end_line_number: int | None = None,
) -> tuple[int | None, int | None, str | None]:
    """Validate 1-based line numbers against code and extract the exact snippet.

    Returns (validated_line, validated_end_line, original_snippet).
    Out-of-bounds line numbers are cleared to None rather than invented.
    """
    if line_number is None or line_number < 1:
        return None, None, None

    lines = code.splitlines()
    total_lines = len(lines)
    if line_number > total_lines:
        return None, None, None

    if end_line_number is None or end_line_number < line_number:
        resolved_end = line_number
    else:
        resolved_end = min(end_line_number, total_lines)

    snippet = "\n".join(lines[line_number - 1 : resolved_end])
    return line_number, resolved_end, snippet
