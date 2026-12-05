"""Load backend settings supplied through Streamlit Community Cloud secrets."""

import os

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

_SETTINGS_KEYS = (
    "APP_NAME",
    "APP_ENV",
    "LOG_LEVEL",
    "OPENAI_API_KEY",
    "OPENAI_MODEL",
    "OPENAI_TIMEOUT_SECONDS",
    "OPENAI_MAX_RETRIES",
    "MAX_CODE_LENGTH",
    "GITHUB_API_BASE_URL",
    "GITHUB_TOKEN",
    "GITHUB_TIMEOUT_SECONDS",
    "GITHUB_MAX_FILES",
    "GITHUB_MAX_FILE_SIZE_BYTES",
    "HISTORY_FILE_PATH",
    "AUTH_SECRET_KEY",
    "AUTH_USERS_FILE_PATH",
    "AUTH_TOKEN_EXPIRE_HOURS",
    "AUTH_REQUIRED",
    "DEMO_LOGIN_ENABLED",
)


def load_backend_settings_from_secrets() -> None:
    """Expose supported Streamlit secrets as environment settings for FastAPI."""
    for key in _SETTINGS_KEYS:
        try:
            value = st.secrets.get(key)
        except StreamlitSecretNotFoundError:
            return
        if value is not None:
            if key == "DEMO_LOGIN_ENABLED":
                os.environ[key] = str(value)
            else:
                os.environ.setdefault(key, str(value))
