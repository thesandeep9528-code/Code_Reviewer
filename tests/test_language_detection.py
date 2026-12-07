"""Tests for language selection, filename suggestions, and parser validation."""

from app.core.languages import SUPPORTED_LANGUAGES
from app.services.language_detection import (
    detect_source_language,
    parse_source,
    suggest_filename,
)


def test_source_language_detection_covers_all_registered_languages(
    multiline_language_review_cases: dict[str, tuple[str, int, str, str]],
) -> None:
    """Supported source samples are identified using their parser and extension."""
    for language, (code, _, _, _) in multiline_language_review_cases.items():
        extension = SUPPORTED_LANGUAGES[language].extensions[0]
        result = detect_source_language(code, f"sample{extension}")

        assert result.detected_language == language
        assert result.extension_language == language
        assert result.syntax_valid is True
        assert language in result.parser_candidates


def test_content_detection_catches_a_mislabeled_extension() -> None:
    """A parser-confirmed language can override a wrong source-file extension."""
    result = detect_source_language(
        "function render() { return 1; }\n",
        "main.py",
    )

    assert result.detected_language == "javascript"
    assert result.extension_language == "python"


def test_language_markers_detect_mislabeled_code_with_syntax_errors() -> None:
    """Language evidence remains useful when the source does not parse."""
    result = detect_source_language(
        "function render() {\n  return ;\n",
        "main.py",
    )

    assert result.detected_language == "javascript"
    assert result.syntax_valid is False
    assert result.syntax_error_line is not None


def test_language_specific_parser_reports_syntax_error_line() -> None:
    """Tree-sitter reports a concrete error location without executing source."""
    syntax_valid, error_line = parse_source(
        "function render() {\n  return ;\n",
        "javascript",
    )

    assert syntax_valid is False
    assert error_line is not None
    assert error_line >= 1


def test_suggested_filename_uses_language_extension() -> None:
    """Changing language suggests a matching extension and preserves directories."""
    assert suggest_filename("src/main.py", "javascript") == "src/main.js"
    assert suggest_filename("main", "rust") == "main.rs"
