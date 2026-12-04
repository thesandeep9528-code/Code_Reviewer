"""Minimal Streamlit frontend for CodeReviewer AI (all logic runs via FastAPI)."""

import os
from typing import Any

import httpx
import streamlit as st

BACKEND_URL = os.getenv("BACKEND_API_URL", "http://127.0.0.1:8000").rstrip("/")
REQUEST_TIMEOUT = 120.0

st.set_page_config(page_title="CodeReviewer AI", layout="wide")
st.title("CodeReviewer AI")
st.caption(f"Connected to FastAPI backend: `{BACKEND_URL}`")


def _api_request(
    method: str, path: str, payload: dict[str, Any] | None = None
) -> dict[str, Any] | list[Any] | None:
    """Send an HTTP request to FastAPI and display user-friendly errors on failure."""
    url = f"{BACKEND_URL}{path}"
    try:
        with httpx.Client(timeout=REQUEST_TIMEOUT) as client:
            if method == "GET":
                response = client.get(url)
            else:
                response = client.post(url, json=payload)
    except httpx.ConnectError:
        st.error(
            f"Cannot connect to backend at {BACKEND_URL}. "
            "Ensure FastAPI is running (`python -m uvicorn app.main:app --reload`)."
        )
        return None
    except httpx.TimeoutException:
        st.error("Request timed out while waiting for the backend response.")
        return None
    except httpx.HTTPError as exc:
        st.error(f"Network error while contacting backend: {exc}")
        return None

    if response.status_code >= 400:
        try:
            err_body = response.json()
            detail = err_body.get("detail") or err_body
        except ValueError:
            detail = response.text
        st.error(f"Backend error (HTTP {response.status_code}): {detail}")
        return None

    return response.json()


def _render_findings_list(findings: list[dict[str, Any]]) -> None:
    if not findings:
        st.success("No issues detected.")
        return

    for item in findings:
        severity = item.get("severity", "Unknown")
        category = item.get("category", "General")
        line = item.get("line_number")
        line_label = f"Line {line}" if line is not None else "General"
        source = item.get("source")
        header = f"[{severity}] {category} ({line_label})"
        if source:
            header += f" — {source}"

        with st.expander(header, expanded=False):
            st.write("**Explanation:**", item.get("explanation", ""))
            st.write("**Suggested Fix:**", item.get("suggested_fix", ""))
            if item.get("disagreement_note"):
                st.info(f"AI Disagreement Note: {item['disagreement_note']}")


def _render_direct_report(data: dict[str, Any]) -> None:
    col1, col2 = st.columns(2)
    col1.metric("Quality Score", f"{data.get('quality_score', 'N/A')} / 100")

    if "issues" in data and "total_findings" not in data:
        # AI-only response shape
        issues = data.get("issues", [])
        col2.metric("Total Findings", len(issues))
        st.write("**Summary:**", data.get("summary", ""))
        _render_findings_list(issues)
        if data.get("improved_code"):
            st.subheader("Improved Code")
            st.code(data["improved_code"], language="python")
    elif "before_after" in data:
        # Advanced review response shape
        col2.metric("Total Findings", data.get("total_findings", 0))
        st.write("**Summary:**", data.get("summary", ""))
        all_findings = data.get("confirmed_issues", []) + data.get(
            "possible_improvements", []
        )
        _render_findings_list(all_findings)
        st.subheader("Improved Code")
        st.code(data["before_after"].get("suggested_code", ""), language="python")
    else:
        # Hybrid review response shape
        col2.metric("Total Findings", data.get("total_findings", 0))
        st.write("**Summary:**", data.get("summary", ""))
        _render_findings_list(data.get("findings", []))
        if data.get("improved_code"):
            st.subheader("Improved Code")
            st.code(data["improved_code"], language="python")


def _render_github_report(data: dict[str, Any]) -> None:
    repo = data.get("repository", {})
    st.subheader(f"Repository: {repo.get('full_name', '')}")
    st.write(data.get("repository_summary", ""))

    c1, c2, c3 = st.columns(3)
    c1.metric("Overall Quality Score", f"{data.get('overall_quality_score', 0)} / 100")
    c2.metric("Files Analyzed", data.get("files_analyzed", 0))
    c3.metric("Total Findings", data.get("total_findings", 0))

    if data.get("most_problematic_files"):
        st.write("**Most Problematic Files:**")
        st.dataframe(data["most_problematic_files"], use_container_width=True)

    for file_res in data.get("file_results", []):
        file_path = file_res.get("file_path", "")
        review = file_res.get("review", {})
        with st.expander(
            f"{file_path} — Score: {review.get('quality_score', 'N/A')}/100 | "
            f"Findings: {review.get('total_findings', 0)}",
            expanded=False,
        ):
            _render_direct_report(review)


section = st.sidebar.radio(
    "Navigation",
    ["Direct Code Review", "GitHub Repository Review", "Review History"],
)

if section == "Direct Code Review":
    st.header("Direct Code Review")
    mode = st.selectbox(
        "Review Mode",
        ["Hybrid Review", "AI-only Review", "Advanced Review"],
    )
    filename = st.text_input("Optional Filename", placeholder="example.py")
    code_input = st.text_area(
        "Python Source Code",
        height=260,
        placeholder="Paste Python code here...",
    )

    if st.button("Submit for Review", type="primary"):
        if not code_input.strip():
            st.warning("Please enter Python source code before submitting.")
        else:
            endpoint_map = {
                "Hybrid Review": "/api/v1/hybrid-review",
                "AI-only Review": "/api/v1/review",
                "Advanced Review": "/api/v1/advanced-review",
            }
            payload: dict[str, Any] = {
                "code": code_input,
                "language": "python",
            }
            if filename.strip():
                payload["filename"] = filename.strip()

            with st.spinner("Analyzing Python code..."):
                result = _api_request("POST", endpoint_map[mode], payload)
            if isinstance(result, dict):
                _render_direct_report(result)

elif section == "GitHub Repository Review":
    st.header("GitHub Repository Review")
    repo_url = st.text_input(
        "Public GitHub Repository URL",
        placeholder="https://github.com/owner/repo",
    )

    if st.button("Fetch Repository Files"):
        if not repo_url.strip():
            st.warning("Please enter a GitHub repository URL.")
        else:
            with st.spinner("Fetching repository file tree..."):
                files_resp = _api_request(
                    "POST",
                    "/api/v1/github-review/files",
                    {"repo_url": repo_url.strip()},
                )
            if isinstance(files_resp, dict):
                st.session_state["gh_files_data"] = files_resp
                st.session_state["gh_repo_url"] = repo_url.strip()

    gh_data = st.session_state.get("gh_files_data")
    if isinstance(gh_data, dict):
        supported = gh_data.get("supported_files", [])
        max_sel = gh_data.get("max_selectable_files", 10)
        st.info(
            f"Found {len(supported)} supported Python file(s). "
            f"Select up to {max_sel} file(s) to review."
        )
        selected = st.multiselect(
            "Select Python Files",
            options=supported,
            default=supported[:max_sel],
        )

        if st.button("Start Repository Review", type="primary"):
            if not selected:
                st.warning("Please select at least one Python file.")
            else:
                with st.spinner("Running repository code review..."):
                    repo_resp = _api_request(
                        "POST",
                        "/api/v1/github-review",
                        {
                            "repo_url": st.session_state.get("gh_repo_url", repo_url.strip()),
                            "selected_files": selected,
                        },
                    )
                if isinstance(repo_resp, dict):
                    _render_github_report(repo_resp)

elif section == "Review History":
    st.header("Review History")
    history_items = _api_request("GET", "/api/v1/history")
    if isinstance(history_items, list):
        if not history_items:
            st.info("No saved reviews yet. Run a direct or GitHub review first.")
        else:
            st.dataframe(history_items, use_container_width=True)
            options = {
                f"{item['created_at'][:19]} | {item['review_type']} | {item['target']} (Score: {item.get('quality_score')})": item["review_id"]
                for item in history_items
            }
            chosen_label = st.selectbox("Select Saved Review", list(options.keys()))
            if st.button("Open Report", type="primary"):
                review_id = options[chosen_label]
                entry = _api_request("GET", f"/api/v1/history/{review_id}")
                if isinstance(entry, dict):
                    report = entry.get("report", {})
                    if entry.get("review_type") == "GitHub Repository":
                        _render_github_report(report)
                    else:
                        _render_direct_report(report)
