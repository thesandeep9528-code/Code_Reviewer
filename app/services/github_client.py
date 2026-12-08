"""GitHub REST API client for fetching public repository metadata and files."""

import asyncio
import base64
from datetime import datetime, timezone
import logging
import time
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

    async def update_file_content(
        self,
        *,
        owner: str,
        repo: str,
        branch: str,
        file_path: str,
        updated_content: str,
        commit_message: str,
        token: str,
    ) -> tuple[str, str]:
        """Commit and push updated file content via GitHub Contents API.

        Returns (commit_sha, commit_url). Never logs the token.
        """
        encoded_path = quote(file_path, safe="/")
        encoded_branch = quote(branch, safe="")
        base = self._settings.github_api_base_url.rstrip("/")
        get_url = f"{base}/repos/{owner}/{repo}/contents/{encoded_path}?ref={encoded_branch}"
        put_url = f"{base}/repos/{owner}/{repo}/contents/{encoded_path}"

        auth_headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "CodeReviewer-AI",
            "Authorization": f"Bearer {token}",
        }

        current = await self._request_json(
            "GET", get_url, headers=auth_headers, context=f"file {file_path}"
        )
        file_sha = current.get("sha")
        if not isinstance(file_sha, str) or not file_sha:
            raise GitHubServiceError(
                f"Could not resolve current blob SHA for '{file_path}'."
            )

        encoded_content = base64.b64encode(
            updated_content.encode("utf-8")
        ).decode("ascii")
        payload = {
            "message": commit_message,
            "content": encoded_content,
            "sha": file_sha,
            "branch": branch,
        }
        result = await self._request_json(
            "PUT",
            put_url,
            headers=auth_headers,
            json_body=payload,
            context=f"commit {file_path}",
        )
        commit_obj = result.get("commit")
        if not isinstance(commit_obj, dict):
            raise GitHubServiceError("GitHub did not return commit metadata.")
        commit_sha = str(commit_obj.get("sha") or "")
        commit_url = str(
            commit_obj.get("html_url")
            or f"https://github.com/{owner}/{repo}/commit/{commit_sha}"
        )
        return commit_sha, commit_url

    async def _get_json(self, url: str, *, context: str) -> dict[str, object]:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "CodeReviewer-AI",
        }
        token = (self._settings.github_token or "").strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return await self._request_json("GET", url, headers=headers, context=context)

    async def _request_json(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        context: str,
        json_body: dict[str, object] | None = None,
    ) -> dict[str, object]:
        """Execute an HTTP request against GitHub API with retry and error mapping."""
        max_attempts = 3 if method == "GET" else 1
        response: httpx.Response | None = None

        for attempt in range(1, max_attempts + 1):
            try:
                if self._http_client is not None:
                    response = await self._http_client.request(
                        method, url, headers=headers, json=json_body
                    )
                else:
                    async with httpx.AsyncClient(
                        timeout=self._settings.github_timeout_seconds
                    ) as client:
                        response = await client.request(
                            method, url, headers=headers, json=json_body
                        )
                if (
                    response.status_code == 429
                    and method == "GET"
                    and attempt < max_attempts
                ):
                    retry_after = self._parse_retry_after_seconds(
                        response.headers.get("Retry-After")
                    )
                    if retry_after is not None and 0 < retry_after <= 2:
                        logger.warning(
                            "GitHub API returned 429 (%s); retrying after %ds.",
                            context,
                            retry_after,
                        )
                        await asyncio.sleep(retry_after)
                        continue
                break
            except httpx.TimeoutException as exc:
                logger.warning(
                    "GitHub API request timed out (%s, attempt %d/%d): %s",
                    context,
                    attempt,
                    max_attempts,
                    exc,
                )
                if attempt == max_attempts:
                    raise GitHubServiceError(
                        f"GitHub API timed out while fetching {context}."
                    ) from exc
            except httpx.HTTPError as exc:
                logger.warning(
                    "GitHub API network error (%s, attempt %d/%d): %s",
                    context,
                    attempt,
                    max_attempts,
                    exc,
                )
                if attempt == max_attempts:
                    raise GitHubServiceError(
                        f"Failed to communicate with GitHub while fetching {context}."
                    ) from exc
            await asyncio.sleep(0.5 * attempt)

        assert response is not None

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
    def _parse_retry_after_seconds(raw_value: str | None) -> int | None:
        """Parse an integer Retry-After header value into non-negative seconds."""
        if not raw_value:
            return None
        text = raw_value.strip()
        if text.isdigit():
            return max(0, int(text))
        return None

    @classmethod
    def _format_rate_limit_message(cls, response: httpx.Response) -> str:
        """Build a clear, token-safe rate limit message from GitHub response headers."""
        parts = ["GitHub API rate limit exceeded."]

        retry_after = cls._parse_retry_after_seconds(response.headers.get("Retry-After"))
        reset_raw = (response.headers.get("X-RateLimit-Reset") or "").strip()

        if retry_after is not None:
            parts.append(f"Retry after {retry_after} second(s).")
        elif reset_raw:
            try:
                reset_ts = int(float(reset_raw))
                wait_seconds = max(0, int(reset_ts - time.time()))
                reset_utc = datetime.fromtimestamp(
                    reset_ts, tz=timezone.utc
                ).strftime("%Y-%m-%d %H:%M:%S UTC")
                parts.append(
                    f"Rate limit resets at {reset_utc} (in ~{wait_seconds} second(s))."
                )
            except (ValueError, OverflowError, OSError):
                pass

        parts.append(
            "Configure a valid GITHUB_TOKEN environment variable to increase your GitHub API rate limit."
        )
        return " ".join(parts)

    @classmethod
    def _check_response_errors(cls, response: httpx.Response, *, context: str) -> None:
        if response.status_code == 404:
            raise GitHubRepositoryNotFoundError(
                f"GitHub resource not found ({context}). Ensure the repository is public."
            )

        remaining = response.headers.get("X-RateLimit-Remaining")
        if response.status_code == 429 or (
            response.status_code == 403
            and (remaining == "0" or "rate limit" in response.text.lower())
        ):
            raise GitHubRateLimitError(cls._format_rate_limit_message(response))

        if response.status_code == 403:
            raise GitHubServiceError(
                f"Access denied by GitHub while fetching {context}."
            )

        if response.status_code >= 400:
            raise GitHubServiceError(
                f"GitHub API returned HTTP {response.status_code} for {context}."
            )
