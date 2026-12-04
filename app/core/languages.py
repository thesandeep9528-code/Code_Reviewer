"""Supported programming language registry and normalization helpers."""

from dataclasses import dataclass
from pathlib import PurePosixPath


@dataclass(frozen=True)
class LanguageSpec:
    """Metadata and file-extension mapping for a supported language."""

    key: str
    display_name: str
    extensions: tuple[str, ...]
    pygments_lexer: str


SUPPORTED_LANGUAGES: dict[str, LanguageSpec] = {
    "python": LanguageSpec("python", "Python", (".py",), "python"),
    "javascript": LanguageSpec(
        "javascript", "JavaScript", (".js", ".jsx", ".mjs", ".cjs"), "javascript"
    ),
    "typescript": LanguageSpec(
        "typescript", "TypeScript", (".ts", ".tsx"), "typescript"
    ),
    "java": LanguageSpec("java", "Java", (".java",), "java"),
    "cpp": LanguageSpec("cpp", "C++", (".cpp", ".cc", ".cxx", ".hpp", ".h"), "cpp"),
    "c": LanguageSpec("c", "C", (".c",), "c"),
    "go": LanguageSpec("go", "Go", (".go",), "go"),
    "rust": LanguageSpec("rust", "Rust", (".rs",), "rust"),
}

_ALIASES: dict[str, str] = {
    "py": "python",
    "js": "javascript",
    "ts": "typescript",
    "c++": "cpp",
    "golang": "go",
    "rs": "rust",
}

_EXT_TO_LANGUAGE: dict[str, str] = {
    ext: spec.key
    for spec in SUPPORTED_LANGUAGES.values()
    for ext in spec.extensions
}


def normalize_language(value: str) -> str:
    """Normalize language name/alias and validate it is supported."""
    cleaned = value.strip().lower()
    if not cleaned:
        raise ValueError("Language must not be empty.")
    canonical = _ALIASES.get(cleaned, cleaned)
    if canonical not in SUPPORTED_LANGUAGES:
        supported_list = ", ".join(SUPPORTED_LANGUAGES.keys())
        raise ValueError(
            f"Unsupported language '{value}'. Supported languages: {supported_list}."
        )
    return canonical


def detect_language_from_path(file_path: str) -> str | None:
    """Return canonical language key for a file path, or None if unsupported."""
    suffix = PurePosixPath(file_path).suffix.lower()
    return _EXT_TO_LANGUAGE.get(suffix)
