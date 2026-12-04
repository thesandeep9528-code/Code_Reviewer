"""Tests for the Streamlit sign-in controls."""

import pytest
from streamlit.testing.v1 import AppTest

from demo_account import DEMO_LOGIN_EMAIL, DEMO_LOGIN_PASSWORD
from frontend.backend_config import get_backend_url


def test_demo_button_fills_email_and_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Clicking the demo button prefills both sign-in fields."""
    monkeypatch.setenv("DEMO_LOGIN_ENABLED", "true")
    app = AppTest.from_file("frontend/app.py").run(timeout=20)

    demo_button = next(
        button for button in app.button if button.label == "Use demo credentials"
    )
    app = demo_button.click().run(timeout=20)

    assert app.text_input[0].value == DEMO_LOGIN_EMAIL
    assert app.text_input[1].value == DEMO_LOGIN_PASSWORD
    assert not app.exception


def test_backend_url_uses_streamlit_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cloud secrets provide the API URL when no environment variable is set."""
    monkeypatch.delenv("BACKEND_API_URL", raising=False)
    monkeypatch.setattr(
        "frontend.backend_config.st.secrets",
        {"BACKEND_API_URL": "https://api.example.com/"},
    )

    assert get_backend_url() == "https://api.example.com"


def test_backend_url_prefers_environment_variable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The environment variable remains the local/deployment override."""
    monkeypatch.setenv("BACKEND_API_URL", "https://env-api.example.com/")
    monkeypatch.setattr(
        "frontend.backend_config.st.secrets",
        {"BACKEND_API_URL": "https://secret-api.example.com"},
    )

    assert get_backend_url() == "https://env-api.example.com"
