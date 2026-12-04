"""Reusable UI components for CodeReviewer AI's developer-tool frontend."""

import difflib
import html
import json
from typing import Any

from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import PythonLexer, get_lexer_by_name
from pygments.util import ClassNotFound
import streamlit as st
import streamlit.components.v1 as components

_PYGMENTS_FORMATTER = HtmlFormatter(
    nowrap=True,
    noclasses=True,
    style="github-dark",
)
_PYTHON_LEXER = PythonLexer()


def _get_lexer(language: str = "python") -> object:
    try:
        return get_lexer_by_name(language.lower(), stripall=False)
    except ClassNotFound:
        return _PYTHON_LEXER


def inject_global_styles() -> None:
    """Inject refined SaaS developer-tool CSS into Streamlit."""
    st.markdown(
        """
        <style>
        .block-container {
            padding-top: 1.25rem;
            padding-bottom: 2.5rem;
            max-width: 1280px;
        }
        section[data-testid="stSidebar"] {
            background-color: #0b0f17;
            border-right: 1px solid #21262d;
        }
        .cr-brand {
            display: flex;
            align-items: center;
            gap: 10px;
            padding: 6px 4px 16px 4px;
            border-bottom: 1px solid #21262d;
            margin-bottom: 14px;
        }
        .cr-brand-name {
            font-size: 1.05rem;
            font-weight: 700;
            color: #f0f6fc;
            letter-spacing: -0.02em;
        }
        .cr-brand-tag {
            font-size: 0.7rem;
            color: #79c0ff;
            background: rgba(56, 139, 253, 0.14);
            border: 1px solid rgba(56, 139, 253, 0.35);
            border-radius: 999px;
            padding: 1px 7px;
        }
        .cr-topbar {
            display: flex;
            align-items: center;
            justify-content: space-between;
            background: linear-gradient(180deg, #161b22 0%, #11161d 100%);
            border: 1px solid #30363d;
            border-radius: 10px;
            padding: 12px 18px;
            margin-bottom: 18px;
        }
        .cr-topbar-title {
            font-size: 1.15rem;
            font-weight: 600;
            color: #f0f6fc;
        }
        .cr-topbar-meta {
            display: flex;
            align-items: center;
            gap: 10px;
            font-size: 0.8rem;
            color: #8b949e;
        }
        .cr-status-pill {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            padding: 3px 10px;
            border-radius: 999px;
            background: rgba(46, 160, 67, 0.14);
            border: 1px solid rgba(46, 160, 67, 0.4);
            color: #7ee787;
            font-weight: 500;
        }
        .cr-hero {
            background: linear-gradient(135deg, #161b22 0%, #121a28 100%);
            border: 1px solid #30363d;
            border-radius: 12px;
            padding: 22px 24px;
            margin-bottom: 18px;
        }
        .cr-hero h2 {
            margin: 0 0 6px 0;
            font-size: 1.4rem;
            color: #f0f6fc;
            font-weight: 650;
        }
        .cr-hero p {
            margin: 0;
            color: #8b949e;
            font-size: 0.92rem;
        }
        .cr-card {
            background-color: #161b22;
            border: 1px solid #30363d;
            border-radius: 10px;
            padding: 16px 18px;
            transition: border-color 0.15s ease, transform 0.15s ease;
        }
        .cr-card:hover {
            border-color: #58a6ff;
        }
        .cr-metric-label {
            font-size: 0.78rem;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            color: #8b949e;
            margin-bottom: 6px;
        }
        .cr-metric-value {
            font-size: 1.55rem;
            font-weight: 700;
            color: #f0f6fc;
        }
        .cr-badge {
            display: inline-block;
            padding: 2px 9px;
            border-radius: 999px;
            font-size: 0.74rem;
            font-weight: 600;
            border: 1px solid #30363d;
            background-color: #21262d;
            color: #e6edf3;
            margin-right: 6px;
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
            background: #161b22;
            border: 1px solid #30363d;
            border-bottom: none;
            border-radius: 8px 8px 0 0;
            padding: 8px 14px;
            font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
            font-size: 0.82rem;
            color: #c9d1d9;
        }
        textarea[aria-label="Python Source Code"] {
            font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace !important;
            font-size: 0.86rem !important;
            line-height: 1.5 !important;
            background-color: #0d1117 !important;
            border: 1px solid #30363d !important;
            border-radius: 0 0 8px 8px !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_top_navbar(page_title: str, backend_ok: bool) -> None:
    """Render top navigation bar with active title, status pill, and profile area."""
    status_text = "FastAPI Online" if backend_ok else "Backend Offline"
    status_style = (
        ""
        if backend_ok
        else 'style="background:rgba(248,81,73,0.14);border-color:rgba(248,81,73,0.4);color:#ff7b72;"'
    )
    st.markdown(
        f"""
        <div class="cr-topbar">
            <div class="cr-topbar-title">{html.escape(page_title)}</div>
            <div class="cr-topbar-meta">
                <span class="cr-status-pill" {status_style}>● {status_text}</span>
                <span>Python Workspace</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _normalize_multiline_code(code: str) -> str:
    """Decode escaped newlines only when the payload arrived as a single-line escaped string."""
    if not code:
        return ""
    if "\n" not in code and "\\n" in code:
        return code.replace("\\r\\n", "\n").replace("\\n", "\n").replace("\\t", "\t")
    return code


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
    lines = code.splitlines() or [""]
    rows = []
    for idx, line in enumerate(lines, start=1):
        rows.append(
            f'<div style="display:flex;padding:1px 10px;">'
            f'<span style="width:42px;flex-shrink:0;color:#6e7681;text-align:right;padding-right:12px;user-select:none;">{idx}</span>'
            f'<span style="white-space:pre;overflow-x:auto;">{_highlight_code_line(line, language)}</span>'
            f"</div>"
        )
    html_block = (
        f'<div style="background:#0d1117;border:1px solid #30363d;border-radius:8px;overflow:hidden;margin-bottom:12px;">'
        f'<div style="background:#161b22;border-bottom:1px solid #30363d;padding:7px 14px;font-size:0.8rem;color:#8b949e;'
        f'font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;">{html.escape(filename)} · {len(lines)} lines · {html.escape(language)}</div>'
        f'<div style="max-height:300px;overflow:auto;padding:8px 0;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:0.82rem;line-height:1.45;color:#e6edf3;">'
        f'{"".join(rows)}'
        f"</div></div>"
    )
    st.markdown(html_block, unsafe_allow_html=True)


def normalize_report_fields(
    data: dict[str, Any], default_file: str = "snippet.py"
) -> tuple[str, list[dict[str, Any]], str, str]:
    """Extract (summary, findings, original_code, improved_code) uniformly across endpoints."""
    summary = str(data.get("summary", ""))
    original_code = str(data.get("original_code") or "")
    if "issues" in data and "total_findings" not in data:
        findings = list(data.get("issues", []))
        improved = str(data.get("improved_code") or "")
    elif "before_after" in data:
        findings = list(data.get("confirmed_issues", [])) + list(
            data.get("possible_improvements", [])
        )
        ba = data.get("before_after") or {}
        original_code = str(ba.get("original_code") or original_code)
        improved = str(ba.get("suggested_code") or "")
    else:
        findings = list(data.get("findings", []))
        improved = str(data.get("improved_code") or "")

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
                f'<div class="cr-card" style="padding:12px 14px;">'
                f'<div class="cr-metric-label">{label}</div>'
                f'<div class="cr-metric-value" style="font-size:1.3rem;color:{color};">{val}</div>'
                f"</div>",
                unsafe_allow_html=True,
            )

    if summary:
        st.info(f"**Review Summary:** {summary}")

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


def render_detailed_findings(
    findings: list[dict[str, Any]],
    *,
    sev_filter: str,
    cat_filter: str,
    default_file: str,
    jump_state_key: str,
    language: str = "python",
) -> None:
    """Render detailed line-by-line issue cards with Jump-to-Line and Copy buttons."""
    filtered = [
        f
        for f in findings
        if (sev_filter == "All" or f.get("severity") == sev_filter)
        and (cat_filter == "All" or f.get("category") == cat_filter)
    ]

    if not filtered:
        st.success("No issues match the selected filters.")
        return

    for idx, item in enumerate(filtered, start=1):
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

        with st.expander(
            f"#{idx} [{sev}] {cat} · {fname} ({line_text})", expanded=(idx == 1)
        ):
            st.markdown(
                f'<span class="cr-badge {sev_cls}">{html.escape(sev)}</span>'
                f'<span class="cr-badge">{html.escape(cat)}</span>'
                f"{source_badge}"
                f'<span class="cr-badge">{html.escape(fname)} · {line_text}</span>',
                unsafe_allow_html=True,
            )
            st.write("")

            if item.get("original_code_snippet"):
                st.markdown("**Original Problematic Code:**")
                st.code(item["original_code_snippet"], language=language)

            st.markdown(f"**What is wrong:** {item.get('explanation', '')}")
            if item.get("why_is_it_wrong"):
                st.markdown(f"**Why it is wrong:** {item['why_is_it_wrong']}")

            st.markdown(f"**What should be changed:** {item.get('suggested_fix', '')}")

            if item.get("suggested_replacement_code"):
                st.markdown("**Suggested Replacement Code** *(use copy icon on the right)*:")
                st.code(
                    _normalize_multiline_code(str(item["suggested_replacement_code"])),
                    language=language,
                )
            else:
                st.caption("**Suggested Replacement Code:** Suggested fix not available.")

            if item.get("why_replacement_is_better"):
                st.markdown(
                    f"**Why replacement is correct:** {item['why_replacement_is_better']}"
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
    if not improved_code.strip():
        improved_code = original_code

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

    matcher = difflib.SequenceMatcher(None, orig_lines, impr_lines)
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

    table_rows_html: list[str] = []
    for ln_l, txt_l, l_state, ln_r, txt_r, r_state in aligned_rows:
        is_focus = focus_line is not None and ln_l == focus_line
        row_outline = "outline: 1px solid #58a6ff; outline-offset: -1px;" if is_focus else ""

        if l_state == "err":
            l_bg = "rgba(248, 81, 73, 0.28)"
            l_num_bg = "rgba(248, 81, 73, 0.38)"
            l_border = "border-left: 4px solid #f85149;"
            l_sym = '<span style="color:#ff7b72;">−</span>'
        elif l_state == "warn":
            l_bg = "rgba(210, 153, 34, 0.24)"
            l_num_bg = "rgba(210, 153, 34, 0.34)"
            l_border = "border-left: 4px solid #d29922;"
            l_sym = '<span style="color:#e3b341;">!</span>'
        elif l_state == "empty":
            l_bg = "rgba(22, 27, 34, 0.70)"
            l_num_bg = "rgba(22, 27, 34, 0.90)"
            l_border = "border-left: 4px solid transparent;"
            l_sym = ""
        else:
            l_bg = "transparent"
            l_num_bg = "transparent"
            l_border = "border-left: 4px solid transparent;"
            l_sym = ""

        if r_state == "add":
            r_bg = "rgba(46, 160, 67, 0.28)"
            r_num_bg = "rgba(46, 160, 67, 0.38)"
            r_border = "border-left: 4px solid #3fb950;"
            r_sym = '<span style="color:#7ee787;">+</span>'
        elif r_state == "empty":
            r_bg = "rgba(22, 27, 34, 0.70)"
            r_num_bg = "rgba(22, 27, 34, 0.90)"
            r_border = "border-left: 4px solid transparent;"
            r_sym = ""
        else:
            r_bg = "transparent"
            r_num_bg = "transparent"
            r_border = "border-left: 4px solid transparent;"
            r_sym = ""

        row_id = f'id="orig-line-{ln_l}"' if ln_l is not None else ""
        l_num_str = str(ln_l) if ln_l is not None else ""
        r_num_str = str(ln_r) if ln_r is not None else ""
        l_code_html = _highlight_code_line(txt_l, language) if ln_l is not None else "&nbsp;"
        r_code_html = _highlight_code_line(txt_r, language) if ln_r is not None else "&nbsp;"

        table_rows_html.append(
            f'<tr class="diff-row" {row_id} style="{row_outline}">'
            f'<td style="width:40px;text-align:right;padding:3px 8px;color:#6e7681;background:{l_num_bg};{l_border}user-select:none;vertical-align:top;">{l_num_str}</td>'
            f'<td style="width:20px;text-align:center;padding:3px 2px;background:{l_bg};font-weight:700;user-select:none;vertical-align:top;">{l_sym}</td>'
            f'<td style="width:calc(50% - 60px);padding:0;background:{l_bg};border-right:1px solid #30363d;vertical-align:top;">'
            f'<div style="padding:3px 12px;white-space:pre;overflow-x:auto;">{l_code_html}</div></td>'
            f'<td style="width:40px;text-align:right;padding:3px 8px;color:#6e7681;background:{r_num_bg};{r_border}user-select:none;vertical-align:top;">{r_num_str}</td>'
            f'<td style="width:20px;text-align:center;padding:3px 2px;background:{r_bg};font-weight:700;user-select:none;vertical-align:top;">{r_sym}</td>'
            f'<td style="width:calc(50% - 60px);padding:0;background:{r_bg};vertical-align:top;">'
            f'<div style="padding:3px 12px;white-space:pre;overflow-x:auto;">{r_code_html}</div></td>'
            f"</tr>"
        )

    copy_btn_html = ""
    copy_payload_script = ""
    if has_full_fix:
        safe_json_payload = json.dumps(improved_code).replace("</", "<\\/")
        copy_btn_html = (
            '<button id="copy-full-btn" type="button" '
            'style="background:#238636;color:#ffffff;border:1px solid #2ea043;border-radius:6px;padding:5px 14px;font-size:12px;cursor:pointer;font-weight:600;">'
            "Copy Full Corrected Code</button>"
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
            "      setTimeout(function() { btn.innerText = 'Copy Full Corrected Code'; }, 1500);"
            "    });"
            "  });"
            "}"
            "</script>"
        )

    scroll_js = (
        f'<script>var el=document.getElementById("orig-line-{focus_line}");'
        f'if(el){{el.scrollIntoView({{behavior:"smooth",block:"center"}});}}</script>'
        if focus_line is not None
        else ""
    )

    frame_height = min(max(len(aligned_rows) * 26 + 108, 240), 640)
    panel_html = f"""
    <!DOCTYPE html>
    <html>
    <head>
      <meta charset="utf-8" />
      <style>
        * {{ box-sizing: border-box; }}
        html, body {{ margin: 0; padding: 0; background: transparent; }}
        .diff-row:hover td {{ filter: brightness(1.12); }}
        ::-webkit-scrollbar {{ width: 8px; height: 8px; }}
        ::-webkit-scrollbar-track {{ background: #0d1117; }}
        ::-webkit-scrollbar-thumb {{ background: #30363d; border-radius: 4px; }}
      </style>
    </head>
    <body>
    <div style="font-family:'JetBrains Mono','Fira Code',ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;color:#e6edf3;background:#0d1117;border:1px solid #30363d;border-radius:10px;overflow:hidden;">
      <div style="display:flex;justify-content:space-between;align-items:center;padding:10px 16px;background:#161b22;border-bottom:1px solid #30363d;font-family:system-ui,-apple-system,sans-serif;font-size:12.5px;">
        <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
          <span style="background:rgba(46,160,67,0.16);border:1px solid rgba(46,160,67,0.4);color:#7ee787;padding:2px 8px;border-radius:999px;font-weight:600;">+{additions} additions</span>
          <span style="background:rgba(248,81,73,0.16);border:1px solid rgba(248,81,73,0.4);color:#ff7b72;padding:2px 8px;border-radius:999px;font-weight:600;">−{deletions} deletions</span>
          <span style="color:#30363d;">|</span>
          <span style="color:#ff7b72;">− Problematic</span>
          <span style="color:#e3b341;">! Warning</span>
          <span style="color:#7ee787;">+ Suggested Fix</span>
          <span style="color:#8b949e;margin-left:6px;">({html.escape(language)})</span>
        </div>
        <div>{copy_btn_html}</div>
      </div>
      <div style="max-height:{frame_height - 54}px;overflow-y:auto;overflow-x:hidden;">
        <table style="width:100%;table-layout:fixed;border-collapse:collapse;font-size:12.5px;line-height:1.55;">
          <thead>
            <tr style="background:#161b22;border-bottom:1px solid #30363d;position:sticky;top:0;z-index:2;font-family:system-ui,-apple-system,sans-serif;font-size:12px;color:#8b949e;">
              <th colspan="3" style="text-align:left;padding:8px 14px;border-right:1px solid #30363d;font-weight:600;">
                <span style="color:#ff7b72;margin-right:6px;">●</span>Original Code
              </th>
              <th colspan="3" style="text-align:left;padding:8px 14px;font-weight:600;">
                <span style="color:#7ee787;margin-right:6px;">●</span>Suggested Fixed Code <span style="font-weight:400;color:#6e7681;">(Preview — Not Auto-Applied)</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {"".join(table_rows_html)}
          </tbody>
        </table>
      </div>
    </div>
    {copy_payload_script}
    {scroll_js}
    </body>
    </html>
    """
    components.html(panel_html, height=frame_height, scrolling=False)
