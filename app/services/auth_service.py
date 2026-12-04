"""Authentication service with bcrypt password hashing and HMAC-SHA256 tokens."""

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json

import bcrypt

from app.core.config import Settings
from app.core.exceptions import (
    AuthConflictError,
    AuthInvalidCredentialsError,
    AuthUnauthorizedError,
)
from app.schemas.auth import (
    AuthTokenResponse,
    LoginRequest,
    RegisterRequest,
    UserPublic,
)
from app.services.auth_store import UserStore
from demo_account import (
    DEMO_LOGIN_EMAIL,
    DEMO_LOGIN_PASSWORD,
    DEMO_LOGIN_USERNAME,
)


class AuthService:
    """Handles user registration, login verification, and bearer token validation."""

    def __init__(self, settings: Settings, user_store: UserStore) -> None:
        self._settings = settings
        self._user_store = user_store

    def register(self, request: RegisterRequest) -> AuthTokenResponse:
        """Register a new user and return an access token."""
        if self._user_store.find_by_username(request.username) is not None:
            raise AuthConflictError("Username is already taken.")
        if self._user_store.find_by_email(request.email) is not None:
            raise AuthConflictError("Email address is already registered.")

        password_hash = self._hash_password(request.password)
        record = self._user_store.create_user(
            username=request.username,
            email=request.email,
            password_hash=password_hash,
        )
        user = self._to_public(record)
        token = self._create_token(user.user_id, user.username)
        return AuthTokenResponse(access_token=token, user=user)

    def ensure_demo_account(self) -> None:
        """Create the local demo account when explicitly enabled."""
        if not self._settings.demo_login_enabled:
            return
        if self._user_store.find_by_email(DEMO_LOGIN_EMAIL) is not None:
            return
        self.register(
            RegisterRequest(
                username=DEMO_LOGIN_USERNAME,
                email=DEMO_LOGIN_EMAIL,
                password=DEMO_LOGIN_PASSWORD,
            )
        )

    def login(self, request: LoginRequest) -> AuthTokenResponse:
        """Authenticate an existing user by email and return an access token."""
        record = self._user_store.find_by_email(request.email)
        if record is None or not self._verify_password(
            request.password, str(record.get("password_hash", ""))
        ):
            raise AuthInvalidCredentialsError("Invalid email or password.")

        user = self._to_public(record)
        token = self._create_token(user.user_id, user.username)
        return AuthTokenResponse(access_token=token, user=user)

    def verify_token(self, token: str) -> UserPublic:
        """Verify a signed bearer token and return the corresponding user."""
        try:
            payload_b64, sig_b64 = token.split(".", 1)
        except ValueError as exc:
            raise AuthUnauthorizedError("Invalid authentication token format.") from exc

        expected_sig = self._sign(payload_b64)
        if not hmac.compare_digest(sig_b64, expected_sig):
            raise AuthUnauthorizedError("Invalid authentication token signature.")

        try:
            padded = payload_b64 + "=" * (-len(payload_b64) % 4)
            payload = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
        except Exception as exc:
            raise AuthUnauthorizedError("Malformed authentication token.") from exc

        exp = payload.get("exp")
        if not isinstance(exp, (int, float)) or datetime.now(timezone.utc).timestamp() > exp:
            raise AuthUnauthorizedError("Authentication token has expired.")

        user_id = str(payload.get("sub") or "")
        record = self._user_store.find_by_id(user_id)
        if record is None:
            raise AuthUnauthorizedError("User account no longer exists.")

        return self._to_public(record)

    def _create_token(self, user_id: str, username: str) -> str:
        exp_ts = (
            datetime.now(timezone.utc)
            + timedelta(hours=self._settings.auth_token_expire_hours)
        ).timestamp()
        payload = {"sub": user_id, "username": username, "exp": exp_ts}
        raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        payload_b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
        sig_b64 = self._sign(payload_b64)
        return f"{payload_b64}.{sig_b64}"

    def _sign(self, payload_b64: str) -> str:
        digest = hmac.new(
            self._settings.auth_secret_key.encode("utf-8"),
            payload_b64.encode("ascii"),
            hashlib.sha256,
        ).digest()
        return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")

    @staticmethod
    def _hash_password(password: str) -> str:
        hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt())
        return hashed.decode("utf-8")

    @staticmethod
    def _verify_password(password: str, password_hash: str) -> bool:
        try:
            return bcrypt.checkpw(
                password.encode("utf-8"), password_hash.encode("utf-8")
            )
        except ValueError:
            return False

    @staticmethod
    def _to_public(record: dict[str, object]) -> UserPublic:
        return UserPublic(
            user_id=str(record["user_id"]),
            username=str(record["username"]),
            email=str(record["email"]),
            created_at=str(record["created_at"]),
        )
