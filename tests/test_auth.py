"""Automated tests for authentication (register, login, bearer token verification)."""

import httpx

from app.core.config import Settings
from app.schemas.auth import LoginRequest
from app.services.auth_service import (
    DEMO_LOGIN_EMAIL,
    DEMO_LOGIN_PASSWORD,
    AuthService,
)
from app.services.auth_store import UserStore


async def test_register_login_and_me_flow(api_client: httpx.AsyncClient) -> None:
    """User can register, log in by email, and fetch profile."""
    reg_resp = await api_client.post(
        "/api/v1/auth/register",
        json={
            "username": "sandeep_dev",
            "email": "sandeep@example.com",
            "password": "StrongPassword123",
        },
    )
    assert reg_resp.status_code == 201
    reg_body = reg_resp.json()
    assert reg_body["token_type"] == "bearer"
    assert reg_body["user"]["username"] == "sandeep_dev"
    assert "password_hash" not in reg_body["user"]

    # Duplicate username or email fails with 409
    dup_resp = await api_client.post(
        "/api/v1/auth/register",
        json={
            "username": "sandeep_dev",
            "email": "other@example.com",
            "password": "StrongPassword123",
        },
    )
    assert dup_resp.status_code == 409
    assert dup_resp.json()["error_code"] == "auth_user_exists"

    # Login by email
    login_resp = await api_client.post(
        "/api/v1/auth/login",
        json={
            "email": "sandeep@example.com",
            "password": "StrongPassword123",
        },
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]

    # Fetch /me with bearer token
    me_resp = await api_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_resp.status_code == 200
    assert me_resp.json()["username"] == "sandeep_dev"


async def test_login_invalid_credentials_and_invalid_token_rejected(
    api_client: httpx.AsyncClient,
) -> None:
    """Invalid credentials and missing/tampered tokens return 401."""
    await api_client.post(
        "/api/v1/auth/register",
        json={
            "username": "alice_dev",
            "email": "alice@example.com",
            "password": "CorrectPassword99",
        },
    )

    bad_login = await api_client.post(
        "/api/v1/auth/login",
        json={"email": "alice_dev", "password": "WrongPassword"},
    )
    assert bad_login.status_code == 422

    bad_password = await api_client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "WrongPassword"},
    )
    assert bad_password.status_code == 401
    assert bad_password.json()["error_code"] == "auth_invalid_credentials"

    no_token = await api_client.get("/api/v1/auth/me")
    assert no_token.status_code == 401

    bad_token = await api_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer tampered.signature"},
    )
    assert bad_token.status_code == 401


def test_demo_account_is_seeded_only_when_enabled(tmp_path: object) -> None:
    """The demo credentials authenticate only when demo login is enabled."""
    users_path = str(tmp_path) + "/demo_users.json"
    settings = Settings(
        app_env="test",
        auth_secret_key="test-secret-key-for-pytest",
        auth_users_file_path=users_path,
        demo_login_enabled=True,
    )
    user_store = UserStore(users_path)
    auth_service = AuthService(settings=settings, user_store=user_store)

    auth_service.ensure_demo_account()
    auth_service.ensure_demo_account()
    response = auth_service.login(
        LoginRequest(email=DEMO_LOGIN_EMAIL, password=DEMO_LOGIN_PASSWORD)
    )

    assert response.user.email == DEMO_LOGIN_EMAIL

    disabled_settings = settings.model_copy(update={"demo_login_enabled": False})
    disabled_store = UserStore(str(tmp_path) + "/disabled_users.json")
    disabled_service = AuthService(
        settings=disabled_settings,
        user_store=disabled_store,
    )
    disabled_service.ensure_demo_account()
    assert disabled_store.find_by_email(DEMO_LOGIN_EMAIL) is None
