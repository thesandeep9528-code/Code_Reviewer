"""Repository-level code review orchestration using GitHubClient and HybridReviewService."""

import asyncio
import logging
from pathlib import PurePosixPath
import threading
import time

from app.core.config import Settings
from app.core.exceptions import (
    ConfigurationError,
    GitHubInvalidSelectionError,
    GitHubRepositoryNotFoundError,
    GitHubServiceError,
)
from app.core.languages import detect_language_from_path
from app.schemas.github_review import (
    FileReviewResult,
    GitHubCommitRequest,
    GitHubCommitResponse,
    GitHubFileInspection,
    GitHubFilesRequest,
    GitHubFilesResponse,
    GitHubInspectRequest,
    GitHubInspectResponse,
    GitHubReviewRequest,
    GitHubReviewResponse,
    ProblematicFileSummary,
    RepositoryInfo,
    SkippedFile,
    parse_github_repo_url,
)
from app.schemas.hybrid_review import HybridReviewRequest
from app.schemas.review import IssueSeverity
from app.services.github_client import GitHubClient
from app.services.hybrid_review_service import HybridReviewService
from app.services.language_detection import detect_source_language, suggest_filename

logger = logging.getLogger(__name__)

_IGNORED_DIR_NAMES = {
    ".git",
    "venv",
    ".venv",
    "env",
    ".env",
    "virtualenv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    "build",
    "dist",
    "eggs",
    ".eggs",
    "site-packages",
    "target",
    "out",
}

_GENERATED_FILE_SUFFIXES = (
    "_pb2.py",
    "_pb2_grpc.py",
    ".min.py",
)


class GitHubRepoCache:
    """Thread-safe TTL cache for GitHub repository metadata, file trees, and contents."""

    def __init__(self, ttl_seconds: float = 300.0, max_entries: int = 128) -> None:
        self._ttl_seconds = ttl_seconds
        self._max_entries = max_entries
        self._lock = threading.Lock()
        self._trees: dict[
            tuple[str, str, str],
            tuple[float, RepositoryInfo, list[dict[str, object]]],
        ] = {}
        self._files: dict[
            tuple[str, str, str, str, str],
            tuple[float, str],
        ] = {}

    def get_tree(
        self, base_url: str, owner: str, repo_name: str
    ) -> tuple[RepositoryInfo, list[dict[str, object]]] | None:
        key = (base_url.rstrip("/"), owner.lower(), repo_name.lower())
        now = time.monotonic()
        with self._lock:
            entry = self._trees.get(key)
            if entry is None:
                return None
            expires_at, repo_info, raw_tree = entry
            if now >= expires_at:
                self._trees.pop(key, None)
                return None
            return repo_info, raw_tree

    def set_tree(
        self,
        base_url: str,
        owner: str,
        repo_name: str,
        repo_info: RepositoryInfo,
        raw_tree: list[dict[str, object]],
    ) -> None:
        key = (base_url.rstrip("/"), owner.lower(), repo_name.lower())
        expires_at = time.monotonic() + self._ttl_seconds
        with self._lock:
            if len(self._trees) >= self._max_entries and key not in self._trees:
                oldest_key = next(iter(self._trees))
                self._trees.pop(oldest_key, None)
            self._trees[key] = (expires_at, repo_info, raw_tree)

    def get_file(
        self, base_url: str, owner: str, repo_name: str, branch: str, file_path: str
    ) -> str | None:
        key = (base_url.rstrip("/"), owner.lower(), repo_name.lower(), branch, file_path)
        now = time.monotonic()
        with self._lock:
            entry = self._files.get(key)
            if entry is None:
                return None
            expires_at, content = entry
            if now >= expires_at:
                self._files.pop(key, None)
                return None
            return content

    def set_file(
        self,
        base_url: str,
        owner: str,
        repo_name: str,
        branch: str,
        file_path: str,
        content: str,
    ) -> None:
        key = (base_url.rstrip("/"), owner.lower(), repo_name.lower(), branch, file_path)
        expires_at = time.monotonic() + self._ttl_seconds
        with self._lock:
            if len(self._files) >= self._max_entries * 4 and key not in self._files:
                oldest_key = next(iter(self._files))
                self._files.pop(oldest_key, None)
            self._files[key] = (expires_at, content)

    def invalidate_repo(self, base_url: str, owner: str, repo_name: str) -> None:
        normalized_base = base_url.rstrip("/")
        owner_l = owner.lower()
        repo_l = repo_name.lower()
        with self._lock:
            self._trees.pop((normalized_base, owner_l, repo_l), None)
            stale_file_keys = [
                k
                for k in self._files
                if k[0] == normalized_base and k[1] == owner_l and k[2] == repo_l
            ]
            for k in stale_file_keys:
                self._files.pop(k, None)

    def clear(self) -> None:
        with self._lock:
            self._trees.clear()
            self._files.clear()


_DEFAULT_REPO_CACHE = GitHubRepoCache()


def clear_github_repo_cache() -> None:
    """Clear the shared GitHub repository metadata and file listing cache."""
    _DEFAULT_REPO_CACHE.clear()


class GitHubReviewService:
    """Orchestrates public GitHub repository inspection and file-level hybrid reviews."""

    def __init__(
        self,
        settings: Settings,
        github_client: GitHubClient,
        hybrid_review_service: HybridReviewService,
        repo_cache: GitHubRepoCache | None = None,
    ) -> None:
        self._settings = settings
        self._github_client = github_client
        self._hybrid_review_service = hybrid_review_service
        self._repo_cache = repo_cache or _DEFAULT_REPO_CACHE

    async def _get_repo_info_and_tree(
        self, owner: str, repo_name: str
    ) -> tuple[RepositoryInfo, list[dict[str, object]]]:
        """Return cached repository metadata and file tree, fetching from GitHub on miss."""
        cached = self._repo_cache.get_tree(
            self._settings.github_api_base_url, owner, repo_name
        )
        if cached is not None:
            return cached

        repo_info = await self._github_client.fetch_repository_info(owner, repo_name)
        raw_tree = await self._github_client.fetch_file_tree(
            owner, repo_name, repo_info.default_branch
        )
        self._repo_cache.set_tree(
            self._settings.github_api_base_url, owner, repo_name, repo_info, raw_tree
        )
        return repo_info, raw_tree

    async def _get_file_content(
        self, owner: str, repo_name: str, branch: str, file_path: str
    ) -> str:
        """Return cached file content or fetch it from GitHub on cache miss."""
        cached = self._repo_cache.get_file(
            self._settings.github_api_base_url, owner, repo_name, branch, file_path
        )
        if cached is not None:
            return cached

        content = await self._github_client.fetch_file_content(
            owner, repo_name, branch, file_path
        )
        self._repo_cache.set_file(
            self._settings.github_api_base_url,
            owner,
            repo_name,
            branch,
            file_path,
            content,
        )
        return content

    async def list_repository_files(
        self, request: GitHubFilesRequest
    ) -> GitHubFilesResponse:
        """Fetch repository metadata and return filtered supported source files."""
        owner, repo_name = parse_github_repo_url(request.repo_url)
        repo_info, raw_tree = await self._get_repo_info_and_tree(owner, repo_name)
        supported_entries, _ = self._filter_tree(raw_tree)
        supported_paths = [path for path, _ in supported_entries]
        return GitHubFilesResponse(
            repository=repo_info,
            total_supported_files=len(supported_paths),
            supported_files=supported_paths,
            max_selectable_files=self._settings.github_max_files,
        )

    async def inspect_repository_files(
        self, request: GitHubInspectRequest
    ) -> GitHubInspectResponse:
        """Fetch selected GitHub sources and inspect their language before review."""
        owner, repo_name = parse_github_repo_url(request.repo_url)
        repo_info, raw_tree = await self._get_repo_info_and_tree(owner, repo_name)
        supported_entries, skipped_files = self._filter_tree(raw_tree)
        supported_paths = [path for path, _ in supported_entries]
        selected_paths = self._select_files(
            supported_paths=supported_paths,
            selected_files=request.selected_files,
            skipped_files=skipped_files,
        )
        semaphore = asyncio.Semaphore(6)

        async def inspect_file(file_path: str) -> GitHubFileInspection:
            async with semaphore:
                content = await self._get_file_content(
                    owner, repo_name, repo_info.default_branch, file_path
                )
            if not content.strip():
                raise GitHubInvalidSelectionError(
                    f"Selected file '{file_path}' is empty and cannot be reviewed."
                )
            if len(content) > self._settings.max_code_length:
                raise GitHubInvalidSelectionError(
                    f"Selected file '{file_path}' exceeds max_code_length "
                    f"({self._settings.max_code_length})."
                )

            detection = detect_source_language(content, file_path)
            suggested_language = (
                detection.detected_language or detection.extension_language
            )
            basename = PurePosixPath(file_path).name
            suggested_name = (
                suggest_filename(basename, suggested_language)
                if suggested_language
                else basename
            )
            return GitHubFileInspection(
                file_path=file_path,
                extension_language=detection.extension_language,
                detected_language=detection.detected_language,
                parser_candidates=list(detection.parser_candidates),
                syntax_valid=detection.syntax_valid,
                syntax_error_line=detection.syntax_error_line,
                suggested_filename=suggested_name,
            )

        inspections = await asyncio.gather(
            *(inspect_file(path) for path in selected_paths)
        )
        return GitHubInspectResponse(repository=repo_info, files=inspections)

    async def commit_file_fix(
        self, request: GitHubCommitRequest
    ) -> GitHubCommitResponse:
        """Commit and push corrected file content back to the GitHub repository."""
        token = (request.github_token or self._settings.github_token or "").strip()
        if not token:
            raise ConfigurationError(
                "A GitHub Personal Access Token (GITHUB_TOKEN) with repo write "
                "permission is required to commit and push changes."
            )

        owner, repo_name = parse_github_repo_url(request.repo_url)
        commit_sha, commit_url = await self._github_client.update_file_content(
            owner=owner,
            repo=repo_name,
            branch=request.branch,
            file_path=request.file_path,
            updated_content=request.updated_content,
            commit_message=request.commit_message,
            token=token,
        )
        self._repo_cache.invalidate_repo(
            self._settings.github_api_base_url, owner, repo_name
        )
        return GitHubCommitResponse(
            file_path=request.file_path,
            branch=request.branch,
            commit_sha=commit_sha,
            commit_url=commit_url,
            message=f"Committed '{request.file_path}' to branch '{request.branch}'.",
        )

    async def review_repository(
        self, request: GitHubReviewRequest
    ) -> GitHubReviewResponse:
        """Fetch repository tree, filter supported files, and review selections."""
        owner, repo_name = parse_github_repo_url(request.repo_url)
        repo_info, raw_tree = await self._get_repo_info_and_tree(owner, repo_name)

        supported_entries, skipped_files = self._filter_tree(raw_tree)
        supported_paths = [path for path, _ in supported_entries]
        size_by_path = dict(supported_entries)

        files_to_review = self._select_files(
            supported_paths=supported_paths,
            selected_files=request.selected_files,
            skipped_files=skipped_files,
        )

        semaphore = asyncio.Semaphore(6)

        async def _fetch_single_file(file_path: str) -> tuple[str, str | None]:
            async with semaphore:
                try:
                    return file_path, await self._get_file_content(
                        owner, repo_name, repo_info.default_branch, file_path
                    )
                except (GitHubRepositoryNotFoundError, GitHubServiceError) as exc:
                    logger.warning(
                        "Skipping inaccessible file %s: %s", file_path, exc.message
                    )
                    skipped_files.append(
                        SkippedFile(file_path=file_path, reason=exc.message)
                    )
                    return file_path, None

        fetched_files = await asyncio.gather(
            *(_fetch_single_file(path) for path in files_to_review)
        )
        review_inputs: list[tuple[str, str, str, str]] = []
        for file_path, content in fetched_files:
            if content is None:
                continue
            if not content.strip():
                skipped_files.append(
                    SkippedFile(file_path=file_path, reason="Empty source file.")
                )
                continue
            if len(content) > self._settings.max_code_length:
                skipped_files.append(
                    SkippedFile(
                        file_path=file_path,
                        reason=f"File character length exceeds max_code_length ({self._settings.max_code_length}).",
                    )
                )
                continue

            detection = detect_source_language(content, file_path)
            requested_language = request.review_languages.get(file_path)
            if (
                requested_language
                and detection.detected_language
                and requested_language != detection.detected_language
            ):
                raise GitHubInvalidSelectionError(
                    f"Language selection for '{file_path}' is "
                    f"{requested_language}, but its contents parse as "
                    f"{detection.detected_language}. Resolve the mismatch before review."
                )
            language = (
                requested_language
                or detection.detected_language
                or detection.extension_language
            )
            if language is None:
                skipped_files.append(
                    SkippedFile(
                        file_path=file_path,
                        reason="Could not determine a supported programming language.",
                    )
                )
                continue
            review_filename = request.renamed_files.get(file_path, file_path)
            if (
                file_path in request.renamed_files
                and detect_language_from_path(review_filename) != language
            ):
                raise GitHubInvalidSelectionError(
                    f"Review filename '{review_filename}' must use the extension "
                    f"for the selected {language} language."
                )
            review_inputs.append(
                (file_path, content, language, review_filename)
            )

        review_semaphore = asyncio.Semaphore(3)

        async def _review_single_file(
            file_path: str, content: str, language: str, review_filename: str
        ) -> FileReviewResult:
            async with review_semaphore:
                review = await self._hybrid_review_service.review_code(
                    HybridReviewRequest(
                        code=content,
                        language=language,
                        filename=review_filename,
                    )
                )
                return FileReviewResult(
                    file_path=file_path,
                    review_filename=review_filename,
                    review_language=language,
                    size_bytes=size_by_path.get(
                        file_path, len(content.encode("utf-8"))
                    ),
                    review=review,
                )

        gathered = await asyncio.gather(
            *(
                _review_single_file(path, content, language, review_filename)
                for path, content, language, review_filename in review_inputs
            )
        )
        file_results: list[FileReviewResult] = [
            item for item in gathered if item is not None
        ]

        return self._build_repository_report(
            repo_info=repo_info,
            supported_paths=supported_paths,
            file_results=file_results,
            skipped_files=skipped_files,
        )

    def _filter_tree(
        self, raw_tree: list[dict[str, object]]
    ) -> tuple[list[tuple[str, int]], list[SkippedFile]]:
        """Identify supported source files while ignoring caches, binaries, and generated files."""
        supported: list[tuple[str, int]] = []
        skipped: list[SkippedFile] = []

        for entry in raw_tree:
            if entry.get("type") != "blob":
                continue
            path = entry.get("path")
            if not isinstance(path, str) or not path:
                continue

            posix_path = PurePosixPath(path)
            if self._is_ignored_directory(posix_path):
                continue

            if detect_language_from_path(path) is None:
                continue

            if path.endswith(_GENERATED_FILE_SUFFIXES):
                skipped.append(
                    SkippedFile(file_path=path, reason="Generated Python file ignored.")
                )
                continue

            raw_size = entry.get("size")
            size_bytes = raw_size if isinstance(raw_size, int) and raw_size >= 0 else 0
            if size_bytes > self._settings.github_max_file_size_bytes:
                skipped.append(
                    SkippedFile(
                        file_path=path,
                        reason=(
                            f"File size ({size_bytes} bytes) exceeds limit "
                            f"({self._settings.github_max_file_size_bytes} bytes)."
                        ),
                    )
                )
                continue

            supported.append((path, size_bytes))

        supported.sort(key=lambda item: item[0])
        return supported, skipped

    def _select_files(
        self,
        *,
        supported_paths: list[str],
        selected_files: list[str] | None,
        skipped_files: list[SkippedFile],
    ) -> list[str]:
        """Validate user-selected files or select up to github_max_files automatically."""
        supported_set = set(supported_paths)

        if selected_files is not None:
            deduped = list(dict.fromkeys(selected_files))
            if len(deduped) > self._settings.github_max_files:
                raise GitHubInvalidSelectionError(
                    f"Selected {len(deduped)} files, exceeding maximum limit of "
                    f"{self._settings.github_max_files} files."
                )
            invalid = [path for path in deduped if path not in supported_set]
            if invalid:
                raise GitHubInvalidSelectionError(
                    f"Unsupported or missing source file(s) in selection: {', '.join(invalid)}"
                )
            return deduped

        if len(supported_paths) > self._settings.github_max_files:
            for extra_path in supported_paths[self._settings.github_max_files :]:
                skipped_files.append(
                    SkippedFile(
                        file_path=extra_path,
                        reason=f"Skipped due to github_max_files limit ({self._settings.github_max_files}).",
                    )
                )
        return supported_paths[: self._settings.github_max_files]

    @staticmethod
    def _is_ignored_directory(path: PurePosixPath) -> bool:
        for part in path.parts[:-1]:
            if part in _IGNORED_DIR_NAMES or part.endswith(".egg-info"):
                return True
        return False

    @staticmethod
    def _build_repository_report(
        *,
        repo_info: object,
        supported_paths: list[str],
        file_results: list[FileReviewResult],
        skipped_files: list[SkippedFile],
    ) -> GitHubReviewResponse:
        severity_distribution: dict[str, int] = {
            IssueSeverity.CRITICAL.value: 0,
            IssueSeverity.HIGH.value: 0,
            IssueSeverity.MEDIUM.value: 0,
            IssueSeverity.LOW.value: 0,
        }
        total_findings = 0
        problematic: list[ProblematicFileSummary] = []

        for result in file_results:
            total_findings += result.review.total_findings
            high_or_critical = 0
            for finding in result.review.findings:
                sev_key = finding.severity.value
                severity_distribution[sev_key] = severity_distribution.get(sev_key, 0) + 1
                if finding.severity in {IssueSeverity.CRITICAL, IssueSeverity.HIGH}:
                    high_or_critical += 1
            problematic.append(
                ProblematicFileSummary(
                    file_path=result.file_path,
                    quality_score=result.review.quality_score,
                    total_findings=result.review.total_findings,
                    high_or_critical_findings=high_or_critical,
                )
            )

        problematic.sort(
            key=lambda item: (
                item.quality_score,
                -item.high_or_critical_findings,
                -item.total_findings,
                item.file_path,
            )
        )

        if file_results:
            overall_score = round(
                sum(r.review.quality_score for r in file_results) / len(file_results)
            )
        else:
            overall_score = 100

        summary = (
            f"Analyzed {len(file_results)} of {len(supported_paths)} supported source file(s) "
            f"in {repo_info.full_name} (branch '{repo_info.default_branch}'). "
            f"Detected {total_findings} total finding(s) with an overall quality score of {overall_score}/100."
        )

        return GitHubReviewResponse(
            repository=repo_info,
            total_supported_files=len(supported_paths),
            supported_files=supported_paths,
            files_analyzed=len(file_results),
            skipped_files=skipped_files,
            total_findings=total_findings,
            severity_distribution=severity_distribution,
            most_problematic_files=problematic,
            file_results=file_results,
            overall_quality_score=overall_score,
            repository_summary=summary,
        )
