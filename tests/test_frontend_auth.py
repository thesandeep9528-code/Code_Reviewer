"""Tests for the Streamlit sign-in controls."""

import os

import pytest
from streamlit.errors import StreamlitSecretNotFoundError
from streamlit.testing.v1 import AppTest

from demo_account import DEMO_LOGIN_EMAIL, DEMO_LOGIN_PASSWORD
from frontend.api_client import request_local_api
from frontend.backend_config import load_backend_settings_from_secrets


def test_demo_button_fills_email_and_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Demo credentials and click-to-autofill are available by default."""
    monkeypatch.delenv("DEMO_LOGIN_ENABLED", raising=False)
    monkeypatch.setattr("demo_account.dotenv_values", lambda _: {})
    app = AppTest.from_file("frontend/app.py").run(timeout=20)

    demo_button = next(
        button for button in app.button if button.label == "Use demo credentials"
    )
    app = demo_button.click().run(timeout=20)

    assert app.text_input[0].value == DEMO_LOGIN_EMAIL
    assert app.text_input[1].value == DEMO_LOGIN_PASSWORD
    assert not app.exception


def test_demo_login_can_be_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    """An explicit false setting hides the public demo credentials."""
    monkeypatch.setenv("DEMO_LOGIN_ENABLED", "false")
    app = AppTest.from_file("frontend/app.py").run(timeout=20)

    assert not any(
        button.label == "Use demo credentials" for button in app.button
    )
    assert not app.info
    assert not app.exception


def test_direct_review_blocks_a_pasted_language_mismatch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The direct review UI requires a language correction before submission."""
    monkeypatch.setenv("DEMO_LOGIN_ENABLED", "false")
    app = AppTest.from_file("frontend/app.py").run(timeout=20)
    app.session_state["auth_token"] = "test-token"
    app.session_state["nav"] = "Direct Code Review"
    app = app.run(timeout=20)

    source_area = next(
        element for element in app.text_area if element.label == "Source Code"
    )
    app = source_area.set_value("function render() { return 1; }\n").run(timeout=20)
    assert any("appears to be" in warning.value for warning in app.warning)

    review_button = next(button for button in app.button if button.label == "Review Code")
    app = review_button.click().run(timeout=20)

    assert any(
        "Resolve the language mismatch" in error.value for error in app.error
    )
    assert not app.exception


def test_backend_settings_load_from_streamlit_secrets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cloud settings are available to FastAPI before its first request."""
    class PartialSecrets(dict[str, object]):
        def get(self, key: str, default: object = None) -> object:
            if key not in self:
                raise StreamlitSecretNotFoundError(
                    f"Streamlit secret {key!r} is not configured."
                )
            return super().get(key, default)

    monkeypatch.delenv("AUTH_SECRET_KEY", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "stale-environment-key")
    monkeypatch.setenv("DEMO_LOGIN_ENABLED", "false")
    monkeypatch.setattr(
        "frontend.backend_config.st.secrets",
        PartialSecrets({
            "AUTH_SECRET_KEY": "test-auth-secret",
            "OPENAI_API_KEY": "cloud-test-key",
            "DEMO_LOGIN_ENABLED": True,
        }),
    )

    load_backend_settings_from_secrets()
    assert os.environ["AUTH_SECRET_KEY"] == "test-auth-secret"
    assert os.environ["OPENAI_API_KEY"] == "cloud-test-key"
    assert os.environ["DEMO_LOGIN_ENABLED"] == "True"


def test_in_process_api_health_check() -> None:
    """The Streamlit frontend can call FastAPI without a network server."""
    response = request_local_api("GET", "/health", timeout=10.0)

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
