"""Schemas for Phase 4 public GitHub repository code review."""

import re
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator

from app.core.languages import normalize_language
from app.schemas.hybrid_review import HybridReviewResponse

_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def parse_github_repo_url(url: str) -> tuple[str, str]:
    """Validate and extract (owner, repo) from a public GitHub HTTPS URL."""
    cleaned = url.strip()
    if not cleaned:
        raise ValueError("GitHub repository URL must not be empty.")

    parsed = urlparse(cleaned)
    if parsed.scheme != "https" or parsed.netloc.lower() != "github.com":
        raise ValueError(
            "Only HTTPS GitHub repository URLs (https://github.com/owner/repo) are supported."
        )

    parts = [p for p in parsed.path.strip("/").split("/") if p]
    if len(parts) != 2:
        raise ValueError(
            "Invalid GitHub repository URL format. Expected https://github.com/owner/repo."
        )

    owner, repo = parts[0], parts[1]
    if repo.endswith(".git"):
        repo = repo[:-4]

    if not owner or not repo or not _SEGMENT_RE.match(owner) or not _SEGMENT_RE.match(repo):
        raise ValueError("Invalid GitHub owner or repository name.")

    return owner, repo


class GitHubFilesRequest(BaseModel):
    """Input payload for listing supported source files in a public GitHub repo."""

    repo_url: str = Field(
        ...,
        description="Public GitHub repository URL (https://github.com/owner/repo).",
    )

    @field_validator("repo_url")
    @classmethod
    def validate_repo_url(cls, value: str) -> str:
        """Validate GitHub repository URL format."""
        parse_github_repo_url(value)
        return value.strip()


class RepositoryInfo(BaseModel):
    """Metadata about the analyzed GitHub repository."""

    owner: str
    name: str
    full_name: str
    html_url: str
    default_branch: str
    description: str | None = None
    private: bool = False


class GitHubFilesResponse(BaseModel):
    """Supported source files discovered in a public GitHub repository."""

    repository: RepositoryInfo
    total_supported_files: int = Field(ge=0)
    supported_files: list[str] = Field(default_factory=list)
    max_selectable_files: int = Field(ge=1)


class GitHubReviewRequest(BaseModel):
    """Input payload for reviewing a public GitHub repository."""

    repo_url: str = Field(
        ...,
        description="Public GitHub repository URL (https://github.com/owner/repo).",
    )
    selected_files: list[str] | None = Field(
        default=None,
        description="Optional list of relative supported-language file paths to review.",
    )
    review_languages: dict[str, str] = Field(default_factory=dict)
    renamed_files: dict[str, str] = Field(default_factory=dict)

    @field_validator("repo_url")
    @classmethod
    def validate_repo_url(cls, value: str) -> str:
        """Validate GitHub repository URL format."""
        parse_github_repo_url(value)
        return value.strip()

    @field_validator("selected_files")
    @classmethod
    def validate_selected_files(cls, value: list[str] | None) -> list[str] | None:
        """Normalize and validate non-empty relative file paths when provided."""
        if value is None:
            return None
        cleaned: list[str] = []
        for item in value:
            path = item.strip().lstrip("/")
            if not path:
                raise ValueError("Selected file paths must not be empty.")
            cleaned.append(path)
        if not cleaned:
            raise ValueError("selected_files must contain at least one file path when provided.")
        return cleaned


    @field_validator("review_languages")
    @classmethod
    def normalize_review_languages(cls, value: dict[str, str]) -> dict[str, str]:
        """Normalize per-file language selections."""
        return {path.strip(): normalize_language(language) for path, language in value.items()}

    @field_validator("renamed_files")
    @classmethod
    def validate_renamed_files(cls, value: dict[str, str]) -> dict[str, str]:
        """Accept only simple new basenames, never GitHub paths or traversal."""
        cleaned: dict[str, str] = {}
        for path, filename in value.items():
            name = filename.strip()
            if (
                not path.strip()
                or not name
                or name in {".", ".."}
                or "/" in name
                or "\\" in name
                or any(ord(char) < 32 for char in name)
            ):
                raise ValueError("Renamed file values must be safe base filenames.")
            cleaned[path.strip()] = name
        return cleaned


class GitHubInspectRequest(GitHubReviewRequest):
    """Request content-level language inspection for selected repository files."""

    selected_files: list[str] = Field(..., min_length=1)


class GitHubFileInspection(BaseModel):
    """Content and extension language evidence for a GitHub file."""

    file_path: str
    extension_language: str | None = None
    detected_language: str | None = None
    parser_candidates: list[str] = Field(default_factory=list)
    syntax_valid: bool | None = None
    syntax_error_line: int | None = None
    suggested_filename: str


class GitHubInspectResponse(BaseModel):
    """Parser-based language inspection results for selected GitHub files."""

    repository: RepositoryInfo
    files: list[GitHubFileInspection] = Field(default_factory=list)


class SkippedFile(BaseModel):
    """Represents a file skipped due to size, binary content, or fetch failure."""

    file_path: str
    reason: str


class FileReviewResult(BaseModel):
    """Consolidated hybrid review result for a single repository file."""

    file_path: str
    review_filename: str | None = None
    review_language: str | None = None
    size_bytes: int = Field(ge=0)
    review: HybridReviewResponse


class ProblematicFileSummary(BaseModel):
    """Summary entry for ranking the most problematic files in the repository."""

    file_path: str
    quality_score: int = Field(ge=0, le=100)
    total_findings: int = Field(ge=0)
    high_or_critical_findings: int = Field(ge=0)


class GitHubReviewResponse(BaseModel):
    """Repository-level consolidated code review report."""

    repository: RepositoryInfo
    total_supported_files: int = Field(ge=0)
    supported_files: list[str] = Field(default_factory=list)
    files_analyzed: int = Field(ge=0)
    skipped_files: list[SkippedFile] = Field(default_factory=list)
    total_findings: int = Field(ge=0)
    severity_distribution: dict[str, int] = Field(default_factory=dict)
    most_problematic_files: list[ProblematicFileSummary] = Field(
        default_factory=list
    )
    file_results: list[FileReviewResult] = Field(default_factory=list)
    overall_quality_score: int = Field(ge=0, le=100)
    repository_summary: str


class GitHubCommitRequest(BaseModel):
    """Payload for committing and pushing corrected code to a GitHub repository."""

    repo_url: str = Field(..., description="Target GitHub repository HTTPS URL.")
    file_path: str = Field(..., min_length=1, description="Relative path in repository.")
    branch: str = Field(..., min_length=1, description="Target branch name.")
    commit_message: str = Field(
        ..., min_length=1, max_length=255, description="Git commit message."
    )
    updated_content: str = Field(
        ..., min_length=1, description="Corrected source code to commit."
    )
    github_token: str | None = Field(
        default=None,
        description="Optional GitHub PAT (falls back to GITHUB_TOKEN env var).",
    )

    @field_validator("repo_url")
    @classmethod
    def validate_repo_url(cls, value: str) -> str:
        """Validate GitHub repository URL format."""
        parse_github_repo_url(value)
        return value.strip()

    @field_validator("file_path")
    @classmethod
    def sanitize_file_path(cls, value: str) -> str:
        """Normalize relative repository file path."""
        cleaned = value.strip().lstrip("/")
        if not cleaned or ".." in cleaned.split("/"):
            raise ValueError("Invalid repository file path.")
        return cleaned

    @field_validator("branch", "commit_message")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        """Ensure branch and commit message are not blank."""
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field must not be blank.")
        return stripped


class GitHubCommitResponse(BaseModel):
    """Result returned after committing and pushing a file update to GitHub."""

    file_path: str
    branch: str
    commit_sha: str
    commit_url: str
    message: str
