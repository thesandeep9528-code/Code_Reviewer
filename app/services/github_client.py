"""GitHub REST API client for fetching public repository metadata and files."""

import base64
import logging
from urllib.parse import quote

import httpx

from app.core.config import Settings
from app.core.exceptions import (
    GitHubRateLimitError,
    GitHubRepositoryNotFoundError,
    GitHubServiceError,
)
from app.schemas.github_review import RepositoryInfo

logger = logging.getLogger(__name__)


class GitHubClient:
    """Async client for public GitHub REST API v3 endpoints."""

    def __init__(
        self,
        settings: Settings,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings
        self._http_client = http_client

    async def fetch_repository_info(
        self, owner: str, repo: str
    ) -> RepositoryInfo:
        """Fetch public repository metadata including default branch."""
        url = f"{self._settings.github_api_base_url.rstrip('/')}/repos/{owner}/{repo}"
        data = await self._get_json(url, context=f"repository {owner}/{repo}")

        if data.get("private") is True:
            raise GitHubServiceError(
                "Private repositories are not supported in Phase 4."
            )

        return RepositoryInfo(
            owner=owner,
            name=str(data.get("name") or repo),
            full_name=str(data.get("full_name") or f"{owner}/{repo}"),
            html_url=str(data.get("html_url") or f"https://github.com/{owner}/{repo}"),
            default_branch=str(data.get("default_branch") or "main"),
            description=data.get("description"),
            private=False,
        )

    async def fetch_file_tree(
        self, owner: str, repo: str, branch: str
    ) -> list[dict[str, object]]:
        """Fetch recursive git tree metadata without downloading repository archives."""
        encoded_branch = quote(branch, safe="")
        url = (
            f"{self._settings.github_api_base_url.rstrip('/')}"
            f"/repos/{owner}/{repo}/git/trees/{encoded_branch}?recursive=1"
        )
        data = await self._get_json(url, context=f"file tree for {owner}/{repo}")
        tree = data.get("tree")
        if not isinstance(tree, list):
            raise GitHubServiceError("GitHub tree response did not contain a file list.")
        return [item for item in tree if isinstance(item, dict)]

    async def fetch_file_content(
        self, owner: str, repo: str, branch: str, file_path: str
    ) -> str:
        """Fetch and decode a single UTF-8 source file from the repository."""
        encoded_path = quote(file_path, safe="/")
        encoded_branch = quote(branch, safe="")
        url = (
            f"{self._settings.github_api_base_url.rstrip('/')}"
            f"/repos/{owner}/{repo}/contents/{encoded_path}?ref={encoded_branch}"
        )
        data = await self._get_json(url, context=f"file {file_path}")

        if data.get("type") not in {None, "file"}:
            raise GitHubServiceError(f"Path '{file_path}' is not a regular file.")

        encoding = data.get("encoding")
        raw_content = data.get("content")
        if not isinstance(raw_content, str):
            raise GitHubServiceError(f"File '{file_path}' has no readable content.")

        if encoding == "base64":
            try:
                raw_bytes = base64.b64decode(raw_content, validate=False)
            except Exception as exc:
                raise GitHubServiceError(
                    f"Failed to decode base64 content for '{file_path}'."
                ) from exc
            if b"\x00" in raw_bytes:
                raise GitHubServiceError(f"File '{file_path}' appears to be binary.")
            try:
                return raw_bytes.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise GitHubServiceError(
                    f"File '{file_path}' is not valid UTF-8 text."
                ) from exc

        if "\x00" in raw_content:
            raise GitHubServiceError(f"File '{file_path}' appears to be binary.")
        return raw_content

    async def _get_json(self, url: str, *, context: str) -> dict[str, object]:
        """Execute a GET request against GitHub API with consistent error mapping."""
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "CodeReviewer-AI",
        }
        try:
            if self._http_client is not None:
                response = await self._http_client.get(url, headers=headers)
            else:
                async with httpx.AsyncClient(
                    timeout=self._settings.github_timeout_seconds
                ) as client:
                    response = await client.get(url, headers=headers)
        except httpx.TimeoutException as exc:
            logger.warning("GitHub API request timed out (%s): %s", context, exc)
            raise GitHubServiceError(
                f"GitHub API timed out while fetching {context}."
            ) from exc
        except httpx.HTTPError as exc:
            logger.warning("GitHub API network error (%s): %s", context, exc)
            raise GitHubServiceError(
                f"Failed to communicate with GitHub while fetching {context}."
            ) from exc

        self._check_response_errors(response, context=context)

        try:
            payload = response.json()
        except ValueError as exc:
            raise GitHubServiceError(
                f"GitHub API returned invalid JSON for {context}."
            ) from exc

        if not isinstance(payload, dict):
            raise GitHubServiceError(
                f"Unexpected GitHub API response format for {context}."
            )
        return payload

    @staticmethod
    def _check_response_errors(response: httpx.Response, *, context: str) -> None:
        if response.status_code == 404:
            raise GitHubRepositoryNotFoundError(
                f"GitHub resource not found ({context}). Ensure the repository is public."
            )

        remaining = response.headers.get("X-RateLimit-Remaining")
        if response.status_code == 429 or (
            response.status_code == 403
            and (remaining == "0" or "rate limit" in response.text.lower())
        ):
            raise GitHubRateLimitError(
                "GitHub API rate limit exceeded. Please try again later."
            )

        if response.status_code == 403:
            raise GitHubServiceError(
                f"Access denied by GitHub while fetching {context}."
            )

        if response.status_code >= 400:
            raise GitHubServiceError(
                f"GitHub API returned HTTP {response.status_code} for {context}."
            )
