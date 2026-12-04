"""Tests for the Streamlit sign-in controls."""

import pytest
from streamlit.testing.v1 import AppTest

from demo_account import DEMO_LOGIN_EMAIL, DEMO_LOGIN_PASSWORD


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
