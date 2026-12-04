"""JSON-backed user store for authentication."""

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any
from uuid import uuid4


class UserStore:
    """Persists and looks up user accounts safely in JSON."""

    def __init__(self, file_path: str | Path) -> None:
        self._path = Path(file_path)

    def find_by_username(self, username: str) -> dict[str, Any] | None:
        """Find user record by case-insensitive username."""
        target = username.strip().lower()
        for user in self._load_all():
            if str(user.get("username", "")).lower() == target:
                return user
        return None

    def find_by_email(self, email: str) -> dict[str, Any] | None:
        """Find user record by lowercase email."""
        target = email.strip().lower()
        for user in self._load_all():
            if str(user.get("email", "")).lower() == target:
                return user
        return None

    def find_by_identifier(self, identifier: str) -> dict[str, Any] | None:
        """Find user by either username or email."""
        return self.find_by_username(identifier) or self.find_by_email(identifier)

    def find_by_id(self, user_id: str) -> dict[str, Any] | None:
        """Find user by unique user_id."""
        for user in self._load_all():
            if user.get("user_id") == user_id:
                return user
        return None

    def create_user(
        self, *, username: str, email: str, password_hash: str
    ) -> dict[str, Any]:
        """Create and persist a new user account."""
        users = self._load_all()
        record = {
            "user_id": uuid4().hex[:12],
            "username": username,
            "email": email.lower(),
            "password_hash": password_hash,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        users.append(record)
        self._write_all(users)
        return record

    def _load_all(self) -> list[dict[str, Any]]:
        if not self._path.exists():
            return []
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _write_all(self, users: list[dict[str, Any]]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(users, indent=2), encoding="utf-8")
