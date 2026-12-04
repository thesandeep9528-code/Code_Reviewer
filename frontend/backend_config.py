"""Backend connection settings for the Streamlit frontend."""

import os

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

DEFAULT_BACKEND_URL = "http://127.0.0.1:8000"


def get_backend_url() -> str:
    """Read the backend URL from environment variables or Streamlit secrets."""
    backend_url = os.getenv("BACKEND_API_URL")
    if not backend_url:
        try:
            backend_url = st.secrets.get("BACKEND_API_URL")
        except StreamlitSecretNotFoundError:
            backend_url = None

    return (backend_url or DEFAULT_BACKEND_URL).strip().rstrip("/")
