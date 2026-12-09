"""Reusable UI components for CodeReviewer AI's developer-tool frontend."""

import difflib
import html
import json
from typing import Any

from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import TextLexer, get_lexer_by_name
from pygments.util import ClassNotFound
import streamlit as st
import streamlit.components.v1 as components

from app.core.languages import SUPPORTED_LANGUAGES, normalize_language
from app.services.finding_enrichment import (
    build_suggested_code,
    normalize_multiline_code,
)

_PYGMENTS_FORMATTER = HtmlFormatter(
    nowrap=True,
    noclasses=True,
    style="github-dark",
)


def _get_lexer(language: str = "python") -> object:
    try:
        language_spec = SUPPORTED_LANGUAGES[normalize_language(language)]
        return get_lexer_by_name(language_spec.pygments_lexer, stripall=False)
    except (ClassNotFound, ValueError):
        return TextLexer()


def inject_global_styles() -> None:
    """Inject refined SaaS developer-tool CSS into Streamlit."""
    st.markdown(
        """
        <style>
        html, body, [data-testid="stAppViewContainer"] {
            overflow-x: hidden;
        }
        .block-container {
            padding: 2rem 2rem 3.25rem 2rem;
            max-width: 1240px;
        }
        section[data-testid="stSidebar"] {
            background-color: #0b0f17;
            border-right: 1px solid #21262d;
        }
        section[data-testid="stSidebar"] div[role="radiogroup"] {
            gap: 8px;
        }
        section[data-testid="stSidebar"] div[role="radiogroup"] label {
            padding: 8px 12px;
            border-radius: 8px;
            border: 1px solid transparent;
            transition: background-color 0.15s ease, border-color 0.15s ease;
        }
        section[data-testid="stSidebar"] div[role="radiogroup"] label:hover {
            background-color: #161b22;
            border-color: #30363d;
        }
        .cr-brand {
            display: flex;
            align-items: center;
            gap: 10px;
            padding: 8px 6px 18px 6px;
            border-bottom: 1px solid #21262d;
            margin-bottom: 18px;
        }
        .cr-brand-name {
            font-size: 1.08rem;
            font-weight: 700;
            color: #f0f6fc;
            letter-spacing: -0.02em;
        }
        .cr-brand-tag {
            font-size: 0.72rem;
            color: #79c0ff;
            background: rgba(56, 139, 253, 0.14);
            border: 1px solid rgba(56, 139, 253, 0.35);
            border-radius: 999px;
            padding: 2px 8px;
        }
        .cr-topbar {
            display: flex;
            align-items: center;
            justify-content: space-between;
            flex-wrap: wrap;
            gap: 12px;
            background: #161b22;
            border: 1px solid #30363d;
            border-radius: 10px;
            padding: 14px 20px;
            margin-bottom: 24px;
        }
        .cr-topbar-title {
            font-size: 1.2rem;
            font-weight: 600;
            color: #f0f6fc;
            overflow-wrap: anywhere;
        }
        .cr-topbar-meta {
            display: flex;
            align-items: center;
            flex-wrap: wrap;
            gap: 12px;
            font-size: 0.85rem;
            color: #9da7b3;
        }
        .cr-status-pill {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            padding: 4px 12px;
            border-radius: 999px;
            background: rgba(46, 160, 67, 0.14);
            border: 1px solid rgba(46, 160, 67, 0.4);
            color: #7ee787;
            font-weight: 500;
            font-size: 0.82rem;
        }
        .cr-hero {
            background: #161b22;
            border: 1px solid #30363d;
            border-radius: 12px;
            padding: 24px 26px;
            margin-bottom: 18px;
        }
        .cr-hero h2 {
            margin: 0 0 8px 0;
            font-size: 1.45rem;
            color: #f0f6fc;
            font-weight: 650;
            line-height: 1.3;
        }
        .cr-hero p {
            margin: 0;
            color: #9da7b3;
            font-size: 0.96rem;
            line-height: 1.55;
        }
        .cr-card {
            background-color: #161b22;
            border: 1px solid #30363d;
            border-radius: 10px;
            padding: 18px 20px;
            transition: border-color 0.15s ease;
            overflow-wrap: anywhere;
            word-break: break-word;
            line-height: 1.5;
        }
        .cr-card:hover {
            border-color: #58a6ff;
        }
        .cr-metric-card {
            min-height: 108px;
            display: flex;
            flex-direction: column;
            justify-content: space-between;
        }
        .cr-action-card {
            min-height: 124px;
            margin-bottom: 10px;
        }
        .cr-metric-label {
            font-size: 0.8rem;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            color: #9da7b3;
            margin-bottom: 8px;
            line-height: 1.35;
        }
        .cr-metric-value {
            font-size: 1.55rem;
            font-weight: 700;
            color: #f0f6fc;
            line-height: 1.25;
        }
        .cr-badge-row {
            display: flex;
            flex-wrap: wrap;
            gap: 8px;
            margin-bottom: 12px;
        }
        .cr-badge {
            display: inline-block;
            padding: 3px 10px;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 600;
            border: 1px solid #30363d;
            background-color: #21262d;
            color: #e6edf3;
            max-width: 100%;
            overflow-wrap: anywhere;
        }
        .cr-sev-critical { background: rgba(248,81,73,0.16); border-color: #f85149; color: #ff7b72; }
        .cr-sev-high { background: rgba(219,109,40,0.16); border-color: #db6d28; color: #ffa657; }
        .cr-sev-medium { background: rgba(210,153,34,0.16); border-color: #d29922; color: #e3b341; }
        .cr-sev-low { background: rgba(56,139,253,0.16); border-color: #388bfd; color: #79c0ff; }
        .cr-sev-ok { background: rgba(46,160,67,0.16); border-color: #2ea043; color: #7ee787; }
        .cr-ide-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-wrap: wrap;
            gap: 8px;
            background: #161b22;
            border: 1px solid #30363d;
            border-bottom: none;
            border-radius: 8px 8px 0 0;
            padding: 10px 16px;
            font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
            font-size: 0.85rem;
            color: #c9d1d9;
            overflow-wrap: anywhere;
        }
        textarea[aria-label="Source Code"] {
            font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace !important;
            font-size: 0.88rem !important;
            line-height: 1.55 !important;
            padding: 14px !important;
            background-color: #0d1117 !important;
            border: 1px solid #30363d !important;
            border-radius: 0 0 8px 8px !important;
        }
        .cr-issue-block {
            margin: 10px 0;
            line-height: 1.6;
            color: #e6edf3;
            font-size: 0.94rem;
            overflow-wrap: anywhere;
        }
        @media (max-width: 900px) {
            .block-container {
                padding: 1.25rem 1rem 2.5rem 1rem;
            }
            [data-testid="stHorizontalBlock"] {
                flex-wrap: wrap !important;
                gap: 12px !important;
            }
            [data-testid="column"] {
                min-width: 100% !important;
                flex: 1 1 100% !important;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_top_navbar(
    page_title: str, backend_ok: bool, username: str | None = None
) -> None:
    """Render top navigation bar with active title, status pill, and profile area."""
    status_text = "FastAPI Online" if backend_ok else "Backend Offline"
    status_style = (
        ""
        if backend_ok
        else 'style="background:rgba(248,81,73,0.14);border-color:rgba(248,81,73,0.4);color:#ff7b72;"'
    )
    user_label = f"@{html.escape(username)}" if username else "Developer Workspace"
    st.markdown(
        f"""
        <div class="cr-topbar">
            <div class="cr-topbar-title">{html.escape(page_title)}</div>
            <div class="cr-topbar-meta">
                <span class="cr-status-pill" {status_style}>● {status_text}</span>
                <span>{user_label}</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _normalize_multiline_code(code: str) -> str:
    """Decode escaped newlines only when the payload arrived as a single-line escaped string."""
    return normalize_multiline_code(code)


def _build_line_replacement_preview(
    original_code: str, findings: list[dict[str, Any]]
) -> str | None:
    """Apply validated, non-overlapping suggestions to build a diff preview."""
    return build_suggested_code(original_code, findings)


def _highlight_code_line(line: str, language: str = "python") -> str:
    """Syntax-highlight a single source line safely for HTML embedding."""
    if not line:
        return "&nbsp;"
    expanded = line.replace("\t", "    ")
    highlighted = highlight(expanded, _get_lexer(language), _PYGMENTS_FORMATTER)
    return highlighted.rstrip("\n")


def render_code_viewer(
    code: str, filename: str = "snippet.py", language: str = "python"
) -> None:
    """Render a read-only IDE-style syntax-highlighted code block with line numbers."""
    normalized = _normalize_multiline_code(code)
    st.caption(f"{filename} · {len(normalized.splitlines()) or 1} lines · {language}")
    st.code(normalized, language=language, line_numbers=True, wrap_lines=False)


def normalize_report_fields(
    data: dict[str, Any], default_file: str = "snippet.py"
) -> tuple[str, list[dict[str, Any]], str, str]:
    """Extract (summary, findings, original_code, improved_code) uniformly across endpoints."""
    summary = str(data.get("summary", ""))
    original_code = str(data.get("original_code") or "")
    if "issues" in data and "total_findings" not in data:
        findings = list(data.get("issues", []))
        improved = str(data.get("corrected_code") or data.get("improved_code") or "")
    elif "before_after" in data:
        findings = list(data.get("confirmed_issues", [])) + list(
            data.get("possible_improvements", [])
        )
        ba = data.get("before_after") or {}
        original_code = str(ba.get("original_code") or original_code)
        improved = str(ba.get("suggested_code") or data.get("corrected_code") or "")
    else:
        findings = list(data.get("findings", []))
        improved = str(data.get("corrected_code") or data.get("improved_code") or "")

    for f in findings:
        if not f.get("file_name"):
            f["file_name"] = default_file
    return summary, findings, original_code, improved


def render_review_summary_bar(
    data: dict[str, Any],
    findings: list[dict[str, Any]],
    summary: str,
    key_prefix: str = "global",
) -> tuple[str, str]:
    """Render top review summary bar + severity/category filters."""
    score = data.get("quality_score", "—")
    counts = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0}
    categories: set[str] = set()
    for f in findings:
        sev = str(f.get("severity", ""))
        if sev in counts:
            counts[sev] += 1
        if f.get("category"):
            categories.add(str(f["category"]))

    c1, c2, c3, c4, c5, c6 = st.columns(6)
    cards = [
        (c1, "Quality Score", f"{score} / 100", "#58a6ff"),
        (c2, "Total Issues", str(len(findings)), "#f0f6fc"),
        (c3, "Critical", str(counts["Critical"]), "#ff7b72"),
        (c4, "High", str(counts["High"]), "#ffa657"),
        (c5, "Medium", str(counts["Medium"]), "#e3b341"),
        (c6, "Low", str(counts["Low"]), "#79c0ff"),
    ]
    for col, label, val, color in cards:
        with col:
            st.markdown(
                f'<div class="cr-card cr-metric-card" style="min-height:92px;padding:14px 16px;">'
                f'<div class="cr-metric-label">{label}</div>'
                f'<div class="cr-metric-value" style="font-size:1.35rem;color:{color};">{val}</div>'
                f"</div>",
                unsafe_allow_html=True,
            )

    st.write("")
    if summary:
        st.info(f"**Review Summary:** {summary}")
    if data.get("ai_analysis_status") == "degraded":
        limitations = data.get("analysis_limitations")
        detail = ""
        if isinstance(limitations, list):
            detail = next(
                (
                    str(item)
                    for item in limitations
                    if "AI analysis unavailable or malformed" in str(item)
                ),
                "",
            )
        warning = (
            "AI code suggestions are unavailable; this report contains static "
            "analysis only. Check the Streamlit Cloud OPENAI_API_KEY and model access."
        )
        if detail:
            warning = f"{warning} {detail}"
        st.warning(warning)

    analysis_checks = data.get("analysis_checks")
    if isinstance(analysis_checks, list) and analysis_checks:
        completed_count = sum(
            isinstance(check, dict) and check.get("status") == "completed"
            for check in analysis_checks
        )
        unavailable_count = sum(
            isinstance(check, dict)
            and check.get("status") in {"unavailable", "degraded"}
            for check in analysis_checks
        )
        skipped_count = sum(
            isinstance(check, dict) and check.get("status") == "skipped"
            for check in analysis_checks
        )
        status_summary = (
            f"{completed_count} completed · {unavailable_count} unavailable"
        )
        if skipped_count:
            status_summary += f" · {skipped_count} skipped"
        with st.expander(f"Analysis checks — {status_summary}", expanded=False):
            for check in analysis_checks:
                if not isinstance(check, dict):
                    continue
                name = str(check.get("name") or "Unnamed check")
                status = str(check.get("status") or "unknown")
                tools_value = check.get("tools")
                tools = (
                    ", ".join(str(tool) for tool in tools_value)
                    if isinstance(tools_value, list)
                    else ""
                )
                detail = str(check.get("detail") or "")
                st.markdown(
                    f"**{html.escape(name)}** · `{html.escape(status)}`"
                    + (f" · {html.escape(tools)}" if tools else "")
                )
                if detail:
                    st.caption(detail)

    f_col1, f_col2 = st.columns(2)
    with f_col1:
        sev_filter = st.selectbox(
            "Filter by Severity",
            ["All", "Critical", "High", "Medium", "Low"],
            key=f"{key_prefix}_sev_filter",
        )
    with f_col2:
        cat_filter = st.selectbox(
            "Filter by Category",
            ["All", *sorted(categories)],
            key=f"{key_prefix}_cat_filter",
        )
    return sev_filter, cat_filter


_GROUP_ORDER = (
    "Actual Bugs",
    "Security Vulnerabilities",
    "Performance Issues",
    "Code Quality / Suggestions",
)


def _resolve_finding_group(item: dict[str, Any]) -> str:
    explicit = item.get("finding_group")
    if isinstance(explicit, str) and explicit in _GROUP_ORDER:
        return explicit
    cat = str(item.get("category", "")).strip().lower()
    if cat in {"actual bugs", "actual bug", "syntax error", "logical bug", "runtime error", "edge case"}:
        return "Actual Bugs"
    if cat in {"security", "security vulnerabilities", "security vulnerability"}:
        return "Security Vulnerabilities"
    if cat in {"performance", "performance issues", "performance issue"}:
        return "Performance Issues"
    return "Code Quality / Suggestions"


def render_detailed_findings(
    findings: list[dict[str, Any]],
    *,
    sev_filter: str,
    cat_filter: str,
    default_file: str,
    jump_state_key: str,
    language: str = "python",
) -> None:
    """Render detailed line-by-line issue cards grouped by classification with Jump-to-Line and Copy buttons."""
    st.caption(
        "Findings are evidence-based signals, not an exhaustive guarantee that all bugs were found."
    )
    filtered = [
        f
        for f in findings
        if (sev_filter == "All" or f.get("severity") == sev_filter)
        and (cat_filter == "All" or f.get("category") == cat_filter)
    ]

    if not filtered:
        st.success("No issues match the selected filters.")
        return

    grouped: dict[str, list[dict[str, Any]]] = {group: [] for group in _GROUP_ORDER}
    for item in filtered:
        grouped[_resolve_finding_group(item)].append(item)

    ordered_items: list[tuple[str, dict[str, Any]]] = []
    for group_name in _GROUP_ORDER:
        for item in grouped[group_name]:
            ordered_items.append((group_name, item))

    last_group: str | None = None
    for idx, (group_name, item) in enumerate(ordered_items, start=1):
        if group_name != last_group:
            st.markdown(f"#### {group_name} ({len(grouped[group_name])})")
            last_group = group_name
        sev = str(item.get("severity", "Low"))
        cat = str(item.get("category", "General"))
        fname = str(item.get("file_name") or default_file)
        line = item.get("line_number")
        end_line = item.get("end_line_number")
        if line is not None and end_line is not None and end_line > line:
            line_text = f"Lines {line}–{end_line}"
        elif line is not None:
            line_text = f"Line {line}"
        else:
            line_text = "File-wide"

        sev_cls = f"cr-sev-{sev.lower()}"
        source_badge = (
            f'<span class="cr-badge">{html.escape(str(item["source"]))}</span>'
            if item.get("source")
            else ""
        )
        verification = item.get("ai_verification")
        if verification == "Confirmed":
            confidence_label = "Confirmed by AI"
        elif verification == "Disputed":
            confidence_label = "Disputed by AI"
        elif verification == "AI Suggestion":
            confidence_label = "Potential risk · AI suggestion"
        elif verification == "Potential Risk" or not item.get("confirmed", True):
            confidence_label = "Potential risk · static pattern"
        elif verification == "Not Assessed":
            confidence_label = "Static finding · AI not assessed"
        else:
            confidence_label = ""
        confidence_badge = (
            f'<span class="cr-badge">{html.escape(confidence_label)}</span>'
            if confidence_label
            else ""
        )

        with st.expander(
            f"#{idx} [{sev}] {cat} · {fname} ({line_text})", expanded=(idx == 1)
        ):
            st.markdown(
                f'<div class="cr-badge-row">'
                f'<span class="cr-badge {sev_cls}">{html.escape(sev)}</span>'
                f'<span class="cr-badge">{html.escape(cat)}</span>'
                f"{source_badge}"
                f"{confidence_badge}"
                f'<span class="cr-badge">{html.escape(fname)} · {line_text}</span>'
                f"</div>",
                unsafe_allow_html=True,
            )

            if item.get("original_code_snippet"):
                st.markdown("**Original Problematic Code:**")
                st.code(item["original_code_snippet"], language=language)

            st.markdown(
                f'<div class="cr-issue-block"><b>What is wrong:</b> {html.escape(str(item.get("explanation", "")))}</div>',
                unsafe_allow_html=True,
            )
            if item.get("why_is_it_wrong"):
                st.markdown(
                    f'<div class="cr-issue-block"><b>Why it is wrong:</b> {html.escape(str(item["why_is_it_wrong"]))}</div>',
                    unsafe_allow_html=True,
                )

            st.markdown(
                f'<div class="cr-issue-block"><b>What should be changed:</b> {html.escape(str(item.get("suggested_fix", "")))}</div>',
                unsafe_allow_html=True,
            )

            if item.get("suggested_replacement_code"):
                st.markdown("**Suggested Replacement Code** *(use copy icon on the right)*:")
                st.code(
                    _normalize_multiline_code(str(item["suggested_replacement_code"])),
                    language=language,
                )
            else:
                st.caption("Suggested replacement snippet not available for this finding.")

            if item.get("why_replacement_is_better"):
                st.markdown(
                    f'<div class="cr-issue-block"><b>Why replacement is correct:</b> {html.escape(str(item["why_replacement_is_better"]))}</div>',
                    unsafe_allow_html=True,
                )

            if item.get("disagreement_note"):
                st.warning(f"AI Disagreement Note: {item['disagreement_note']}")

            if line is not None:
                if st.button(
                    f"Jump to Line {line} in Comparison",
                    key=f"{jump_state_key}_jump_{idx}_{line}",
                ):
                    st.session_state[jump_state_key] = int(line)
                    st.rerun()


def render_side_by_side_comparison(
    *,
    original_code: str,
    improved_code: str,
    findings: list[dict[str, Any]],
    focus_line: int | None = None,
    language: str = "python",
) -> None:
    """Render side-by-side Before/After comparison with line highlighting, scroll, and copy."""
    original_code = _normalize_multiline_code(original_code)
    improved_code = _normalize_multiline_code(improved_code)

    if not original_code.strip():
        if improved_code.strip():
            st.caption(
                "Original source code was not stored in this older saved report. "
                "Showing the suggested fixed code below (re-run the review to view full side-by-side diff)."
            )
            st.code(improved_code, language=language)
        else:
            st.info("Original source code is not available for this saved report.")
        return

    has_full_fix = bool(
        improved_code.strip() and improved_code.strip() != original_code.strip()
    )
    is_patch_preview = False
    if not has_full_fix:
        patch_preview = _build_line_replacement_preview(original_code, findings)
        if patch_preview is None:
            snippets = [
                f for f in findings if f.get("suggested_replacement_code")
            ]
            fix_notes = [f for f in findings if f.get("suggested_fix")]
            if snippets or fix_notes:
                st.warning(
                    "Corrected full file matches original or could not be automatically assembled from the detected line ranges. "
                    "Showing the original source and individual suggested fixes below instead of duplicating identical code."
                )
            else:
                st.info(
                    "No complete corrected file or safely applicable replacement "
                    "suggestions were returned. Showing the original source only; "
                    "no correction has been inferred."
                )
            st.code(original_code, language=language, line_numbers=True, wrap_lines=False)
            if snippets:
                original_lines = original_code.splitlines()
                for idx, item in enumerate(snippets, start=1):
                    ln = item.get("line_number")
                    lbl = f"Line {ln}" if ln is not None else f"Snippet #{idx}"
                    before = _normalize_multiline_code(
                        str(item.get("original_code_snippet") or "")
                    )
                    if not before and isinstance(ln, int) and not isinstance(ln, bool):
                        end_ln = item.get("end_line_number") or ln
                        if (
                            isinstance(end_ln, int)
                            and not isinstance(end_ln, bool)
                            and 1 <= ln <= end_ln <= len(original_lines)
                        ):
                            before = "\n".join(original_lines[ln - 1 : end_ln])

                    replacement = _normalize_multiline_code(
                        str(item["suggested_replacement_code"])
                    )
                    st.markdown(f"**{lbl} — Suggested Replacement Comparison:**")
                    if before and before.strip() != replacement.strip():
                        render_side_by_side_comparison(
                            original_code=before,
                            improved_code=replacement,
                            findings=[],
                            language=language,
                        )
                    else:
                        st.code(
                            replacement,
                            language=language,
                            line_numbers=True,
                            wrap_lines=False,
                        )
            else:
                fix_notes = [f for f in findings if f.get("suggested_fix")]
                if fix_notes:
                    st.markdown("**Individual Fix Suggestions:**")
                    for idx, item in enumerate(fix_notes, start=1):
                        ln = item.get("line_number")
                        lbl = f"Line {ln}" if ln is not None else f"Finding #{idx}"
                        cat = str(item.get("category") or "Suggestion")
                        fix_text = str(item.get("suggested_fix") or "").strip()
                        st.markdown(f"- **{lbl} ({cat})**: {fix_text}")
            return

        improved_code = patch_preview
        has_full_fix = True
        is_patch_preview = True
        st.caption(
            "A complete corrected file was not returned. This red/green comparison "
            "applies only the available line-level suggestions; review before using it."
        )

    orig_lines = original_code.splitlines()
    impr_lines = improved_code.splitlines()

    # Map severity per original line
    line_severity: dict[int, str] = {}
    for f in findings:
        ln = f.get("line_number")
        end_ln = f.get("end_line_number") or ln
        sev = str(f.get("severity", "Medium"))
        if isinstance(ln, int) and ln >= 1:
            for cur in range(ln, int(end_ln) + 1):
                if cur not in line_severity or sev in {"Critical", "High"}:
                    line_severity[cur] = sev

    matcher = difflib.SequenceMatcher(
        None, orig_lines, impr_lines, autojunk=False
    )
    aligned_rows: list[tuple[int | None, str, str, int | None, str, str]] = []
    additions = 0
    deletions = 0

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                ln_l = i1 + offset + 1
                ln_r = j1 + offset + 1
                sev = line_severity.get(ln_l)
                l_state = "warn" if sev in {"Medium", "Low"} else ("err" if sev in {"Critical", "High"} else "eq")
                aligned_rows.append((ln_l, orig_lines[i1 + offset], l_state, ln_r, impr_lines[j1 + offset], "eq"))
        else:
            left_slice = orig_lines[i1:i2]
            right_slice = impr_lines[j1:j2]
            deletions += len(left_slice)
            additions += len(right_slice)
            span = max(len(left_slice), len(right_slice))
            for k in range(span):
                ln_l = (i1 + k + 1) if k < len(left_slice) else None
                txt_l = left_slice[k] if k < len(left_slice) else ""
                l_state = "err" if ln_l is not None else "empty"

                ln_r = (j1 + k + 1) if k < len(right_slice) else None
                txt_r = right_slice[k] if k < len(right_slice) else ""
                r_state = "add" if ln_r is not None else "empty"
                aligned_rows.append((ln_l, txt_l, l_state, ln_r, txt_r, r_state))

    left_rows_html: list[str] = []
    right_rows_html: list[str] = []
    for row_index, (ln_l, txt_l, l_state, ln_r, txt_r, r_state) in enumerate(
        aligned_rows
    ):
        is_focus = focus_line is not None and ln_l == focus_line
        focus_class = " is-focus" if is_focus else ""
        l_state_class = {
            "err": "diff-removed",
            "warn": "diff-warning",
            "empty": "diff-empty",
        }.get(l_state, "diff-unchanged")
        r_state_class = {
            "add": "diff-added",
            "empty": "diff-empty",
        }.get(r_state, "diff-unchanged")
        l_num_str = str(ln_l) if ln_l is not None else ""
        r_num_str = str(ln_r) if ln_r is not None else ""
        l_sym = "-" if l_state == "err" else "!" if l_state == "warn" else ""
        r_sym = "+" if r_state == "add" else ""
        l_code_html = (
            _highlight_code_line(txt_l, language) if ln_l is not None else "&nbsp;"
        )
        r_code_html = (
            _highlight_code_line(txt_r, language) if ln_r is not None else "&nbsp;"
        )
        left_id = f' id="orig-line-{ln_l}"' if ln_l is not None else ""

        left_rows_html.append(
            f'<div class="diff-line {l_state_class}{focus_class}"{left_id}>'
            f'<span class="diff-line-number">{l_num_str}</span>'
            f'<span class="diff-marker">{l_sym}</span>'
            f'<code class="diff-code">{l_code_html}</code>'
            "</div>"
        )
        right_rows_html.append(
            f'<div class="diff-line {r_state_class}{focus_class}" '
            f'id="after-row-{row_index}">'
            f'<span class="diff-line-number">{r_num_str}</span>'
            f'<span class="diff-marker">{r_sym}</span>'
            f'<code class="diff-code">{r_code_html}</code>'
            "</div>"
        )

    copy_btn_html = ""
    copy_payload_script = ""
    if has_full_fix:
        copy_button_label = (
            "Copy Patch Preview" if is_patch_preview else "Copy Full Corrected Code"
        )
        safe_json_payload = json.dumps(improved_code).replace("</", "<\\/")
        copy_btn_html = (
            '<button id="copy-full-btn" type="button" '
            'style="background:#238636;color:#ffffff;border:1px solid #2ea043;border-radius:6px;padding:5px 14px;font-size:12px;cursor:pointer;font-weight:600;">'
            f"{copy_button_label}</button>"
        )
        copy_payload_script = (
            f'<script type="application/json" id="cr-copy-payload">{safe_json_payload}</script>'
            "<script>"
            "var btn = document.getElementById('copy-full-btn');"
            "if (btn) {"
            "  btn.addEventListener('click', function() {"
            "    var raw = JSON.parse(document.getElementById('cr-copy-payload').textContent);"
            "    navigator.clipboard.writeText(raw).then(function() {"
            "      btn.innerText = 'Copied!';"
            f"      setTimeout(function() {{ btn.innerText = '{copy_button_label}'; }}, 1500);"
            "    });"
            "  });"
            "}"
            "</script>"
        )

    content_height = min(max(len(aligned_rows) * 28, 132), 532)
    frame_height = content_height + 108
    focus_scroll_js = ""
    if focus_line is not None:
        focus_scroll_js = (
            f'var focus=document.getElementById("orig-line-{focus_line}");'
            'if(focus){left.scrollTop=focus.offsetTop;}'
        )
    scroll_js = f"""
    <script>
      (function() {{
        var left = document.getElementById("cr-left-scroll");
        var right = document.getElementById("cr-right-scroll");
        if (!left || !right) return;
        var syncing = false;
        function sync(source, target) {{
          if (syncing) return;
          syncing = true;
          target.scrollTop = source.scrollTop;
          requestAnimationFrame(function() {{ syncing = false; }});
        }}
        left.addEventListener("scroll", function() {{ sync(left, right); }});
        right.addEventListener("scroll", function() {{ sync(right, left); }});
        {focus_scroll_js}
      }})();
    </script>
    """
    panel_html = f"""
    <!DOCTYPE html>
    <html>
    <head>
      <meta charset="utf-8" />
      <style>
        * {{ box-sizing: border-box; }}
        html, body {{ width: 100%; margin: 0; padding: 0; background: transparent; }}
        body {{ overflow: hidden; color: #e6edf3; }}
        .diff-shell {{ width: 100%; overflow: hidden; background: #0d1117; border: 1px solid #30363d; border-radius: 10px; font-family: system-ui,-apple-system,sans-serif; }}
        .diff-toolbar {{ display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 10px 16px; background: #161b22; border-bottom: 1px solid #30363d; font-size: 12.5px; }}
        .diff-legend {{ display: flex; align-items: center; flex-wrap: wrap; gap: 10px; }}
        .diff-viewport {{ width: 100%; overflow-x: auto; overflow-y: hidden; -webkit-overflow-scrolling: touch; overscroll-behavior-x: contain; }}
        .diff-columns {{ display: flex; width: 100%; min-width: 640px; }}
        .diff-panel {{ flex: 1 1 0; width: 50%; min-width: 0; overflow: hidden; background: #0d1117; }}
        .diff-panel + .diff-panel {{ border-left: 1px solid #30363d; }}
        .diff-panel-title {{ height: 36px; padding: 9px 14px; overflow: hidden; background: #161b22; border-bottom: 1px solid #30363d; color: #8b949e; font-size: 12px; font-weight: 600; text-overflow: ellipsis; white-space: nowrap; }}
        .diff-content {{ width: 100%; min-width: 0; height: {content_height}px; overflow: auto; overscroll-behavior: contain; scrollbar-gutter: stable; font-family: 'JetBrains Mono','Fira Code',ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; font-size: 13.5px; line-height: 22px; }}
        .diff-line {{ display: grid; grid-template-columns: 44px 24px max-content; width: max-content; min-width: 100%; height: 28px; color: #e6edf3; }}
        .diff-line:hover {{ filter: brightness(1.12); }}
        .diff-line-number {{ position: sticky; left: 0; z-index: 1; width: 44px; padding: 4px 8px; background: #0d1117; color: #6e7681; text-align: right; user-select: none; }}
        .diff-marker {{ position: sticky; left: 44px; z-index: 1; width: 24px; padding: 4px 2px; background: #0d1117; color: #8b949e; text-align: center; font-weight: 700; user-select: none; }}
        .diff-code {{ display: block; min-width: 100%; padding: 4px 12px; color: inherit; white-space: pre; font: inherit; }}
        .diff-removed {{ background: rgba(248, 81, 73, 0.36); }}
        .diff-removed .diff-line-number, .diff-removed .diff-marker {{ background: rgba(248, 81, 73, 0.46); }}
        .diff-removed .diff-marker {{ color: #ff7b72; }}
        .diff-removed .diff-code {{ border-left: 3px solid #f85149; }}
        .diff-added {{ background: rgba(46, 160, 67, 0.36); }}
        .diff-added .diff-line-number, .diff-added .diff-marker {{ background: rgba(46, 160, 67, 0.46); }}
        .diff-added .diff-marker {{ color: #7ee787; }}
        .diff-added .diff-code {{ border-left: 3px solid #3fb950; }}
        .diff-warning {{ background: rgba(210, 153, 34, 0.24); }}
        .diff-warning .diff-line-number, .diff-warning .diff-marker {{ background: rgba(210, 153, 34, 0.34); }}
        .diff-warning .diff-marker {{ color: #e3b341; }}
        .diff-empty {{ background: rgba(22, 27, 34, 0.7); }}
        .is-focus {{ outline: 1px solid #58a6ff; outline-offset: -1px; }}
        ::-webkit-scrollbar {{ width: 8px; height: 8px; }}
        ::-webkit-scrollbar-track {{ background: #0d1117; }}
        ::-webkit-scrollbar-thumb {{ background: #30363d; border-radius: 4px; }}
      </style>
    </head>
    <body>
    <div class="diff-shell">
      <div class="diff-toolbar">
        <div class="diff-legend">
          <span style="background:rgba(46,160,67,0.16);border:1px solid rgba(46,160,67,0.4);color:#7ee787;padding:2px 8px;border-radius:999px;font-weight:600;">+{additions} additions</span>
          <span style="background:rgba(248,81,73,0.16);border:1px solid rgba(248,81,73,0.4);color:#ff7b72;padding:2px 8px;border-radius:999px;font-weight:600;">−{deletions} deletions</span>
          <span style="color:#30363d;">|</span>
          <span style="color:#ff7b72;">- Removed</span>
          <span style="color:#e3b341;">! Warning</span>
          <span style="color:#7ee787;">+ Suggested Fix</span>
          <span style="color:#8b949e;">({html.escape(language)})</span>
        </div>
        <div>{copy_btn_html}</div>
      </div>
      <div class="diff-viewport">
        <div class="diff-columns">
          <section class="diff-panel">
            <div class="diff-panel-title">
                <span style="color:#ff7b72;margin-right:6px;">●</span>Original Code
            </div>
            <div id="cr-left-scroll" class="diff-content">
              {"".join(left_rows_html)}
            </div>
          </section>
          <section class="diff-panel">
            <div class="diff-panel-title">
                <span style="color:#7ee787;margin-right:6px;">●</span>
                {"Suggested Patch Preview" if is_patch_preview else "Suggested Fixed Code"}
                <span style="font-weight:400;color:#6e7681;">
                  {"(Line-Level Suggestions — Not a Complete Fix)" if is_patch_preview else "(Preview — Not Auto-Applied)"}
                </span>
            </div>
            <div id="cr-right-scroll" class="diff-content">
              {"".join(right_rows_html)}
            </div>
          </section>
        </div>
      </div>
    </div>
    {copy_payload_script}
    {scroll_js}
    </body>
    </html>
    """
    components.html(panel_html, height=frame_height, scrolling=False)
