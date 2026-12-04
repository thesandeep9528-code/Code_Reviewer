"""Premium developer-tool Streamlit frontend for CodeReviewer AI."""

import sys
from pathlib import Path
from typing import Any

import httpx
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from frontend.backend_config import get_backend_url
from demo_account import (
    DEMO_LOGIN_EMAIL,
    DEMO_LOGIN_PASSWORD,
    demo_login_is_enabled,
)
from frontend.components import (
    inject_global_styles,
    normalize_report_fields,
    render_code_viewer,
    render_detailed_findings,
    render_review_summary_bar,
    render_side_by_side_comparison,
    render_top_navbar,
)

BACKEND_URL = get_backend_url()
REQUEST_TIMEOUT = 300.0

NAV_OPTIONS = {
    "Overview": ":material/space_dashboard:  Overview",
    "Direct Code Review": ":material/code:  Direct Code Review",
    "GitHub Review": ":material/folder_code:  GitHub Review",
    "Review History": ":material/history:  Review History",
}

st.set_page_config(
    page_title="CodeReviewer AI",
    page_icon="</>",
    layout="wide",
    initial_sidebar_state="expanded",
)

inject_global_styles()


def _api_request(
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
    silent: bool = False,
) -> dict[str, Any] | list[Any] | None:
    """Send an HTTP request to FastAPI and surface user-friendly errors."""
    url = f"{BACKEND_URL}{path}"
    headers: dict[str, str] = {}
    token = st.session_state.get("auth_token")
    if isinstance(token, str) and token:
        headers["Authorization"] = f"Bearer {token}"

    try:
        with httpx.Client(timeout=REQUEST_TIMEOUT) as client:
            response = (
                client.get(url, headers=headers)
                if method == "GET"
                else client.post(url, json=payload, headers=headers)
            )
    except httpx.ConnectError:
        if not silent:
            st.error(
                f"Cannot connect to FastAPI backend at `{BACKEND_URL}`. "
                "On Streamlit Cloud, deploy the API separately and set "
                "`BACKEND_API_URL` in the app's Secrets; localhost points to the "
                "Streamlit server. For local development, start it with "
                "`python -m uvicorn app.main:app --reload`."
            )
        return None
    except httpx.TimeoutException:
        if not silent:
            st.error("Request timed out while waiting for the backend.")
        return None
    except httpx.HTTPError as exc:
        if not silent:
            st.error(f"Network error while contacting backend: {exc}")
        return None

    if response.status_code >= 400:
        if not silent:
            try:
                err_body = response.json()
                detail = err_body.get("detail") or err_body
            except ValueError:
                detail = response.text
            st.error(f"Backend error (HTTP {response.status_code}): {detail}")
        return None

    return response.json()


def _navigate(page: str) -> None:
    st.session_state["nav"] = page
    st.rerun()


LANGUAGE_LABELS = {
    "Python": "python",
    "JavaScript": "javascript",
    "TypeScript": "typescript",
    "Java": "java",
    "C++": "cpp",
    "C": "c",
    "Go": "go",
    "Rust": "rust",
}


def _infer_language_from_filename(filename: str) -> str:
    lower = filename.lower()
    for ext, lang in (
        (".py", "python"),
        (".tsx", "typescript"),
        (".ts", "typescript"),
        (".jsx", "javascript"),
        (".mjs", "javascript"),
        (".cjs", "javascript"),
        (".js", "javascript"),
        (".java", "java"),
        (".cpp", "cpp"),
        (".cc", "cpp"),
        (".cxx", "cpp"),
        (".hpp", "cpp"),
        (".h", "cpp"),
        (".c", "c"),
        (".go", "go"),
        (".rs", "rust"),
    ):
        if lower.endswith(ext):
            return lang
    return "python"


def _render_full_review_report(
    data: dict[str, Any],
    *,
    default_file: str,
    jump_key: str,
    language: str = "python",
) -> None:
    summary, findings, original_code, improved_code = normalize_report_fields(
        data, default_file=default_file
    )
    sev_filter, cat_filter = render_review_summary_bar(
        data, findings, summary, key_prefix=jump_key
    )

    st.subheader("Line-by-Line Findings")
    render_detailed_findings(
        findings,
        sev_filter=sev_filter,
        cat_filter=cat_filter,
        default_file=default_file,
        jump_state_key=jump_key,
        language=language,
    )

    st.subheader("Before / After Code Comparison")
    focus_line = st.session_state.get(jump_key)
    render_side_by_side_comparison(
        original_code=original_code,
        improved_code=improved_code,
        findings=findings,
        focus_line=focus_line,
        language=language,
    )


def _render_github_report_view(
    gh_result: dict[str, Any], *, prefix: str
) -> None:
    """Render repository summary, file navigation, findings, and Before/After diff."""
    repo_name = gh_result.get("repository", {}).get("full_name", "")
    if repo_name:
        st.subheader(repo_name)
    if gh_result.get("repository_summary"):
        st.write(gh_result["repository_summary"])

    g1, g2, g3 = st.columns(3)
    with g1:
        st.markdown(
            f'<div class="cr-card"><div class="cr-metric-label">Repository Quality Score</div>'
            f'<div class="cr-metric-value" style="color:#7ee787;">{gh_result.get("overall_quality_score", 0)} / 100</div></div>',
            unsafe_allow_html=True,
        )
    with g2:
        st.markdown(
            f'<div class="cr-card"><div class="cr-metric-label">Files Analyzed</div>'
            f'<div class="cr-metric-value">{gh_result.get("files_analyzed", 0)}</div></div>',
            unsafe_allow_html=True,
        )
    with g3:
        st.markdown(
            f'<div class="cr-card"><div class="cr-metric-label">Total Findings</div>'
            f'<div class="cr-metric-value" style="color:#ffa657;">{gh_result.get("total_findings", 0)}</div></div>',
            unsafe_allow_html=True,
        )

    file_results = gh_result.get("file_results", [])
    if not file_results:
        st.info("No analyzed Python file results available in this report.")
        return

    st.write("")
    nav_col, detail_col = st.columns([1, 3])
    with nav_col:
        st.subheader("Files")
        file_labels = [
            f"{fr['file_path']} ({fr['review'].get('total_findings', 0)} issues)"
            for fr in file_results
        ]
        chosen_file_lbl = st.radio(
            "Repository Files",
            file_labels,
            key=f"{prefix}_file_radio",
            label_visibility="collapsed",
        )
        chosen_idx = file_labels.index(chosen_file_lbl)

    selected_fr = file_results[chosen_idx]
    file_lang = _infer_language_from_filename(selected_fr["file_path"])
    review_data = selected_fr["review"]
    jump_key = f"{prefix}_jump_{chosen_idx}"
    summary, findings, original_code, improved_code = normalize_report_fields(
        review_data, default_file=selected_fr["file_path"]
    )

    with detail_col:
        sev_filter, cat_filter = render_review_summary_bar(
            review_data, findings, summary, key_prefix=jump_key
        )
        st.subheader(f"Line-by-Line Findings — {selected_fr['file_path']}")
        render_detailed_findings(
            findings,
            sev_filter=sev_filter,
            cat_filter=cat_filter,
            default_file=selected_fr["file_path"],
            jump_state_key=jump_key,
            language=file_lang,
        )

    st.subheader(f"Before / After Code Comparison — {selected_fr['file_path']}")
    render_side_by_side_comparison(
        original_code=original_code,
        improved_code=improved_code,
        findings=findings,
        focus_line=st.session_state.get(jump_key),
        language=file_lang,
    )

    repo_meta = gh_result.get("repository", {})
    repo_html_url = repo_meta.get("html_url", "")
    default_branch = repo_meta.get("default_branch", "main")
    if improved_code.strip() and improved_code.strip() != original_code.strip() and repo_html_url:
        with st.expander("Commit & Push Suggested Fix to GitHub", expanded=False):
            st.caption(
                "Explicitly commit and push the suggested fixed code for this file "
                "to the target GitHub repository."
            )
            c_br, c_msg = st.columns([1, 2])
            with c_br:
                target_branch = st.text_input(
                    "Target Branch",
                    value=default_branch,
                    key=f"{prefix}_branch_{chosen_idx}",
                )
            with c_msg:
                commit_msg = st.text_input(
                    "Commit Message",
                    value=f"Apply CodeReviewer AI fix to {selected_fr['file_path']}",
                    key=f"{prefix}_msg_{chosen_idx}",
                )
            pat_token = st.text_input(
                "GitHub Personal Access Token (PAT)",
                type="password",
                placeholder="Optional if GITHUB_TOKEN is configured in .env",
                key=f"{prefix}_pat_{chosen_idx}",
            )
            if st.button(
                "Commit & Push Fix to GitHub",
                type="primary",
                key=f"{prefix}_push_btn_{chosen_idx}",
            ):
                commit_payload: dict[str, Any] = {
                    "repo_url": repo_html_url,
                    "file_path": selected_fr["file_path"],
                    "branch": target_branch.strip() or default_branch,
                    "commit_message": commit_msg.strip()
                    or f"Apply CodeReviewer AI fix to {selected_fr['file_path']}",
                    "updated_content": improved_code,
                }
                if pat_token.strip():
                    commit_payload["github_token"] = pat_token.strip()

                with st.spinner("Committing and pushing fix to GitHub..."):
                    commit_resp = _api_request(
                        "POST", "/api/v1/github-review/commit", commit_payload
                    )
                if isinstance(commit_resp, dict):
                    st.success(
                        f"{commit_resp.get('message', 'Committed successfully.')} "
                        f"Commit: [`{commit_resp.get('commit_sha', '')[:7]}`]({commit_resp.get('commit_url', '')})"
                    )


def _render_auth_gate() -> None:
    """Render clean Sign In / Create Account screen before entering the workspace."""
    _, center_col, _ = st.columns([1, 1.4, 1])
    with center_col:
        st.markdown(
            """
            <div class="cr-hero" style="text-align:center;margin-top:2rem;">
                <div style="display:inline-flex;align-items:center;gap:10px;margin-bottom:10px;">
                    <svg width="30" height="30" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                        <rect x="2" y="2" width="20" height="20" rx="6" fill="#161b22" stroke="#2f81f7" stroke-width="1.6"/>
                        <path d="M9 8.5L5.5 12L9 15.5M15 8.5L18.5 12L15 15.5M13 7.5L11 16.5" stroke="#f0f6fc" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>
                    </svg>
                    <span style="font-size:1.4rem;font-weight:700;color:#f0f6fc;">CodeReviewer AI</span>
                </div>
                <p>Sign in to access Direct Code Review, GitHub Repository Review, and Review History.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

        tab_login, tab_register = st.tabs(["Sign In", "Create Account"])
        with tab_login:
            if demo_login_is_enabled():
                st.info(
                    "Local demo credentials — "
                    f"Email: `{DEMO_LOGIN_EMAIL}` · "
                    f"Password: `{DEMO_LOGIN_PASSWORD}`"
                )
                if st.button("Use demo credentials", key="use_demo_login"):
                    st.session_state["login_email"] = DEMO_LOGIN_EMAIL
                    st.session_state["login_password"] = DEMO_LOGIN_PASSWORD
                    st.rerun()
            with st.form("login_form"):
                email = st.text_input(
                    "Email",
                    placeholder="developer@example.com",
                    key="login_email",
                )
                password = st.text_input(
                    "Password",
                    type="password",
                    key="login_password",
                )
                submitted = st.form_submit_button(
                    "Sign In", type="primary", use_container_width=True
                )
            if submitted:
                if not email.strip() or not password:
                    st.warning("Please enter both your email and password.")
                else:
                    resp = _api_request(
                        "POST",
                        "/api/v1/auth/login",
                        {
                            "email": email.strip(),
                            "password": password,
                        },
                    )
                    if isinstance(resp, dict) and resp.get("access_token"):
                        st.session_state["auth_token"] = resp["access_token"]
                        st.session_state["auth_user"] = resp.get("user", {})
                        st.rerun()

        with tab_register:
            with st.form("register_form"):
                reg_user = st.text_input("Username", placeholder="sandeep_dev")
                reg_email = st.text_input("Email", placeholder="sandeep@example.com")
                reg_pass = st.text_input(
                    "Password (min 6 characters)", type="password"
                )
                reg_submitted = st.form_submit_button(
                    "Create Account", type="primary", use_container_width=True
                )
            if reg_submitted:
                if not reg_user.strip() or not reg_email.strip() or len(reg_pass) < 6:
                    st.warning(
                        "Provide a valid username, email, and password (at least 6 characters)."
                    )
                else:
                    resp = _api_request(
                        "POST",
                        "/api/v1/auth/register",
                        {
                            "username": reg_user.strip(),
                            "email": reg_email.strip(),
                            "password": reg_pass,
                        },
                    )
                    if isinstance(resp, dict) and resp.get("access_token"):
                        st.session_state["auth_token"] = resp["access_token"]
                        st.session_state["auth_user"] = resp.get("user", {})
                        st.rerun()


if not st.session_state.get("auth_token"):
    _render_auth_gate()
    st.stop()


# --- Sidebar ---
if "nav" not in st.session_state:
    st.session_state["nav"] = "Overview"

auth_user = st.session_state.get("auth_user") or {}
current_username = auth_user.get("username")

with st.sidebar:
    st.markdown(
        """
        <div class="cr-brand">
            <svg width="26" height="26" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                <rect x="2" y="2" width="20" height="20" rx="6" fill="#161b22" stroke="#2f81f7" stroke-width="1.6"/>
                <path d="M9 8.5L5.5 12L9 15.5M15 8.5L18.5 12L15 15.5M13 7.5L11 16.5" stroke="#f0f6fc" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>
            </svg>
            <span class="cr-brand-name">CodeReviewer AI</span>
            <span class="cr-brand-tag">v1.0</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    nav_keys = list(NAV_OPTIONS.keys())
    selected_label = st.radio(
        "Navigation",
        [NAV_OPTIONS[k] for k in nav_keys],
        index=nav_keys.index(st.session_state["nav"]),
        label_visibility="collapsed",
    )
    chosen_key = next(k for k, v in NAV_OPTIONS.items() if v == selected_label)
    if chosen_key != st.session_state["nav"]:
        st.session_state["nav"] = chosen_key
        st.rerun()

    st.divider()
    if current_username:
        st.caption(f"Signed in as **@{current_username}**")
    if st.button("Sign Out", use_container_width=True):
        st.session_state.pop("auth_token", None)
        st.session_state.pop("auth_user", None)
        st.session_state.pop("opened_history_entry", None)
        st.rerun()

page = st.session_state["nav"]
health_resp = _api_request("GET", "/health", silent=True)
backend_ok = isinstance(health_resp, dict) and health_resp.get("status") == "ok"
render_top_navbar(page, backend_ok=backend_ok, username=current_username)

# --- 1. Overview Dashboard ---
if page == "Overview":
    st.markdown(
        """
        <div class="cr-hero">
            <h2>Developer Code Intelligence Workspace</h2>
            <p>Combine deterministic AST, Pylint, and Bandit static analysis with line-by-line AI verification — without executing your code.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if st.button("Start New Review", type="primary"):
        _navigate("Direct Code Review")

    history_data = _api_request("GET", "/api/v1/history")
    history_items = history_data if isinstance(history_data, list) else []

    total_reviews = len(history_items)
    total_issues = sum(int(i.get("total_findings", 0) or 0) for i in history_items)
    critical_issues = sum(int(i.get("critical_issues", 0) or 0) for i in history_items)
    scores = [
        float(i["quality_score"])
        for i in history_items
        if i.get("quality_score") is not None
    ]
    avg_score = f"{round(sum(scores) / len(scores), 1)} / 100" if scores else "—"

    m1, m2, m3, m4 = st.columns(4)
    metrics = [
        (m1, "Total Code Reviews", str(total_reviews), "#f0f6fc"),
        (m2, "Total Issues Detected", str(total_issues), "#ffa657"),
        (m3, "Critical Issues", str(critical_issues), "#ff7b72"),
        (m4, "Average Code Quality Score", avg_score, "#7ee787"),
    ]
    for col, label, val, color in metrics:
        with col:
            st.markdown(
                f'<div class="cr-card cr-metric-card"><div class="cr-metric-label">{label}</div>'
                f'<div class="cr-metric-value" style="color:{color};">{val}</div></div>',
                unsafe_allow_html=True,
            )

    st.write("")
    qa1, qa2 = st.columns(2)
    with qa1:
        st.markdown(
            '<div class="cr-card cr-action-card">'
            '<div style="font-size:1.05rem;font-weight:600;color:#f0f6fc;margin-bottom:6px;">Direct Code Review</div>'
            '<div style="font-size:0.9rem;color:#9da7b3;line-height:1.5;">Open the IDE workspace for line-by-line inspection and Before/After diff comparison.</div>'
            "</div>",
            unsafe_allow_html=True,
        )
        if st.button("Open Direct Code Review", use_container_width=True, type="primary"):
            _navigate("Direct Code Review")
    with qa2:
        st.markdown(
            '<div class="cr-card cr-action-card">'
            '<div style="font-size:1.05rem;font-weight:600;color:#f0f6fc;margin-bottom:6px;">GitHub Repository Review</div>'
            '<div style="font-size:0.9rem;color:#9da7b3;line-height:1.5;">Inspect public repositories, select source files, and jump to line-level findings.</div>'
            "</div>",
            unsafe_allow_html=True,
        )
        if st.button("Open GitHub Review", use_container_width=True):
            _navigate("GitHub Review")

    st.write("")
    st.write("")
    col_recent, col_activity = st.columns([3, 2])
    with col_recent:
        st.subheader("Recent Reviews")
        if not history_items:
            st.info("No reviews saved yet. Start a review to populate recent history.")
        else:
            for item in history_items[:5]:
                c_left, c_right = st.columns([4, 1])
                score_str = (
                    f"{item['quality_score']}/100"
                    if item.get("quality_score") is not None
                    else "—"
                )
                with c_left:
                    st.markdown(
                        f'<div class="cr-card" style="padding:14px 16px;margin-bottom:10px;">'
                        f'<div style="font-size:0.96rem;font-weight:600;color:#f0f6fc;margin-bottom:4px;">'
                        f'{item["target"]} <span class="cr-badge" style="margin-left:6px;">{item.get("language", "python")}</span></div>'
                        f'<div style="color:#9da7b3;font-size:0.85rem;line-height:1.45;">'
                        f'{item["review_type"]} · Score: <b>{score_str}</b> · '
                        f'Issues: <b>{item.get("total_findings", 0)}</b> · '
                        f'{item["created_at"][:19].replace("T", " ")} UTC</div>'
                        f"</div>",
                        unsafe_allow_html=True,
                    )
                with c_right:
                    st.write("")
                    if st.button("Open", key=f"ov_open_{item['review_id']}", use_container_width=True):
                        st.session_state["selected_history_id"] = item["review_id"]
                        _navigate("Review History")

    with col_activity:
        st.subheader("Recent Activity")
        if not history_items:
            st.caption("Activity feed will appear after your first review.")
        else:
            for item in history_items[:5]:
                st.markdown(
                    f'<div class="cr-card" style="padding:14px 16px;margin-bottom:10px;">'
                    f'<div style="font-size:0.9rem;color:#f0f6fc;margin-bottom:4px;">Reviewed <b>{item["target"]}</b></div>'
                    f'<div style="font-size:0.84rem;color:#9da7b3;">{item["review_type"]} · '
                    f'{item.get("total_findings", 0)} finding(s) · {item["created_at"][:10]}</div>'
                    f"</div>",
                    unsafe_allow_html=True,
                )

# --- 2. Direct Code Review Workspace ---
elif page == "Direct Code Review":
    c_mode, c_file, c_lang = st.columns([2, 2, 1])
    with c_mode:
        mode = st.selectbox(
            "Review Engine",
            ["Hybrid Review", "AI-only Review", "Advanced Review"],
        )
    with c_lang:
        lang_label = st.selectbox("Language", list(LANGUAGE_LABELS.keys()))
        selected_lang = LANGUAGE_LABELS[lang_label]
    with c_file:
        filename = st.text_input("File Name", value="main.py")

    st.markdown(
        f'<div class="cr-ide-header"><span>'
        f'<svg width="14" height="14" viewBox="0 0 24 24" fill="none" style="vertical-align:-2px;margin-right:6px;">'
        f'<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" stroke="#8b949e" stroke-width="2"/>'
        f'<polyline points="14 2 14 8 20 8" stroke="#8b949e" stroke-width="2"/></svg>'
        f'{filename or "snippet"}</span>'
        f"<span>{lang_label} · Never Executed</span></div>",
        unsafe_allow_html=True,
    )
    code_input = st.text_area(
        "Source Code",
        height=300,
        placeholder=f"Paste {lang_label} source code here...",
        label_visibility="collapsed",
    )

    if code_input.strip():
        with st.expander("Line-Numbered Syntax Preview", expanded=False):
            render_code_viewer(
                code_input,
                filename=filename or "snippet",
                language=selected_lang,
            )

    if st.button("Review Code", type="primary"):
        if not code_input.strip():
            st.warning("Please enter source code before reviewing.")
        else:
            endpoint_map = {
                "Hybrid Review": "/api/v1/hybrid-review",
                "AI-only Review": "/api/v1/review",
                "Advanced Review": "/api/v1/advanced-review",
            }
            payload: dict[str, Any] = {
                "code": code_input,
                "language": selected_lang,
                "filename": (filename.strip() or "snippet"),
            }
            with st.spinner(f"Running {lang_label} static analysis and AI review..."):
                result = _api_request("POST", endpoint_map[mode], payload)
            if isinstance(result, dict):
                st.session_state["direct_review_result"] = result
                st.session_state["direct_review_file"] = payload["filename"]
                st.session_state["direct_review_lang"] = selected_lang
                st.session_state.pop("direct_jump_line", None)

    saved_direct = st.session_state.get("direct_review_result")
    if isinstance(saved_direct, dict):
        st.divider()
        _render_full_review_report(
            saved_direct,
            default_file=st.session_state.get("direct_review_file", "snippet"),
            jump_key="direct_jump_line",
            language=st.session_state.get("direct_review_lang", "python"),
        )

# --- 3. GitHub Repository Review ---
elif page == "GitHub Review":
    c_url, c_btn = st.columns([4, 1])
    with c_url:
        repo_url = st.text_input(
            "Public GitHub Repository URL",
            placeholder="https://github.com/owner/repo",
            label_visibility="collapsed",
        )
    with c_btn:
        fetch_clicked = st.button("Fetch Files", use_container_width=True)

    if fetch_clicked:
        if not repo_url.strip():
            st.warning("Please enter a public GitHub repository URL.")
        else:
            with st.spinner("Fetching repository metadata and Python file tree..."):
                files_resp = _api_request(
                    "POST",
                    "/api/v1/github-review/files",
                    {"repo_url": repo_url.strip()},
                )
            if isinstance(files_resp, dict):
                st.session_state["gh_files_data"] = files_resp
                st.session_state["gh_repo_url"] = repo_url.strip()
                st.session_state.pop("gh_review_result", None)

    gh_files = st.session_state.get("gh_files_data")
    if isinstance(gh_files, dict):
        repo_meta = gh_files.get("repository", {})
        supported = gh_files.get("supported_files", [])
        max_sel = gh_files.get("max_selectable_files", 10)
        st.markdown(
            f'<div class="cr-card" style="margin-bottom:12px;">'
            f'<b>{repo_meta.get("full_name", "")}</b> · Branch: <code>{repo_meta.get("default_branch", "main")}</code> · '
            f'{len(supported)} supported source file(s) (max {max_sel} per run)'
            f"</div>",
            unsafe_allow_html=True,
        )
        selected = st.multiselect(
            "Select Source Files to Review",
            options=supported,
            default=supported[:max_sel],
        )
        if st.button("Start Repository Review", type="primary"):
            if not selected:
                st.warning("Select at least one Python file.")
            else:
                with st.spinner(
                    f"Analyzing {len(selected)} file(s) concurrently (static + AI)..."
                ):
                    repo_resp = _api_request(
                        "POST",
                        "/api/v1/github-review",
                        {
                            "repo_url": st.session_state.get("gh_repo_url", repo_url.strip()),
                            "selected_files": selected,
                        },
                    )
                if isinstance(repo_resp, dict):
                    st.session_state["gh_review_result"] = repo_resp
                    st.session_state.pop("gh_jump_line", None)

    gh_result = st.session_state.get("gh_review_result")
    if isinstance(gh_result, dict):
        st.divider()
        _render_github_report_view(gh_result, prefix="gh_live")

# --- 4. Review History ---
elif page == "Review History":
    history_items = _api_request("GET", "/api/v1/history")
    if isinstance(history_items, list):
        if not history_items:
            st.info("No saved reviews yet.")
        else:
            search_q = st.text_input(
                "Search History",
                placeholder="Filter by file name, repository, or review type...",
            ).strip().lower()
            filtered_items = [
                item
                for item in history_items
                if not search_q
                or search_q in item["target"].lower()
                or search_q in item["review_type"].lower()
            ]
            if not filtered_items:
                st.warning("No saved reviews match your search.")
            else:
                options = {
                    f"{item['created_at'][:19].replace('T', ' ')} | {item['review_type']} | {item['target']} (Score: {item.get('quality_score', '—')})": item["review_id"]
                    for item in filtered_items
                }
                labels = list(options.keys())
                default_idx = 0
                preselected = st.session_state.pop("selected_history_id", None)
                if preselected:
                    for idx, lbl in enumerate(labels):
                        if options[lbl] == preselected:
                            default_idx = idx
                            break

                chosen_label = st.selectbox("Select Saved Review", labels, index=default_idx)
                if st.button("Open Report", type="primary") or preselected is not None:
                    entry = _api_request("GET", f"/api/v1/history/{options[chosen_label]}")
                    if isinstance(entry, dict):
                        st.session_state["opened_history_entry"] = entry

                opened_entry = st.session_state.get("opened_history_entry")
                if isinstance(opened_entry, dict):
                    st.divider()
                    report = opened_entry.get("report", {})
                    if opened_entry.get("review_type") == "GitHub Repository":
                        _render_github_report_view(report, prefix="hist_gh")
                    else:
                        _render_full_review_report(
                            report,
                            default_file=opened_entry.get("target", "snippet"),
                            jump_key="hist_direct_jump",
                            language=opened_entry.get("language", "python"),
                        )
