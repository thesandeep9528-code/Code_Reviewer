"""Schemas for user registration, login, and authenticated profile."""

import re

from pydantic import BaseModel, Field, field_validator

_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class RegisterRequest(BaseModel):
    """Payload for creating a new user account."""

    username: str = Field(..., min_length=3, max_length=32)
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=6, max_length=128)

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        """Validate username characters and length."""
        cleaned = value.strip()
        if not _USERNAME_RE.match(cleaned):
            raise ValueError(
                "Username must be 3-32 characters (letters, digits, _, ., -)."
            )
        return cleaned

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        """Validate basic email format and normalize lowercase."""
        cleaned = value.strip().lower()
        if not _EMAIL_RE.match(cleaned):
            raise ValueError("Invalid email address format.")
        return cleaned


class LoginRequest(BaseModel):
    """Payload for authenticating an existing user by email."""

    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=1)

    @field_validator("email")
    @classmethod
    def validate_login_email(cls, value: str) -> str:
        """Normalize and validate the login email."""
        cleaned = value.strip()
        if not _EMAIL_RE.match(cleaned):
            raise ValueError("Invalid email address format.")
        return cleaned.lower()


class UserPublic(BaseModel):
    """Public user profile returned to clients (never includes password hash)."""

    user_id: str
    username: str
    email: str
    created_at: str


class AuthTokenResponse(BaseModel):
    """JWT-like signed bearer token response."""

    access_token: str
    token_type: str = "bearer"
    user: UserPublic
