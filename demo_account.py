"""Shared local demo-account settings for the API and Streamlit UI."""

import os
from pathlib import Path

from dotenv import dotenv_values

DEMO_LOGIN_EMAIL = "demo@codereviewer.com"
DEMO_LOGIN_USERNAME = "codereviewer_demo"
DEMO_LOGIN_PASSWORD = "CodeReviewDemo!26"


def demo_login_is_enabled() -> bool:
    """Return whether demo credentials should be exposed in the UI."""
    enabled = os.getenv("DEMO_LOGIN_ENABLED")
    if enabled is None:
        env_file = Path(__file__).resolve().with_name(".env")
        enabled = dotenv_values(env_file).get("DEMO_LOGIN_ENABLED")
    if enabled is None:
        return True
    return str(enabled or "").strip().lower() in {"1", "true", "yes", "on"}
