from __future__ import annotations

import os
import logging
from html import escape
from pathlib import Path

import streamlit as st

from reporadar.analyzer import ImpactAnalyzer
from reporadar.coverage_analysis import run_test_impact_job
from reporadar.explainer import make_explainer
from reporadar.git_source import GitRepositorySource
from reporadar.graph import RelateStore
from reporadar.scanner import PythonScanner


logger = logging.getLogger("reporadar.ui")


st.set_page_config(page_title="RepoRadar", layout="wide")

st.markdown(
    """
    <style>
    .block-container {max-width: 1180px; padding-top: 4.25rem; padding-bottom: 3rem;}
    [data-testid="stAppViewContainer"] {background: radial-gradient(ellipse at 80% 0%, #e8f1ff 0, #f7f9fc 38%, #f7f9fc 100%); color:#172b46 !important;}
    [data-testid="stAppViewContainer"] [data-testid="stMarkdownContainer"],
    [data-testid="stAppViewContainer"] [data-testid="stMarkdownContainer"] p,
    [data-testid="stAppViewContainer"] [data-testid="stMarkdownContainer"] li,
    [data-testid="stAppViewContainer"] [data-testid="stWidgetLabel"],
    [data-testid="stAppViewContainer"] [data-testid="stWidgetLabel"] p,
    [data-testid="stAppViewContainer"] [data-testid="stCaptionContainer"] {color:#26384f !important; opacity:1 !important;}
    [data-testid="stAppViewContainer"] input,
    [data-testid="stAppViewContainer"] textarea,
    [data-testid="stAppViewContainer"] [data-baseweb="select"] * {color:#172b46 !important; -webkit-text-fill-color:#172b46 !important; opacity:1 !important;}
    [data-testid="stAppViewContainer"] input,
    [data-testid="stAppViewContainer"] textarea,
    [data-testid="stAppViewContainer"] [data-baseweb="input"] > div,
    [data-testid="stAppViewContainer"] [data-baseweb="select"] > div {background-color:#ffffff !important; border-color:#b9c8da !important;}
    [data-testid="stAppViewContainer"] [data-testid="stTextInputRootElement"],
    [data-testid="stAppViewContainer"] [data-testid="stNumberInputField"],
    [data-testid="stAppViewContainer"] [data-testid="stExpander"],
    [data-testid="stAppViewContainer"] [data-testid="stExpander"] details,
    [data-testid="stAppViewContainer"] [data-testid="stExpander"] summary,
    [data-testid="stAppViewContainer"] [data-testid="stExpanderDetails"] {background-color:#ffffff !important;}
    [data-testid="stAppViewContainer"] [data-testid="stExpander"] summary,
    [data-testid="stAppViewContainer"] [data-testid="stExpander"] [data-testid="stMarkdownContainer"],
    [data-testid="stAppViewContainer"] [data-testid="stExpander"] [data-testid="stMarkdownContainer"] * {color:#213954 !important; -webkit-text-fill-color:#213954 !important; opacity:1 !important;}
    /* Streamlit can apply a dark theme to the input wrapper and the open
       expander body independently of the child input/markdown elements. */
    [data-testid="stAppViewContainer"] [data-testid="stTextInputRootElement"],
    [data-testid="stAppViewContainer"] [data-testid="stTextInputRootElement"] > div,
    [data-testid="stAppViewContainer"] [data-testid="stExpander"] details[open],
    [data-testid="stAppViewContainer"] [data-testid="stExpander"] details[open] > div,
    [data-testid="stAppViewContainer"] [data-testid="stExpanderDetails"] {background:#ffffff !important;}
    [data-testid="stAppViewContainer"] [data-testid="stTextInputRootElement"] input,
    [data-testid="stAppViewContainer"] [data-testid="stExpander"] details[open] *,
    [data-testid="stAppViewContainer"] [data-testid="stExpander"] [data-testid="stExpanderDetails"] * {color:#213954 !important; -webkit-text-fill-color:#213954 !important; opacity:1 !important;}
    [data-testid="stAppViewContainer"] div.stButton > button[kind="primary"] {background:#2458a6 !important; color:#ffffff !important; -webkit-text-fill-color:#ffffff !important; border-color:#2458a6 !important;}
    [data-testid="stAppViewContainer"] [data-testid="stButton"] button:not([kind="primary"]),
    [data-testid="stAppViewContainer"] [data-testid="stFormSubmitButton"] button:not([kind="primary"]) {background:#ffffff !important; color:#213954 !important; -webkit-text-fill-color:#213954 !important; border:1px solid #9aabc0 !important;}
    [data-testid="stAppViewContainer"] [data-testid="stButton"] button[kind="primary"],
    [data-testid="stAppViewContainer"] [data-testid="stFormSubmitButton"] button[kind="primary"] {background:#2458a6 !important; color:#ffffff !important; -webkit-text-fill-color:#ffffff !important; border:1px solid #2458a6 !important;}
    [data-testid="stAppViewContainer"] [data-testid="stButton"] button[kind="primary"] *,
    [data-testid="stAppViewContainer"] [data-testid="stFormSubmitButton"] button[kind="primary"] * {color:#ffffff !important; -webkit-text-fill-color:#ffffff !important; opacity:1 !important;}
    [data-testid="stAppViewContainer"] [data-testid="stAlert"] {background-color:#edf4ff !important; border:1px solid #c8d8ed !important; border-radius:10px !important;}
    [data-testid="stAppViewContainer"] [data-testid="stAlertContainer"] {background-color:#edf4ff !important;}
    [data-testid="stAppViewContainer"] [data-testid="stAlert"] *,
    [data-testid="stAppViewContainer"] [data-testid="stAlert"] p {color:#213954 !important; -webkit-text-fill-color:#213954 !important; opacity:1 !important;}
    [data-testid="stAppViewContainer"] div[data-testid="stMetric"] {background:#ffffff !important; border-color:#d5dfeb !important; color:#172b46 !important;}
    [data-testid="stAppViewContainer"] div[data-testid="stMetric"] * {color:#26384f !important; opacity:1 !important;}
    [data-testid="stAppViewContainer"] input::placeholder,
    [data-testid="stAppViewContainer"] textarea::placeholder {color:#687a91 !important; -webkit-text-fill-color:#687a91 !important; opacity:1 !important;}
    [data-testid="stSidebar"] {background: #101a2a;}
    [data-testid="stSidebar"] h1,
    [data-testid="stSidebar"] h2,
    [data-testid="stSidebar"] h3,
    [data-testid="stSidebar"] p,
    [data-testid="stSidebar"] label,
    [data-testid="stSidebar"] [data-testid="stWidgetLabel"],
    [data-testid="stSidebar"] [data-testid="stWidgetLabel"] *,
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"],
    [data-testid="stSidebar"] [data-testid="stCaptionContainer"] {color:#f1f5fb !important; -webkit-text-fill-color:#f1f5fb !important; opacity:1 !important;}
    [data-testid="stSidebar"] [data-baseweb="select"] > div,
    [data-testid="stSidebar"] [data-baseweb="input"] > div {background:#ffffff !important; border-color:#aab8ca !important;}
    [data-testid="stSidebar"] [data-baseweb="select"] *,
    [data-testid="stSidebar"] [data-baseweb="input"] input {color:#172b46 !important; -webkit-text-fill-color:#172b46 !important; opacity:1 !important;}
    [data-testid="stSidebar"] [data-baseweb="select"] svg {fill:#344a66 !important;}
    [data-testid="stSidebar"] [data-baseweb="select"] [role="presentation"] {background:#ffffff !important;}
    [data-testid="stSidebar"] [data-testid="stAlert"] {background:#20334d !important; border:1px solid #405a79 !important;}
    [data-testid="stSidebar"] [data-testid="stAlert"] * {color:#f1f5fb !important; -webkit-text-fill-color:#f1f5fb !important;}
    [data-testid="stSidebar"] [data-testid="stSelectbox"] {margin-top: 1rem !important;}
    div[data-baseweb="popover"] [role="listbox"],
    div[data-baseweb="popover"] [role="option"] {background:#ffffff !important; color:#172b46 !important;}
    div[data-baseweb="popover"] [role="option"] * {color:#172b46 !important; -webkit-text-fill-color:#172b46 !important;}
    [role="listbox"] {background:#ffffff !important; border:1px solid #aab8ca !important;}
    [role="option"] {background:#ffffff !important; color:#172b46 !important; -webkit-text-fill-color:#172b46 !important;}
    [role="option"][aria-selected="true"] {background:#e5efff !important; color:#172b46 !important;}
    .rr-eyebrow {color: #344e70 !important; font-size: .78rem; font-weight: 700; letter-spacing: .13em; text-transform: uppercase; opacity:1 !important;}
    .rr-title {color: #10213b !important; font-size: clamp(3.25rem, 5vw, 4.25rem); font-weight: 780; letter-spacing: -.055em; line-height: 1.05; margin: .2rem 0 .8rem; opacity:1 !important;}
    .rr-subtitle {color: #3c506a !important; font-size: 1.1rem; max-width: 730px; margin-bottom: 1.8rem; opacity:1 !important;}
    .rr-section {color: #142943 !important; font-size: 1.24rem; font-weight: 700; letter-spacing: -.02em; opacity:1 !important;}
    .rr-pill {display:inline-block; border-radius:999px; padding:.25rem .6rem; background:#e9f1ff; color:#2656a4; font-size:.76rem; font-weight:650;}
    div[data-testid="stMetric"] {background:#fff; border:1px solid #e4eaf2; border-radius:14px; padding:14px 16px;}
    div.stButton > button[kind="primary"] {border-radius:10px; font-weight:700; min-height:2.8rem;}
    </style>
    """,
    unsafe_allow_html=True,
)


def _store(path: str) -> RelateStore:
    return RelateStore(Path(path).expanduser())


def _repo_label(repository_id: str) -> str:
    if repository_id.startswith("git:"):
        parts = repository_id[4:].rstrip("/").removesuffix(".git").split("/")
        return "/".join(parts[-2:]) if len(parts) >= 2 else parts[-1]
    return Path(repository_id).name or repository_id


def _relation_label(reason: str) -> str:
    labels = {
        "CALLS": "Calls",
        "IMPORTS": "Imports",
        "DECLARES": "Contains",
        "COVERS": "Exercised by test",
        "RUNTIME_CALLS": "Observed call",
        "TEST_CONFIG": "Test setup",
    }
    return " · ".join(labels.get(part, part.replace("_", " ").title()) for part in reason.split(" → "))


def _log_ui_error(action: str, exc: Exception) -> None:
    logger.error("%s: %s", action, exc, exc_info=(type(exc), exc, exc.__traceback__))


def _index_local(root: Path, store: RelateStore) -> tuple[str, dict[str, int], list[str]]:
    scan = PythonScanner().scan(root)
    return scan.root, store.index(scan), scan.warnings


def _index_url(url: str, store: RelateStore) -> tuple[str, dict[str, int], list[str]]:
    source = GitRepositorySource(url)
    with source.checkout() as checkout:
        scan = PythonScanner().scan(checkout, repository_id=source.repository_id)
        counts = store.index(scan)
        return source.repository_id, counts, scan.warnings


def _record_scan(repository_id: str, counts: dict[str, int], warnings: list[str], db_path: str, label: str) -> None:
    st.session_state["active_repository"] = repository_id
    st.session_state["active_db"] = db_path
    st.session_state["active_label"] = label
    st.session_state["scan_counts"] = counts
    st.session_state["scan_warnings"] = warnings
    st.session_state.pop("impact_report", None)


def _show_item(item: dict, category: str) -> None:
    with st.container(border=True):
        left, right = st.columns([5, 1])
        with left:
            st.markdown(f"**{item['name']}**")
            st.caption(f"{item['path']} · line {item['line']}")
        with right:
            st.caption(f"{item['distance']} hop{'s' if item['distance'] != 1 else ''}")
        st.markdown(f"<span class='rr-pill'>{category}</span> &nbsp; {_relation_label(item['reason'])}", unsafe_allow_html=True)
        evidence = item.get("evidence", [])
        if evidence:
            with st.expander("Why is this connected?"):
                for entry in evidence:
                    confidence = entry.get("confidence", "static")
                    label = "Seen while tests ran" if confidence == "observed" else "Estimated from source code"
                    st.markdown(f"- **{_relation_label(entry.get('type', 'LINK'))}** · {label} · {entry.get('evidence', '')}")


def _impact_graph(report: dict) -> tuple[str, int]:
    """Build a self-contained SVG of the incoming code and test relationships."""
    impacted = report.get("impacted", [])[:12]
    tests = report.get("tests", [])[:12]
    node_w, node_h = 250, 78
    left_x, target_x, right_x = 36, 375, 714
    row_gap, top = 112, 44
    rows = max(len(impacted), len(tests), 1)
    height = max(270, top * 2 + rows * row_gap)
    center_y = height / 2
    target_y = center_y - node_h / 2
    pieces = [f"""<div style="width:100%;overflow-x:auto;background:#f8fbff;border:1px solid #dce6f2;border-radius:16px;padding:12px 8px;">
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 {height}" role="img" aria-label="Code impact relationship graph" style="width:100%;min-width:760px;height:auto;font-family:Inter,system-ui,sans-serif">
    <defs>
      <marker id="arrow-blue" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L0,6 L9,3 z" fill="#4d75b8"/></marker>
      <marker id="arrow-gold" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L0,6 L9,3 z" fill="#b7791f"/></marker>
    </defs>
    <text x="{left_x}" y="25" fill="#405671" font-size="13" font-weight="700">CONNECTED CODE</text>
    <text x="{target_x}" y="25" fill="#405671" font-size="13" font-weight="700">CHANGE TARGET</text>
    <text x="{right_x}" y="25" fill="#405671" font-size="13" font-weight="700">CONNECTED TESTS</text>"""]

    target = report["target"]
    target_label = escape(str(target.get("qualified_name", target.get("name", "Target"))))
    target_path = escape(f"{target.get('path', '')}:{target.get('line', '')}")
    pieces.append(f"""<rect x="{target_x}" y="{target_y}" width="{node_w}" height="{node_h}" rx="13" fill="#2458a6" stroke="#17427f" stroke-width="2"/>
    <text x="{target_x + 14}" y="{target_y + 31}" fill="#ffffff" font-size="15" font-weight="700">{target_label[:29]}</text>
    <text x="{target_x + 14}" y="{target_y + 55}" fill="#e4edff" font-size="12">{target_path[:34]}</text>""")

    def add_nodes(items: list[dict], x: int, side: str) -> None:
        for index, item in enumerate(items):
            y = top + index * row_gap
            observed = any(edge.get("confidence") == "observed" for edge in item.get("evidence", []))
            color = "#b7791f" if observed else "#4d75b8"
            marker = "arrow-gold" if side == "right" else "arrow-blue"
            if side == "left":
                x1, x2 = x + node_w, target_x
            else:
                x1, x2 = x, target_x + node_w
            mid_x = (x1 + x2) / 2
            target_edge_y = target_y + node_h / 2
            node_center_y = y + node_h / 2
            dash = ' stroke-dasharray="6 5"' if any(edge.get("confidence") == "medium" for edge in item.get("evidence", [])) else ""
            pieces.append(f'<path d="M {x1} {node_center_y} C {mid_x} {node_center_y}, {mid_x} {target_edge_y}, {x2} {target_edge_y}" fill="none" stroke="{color}" stroke-width="2.4"{dash} marker-end="url(#{marker})"/>')
            labels = list(dict.fromkeys(str(edge.get("type", "LINK")) for edge in item.get("evidence", [])))
            edge_label = escape(" + ".join(_relation_label(label) for label in labels) if labels else str(item.get("reason", "LINK")))
            pieces.append(f'<text x="{mid_x}" y="{(node_center_y + target_edge_y) / 2 - 5}" fill="{color}" font-size="11" font-weight="700" text-anchor="middle">{edge_label[:24]}</text>')
            fill, stroke, text_color, sub_color = ("#fff9ed", "#e4c88b", "#44351e", "#705e3d") if side == "right" else ("#ffffff", "#cfdae8", "#1e3048", "#5b6c83")
            label = escape(str(item.get("name", "")))
            path = escape(f"{item.get('path', '')}:{item.get('line', '')}")
            pieces.append(f"""<rect x="{x}" y="{y}" width="{node_w}" height="{node_h}" rx="12" fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>
            <text x="{x + 13}" y="{y + 30}" fill="{text_color}" font-size="13" font-weight="700">{label[:30]}</text>
            <text x="{x + 13}" y="{y + 53}" fill="{sub_color}" font-size="11">{path[:35]}</text>""")

    add_nodes(impacted, left_x, "left")
    add_nodes(tests, right_x, "right")
    if not impacted and not tests:
        pieces.append(f'<text x="500" y="{target_y + node_h + 32}" fill="#62748a" font-size="13" text-anchor="middle">No connected callers or tests found yet</text>')
    pieces.append("</svg></div>")
    return "".join(pieces), max(0, len(report.get("impacted", [])) - len(impacted)) + max(0, len(report.get("tests", [])) - len(tests))


st.markdown("<div class='rr-title'>RepoRadar</div>", unsafe_allow_html=True)
st.markdown(
    "<div class='rr-subtitle'>See what a code change could affect. Connect a Python repository to map its code relationships and tests, then trace the files and tests connected to your change.</div>",
    unsafe_allow_html=True,
)


with st.sidebar:
    st.markdown("## RepoRadar")
    st.caption("See the likely impact of code changes")
    db_path = os.getenv("REPORADAR_DB_PATH", ".reporadar/graph.rl")
    provider_labels = {
        "Built-in summary": "deterministic",
        "OpenAI": "openai",
        "Google Gemini": "gemini",
    }
    configured_provider = os.getenv("REPORADAR_LLM_PROVIDER", "deterministic").lower()
    provider_label = next((label for label, value in provider_labels.items() if value == configured_provider), "Built-in summary")
    selected_provider = st.session_state.get("explanation_style", provider_label)
    if selected_provider not in provider_labels:
        selected_provider = provider_label
    explainer = make_explainer(provider_labels[selected_provider])
    st.divider()
    if explainer.last_error:
        st.info("AI summaries are unavailable. RepoRadar will use its built-in summary.")
    elif selected_provider == "Built-in summary":
        st.info("Built-in summaries are ready. Your analysis stays on this computer.")
    else:
        st.info(f"{selected_provider} summaries are selected.")
    st.caption("Your source code stays on this computer. AI summaries share change-impact details with the selected provider.")
    st.selectbox(
        "Explanation style", list(provider_labels),
        index=list(provider_labels).index(selected_provider), key="explanation_style",
    )


st.markdown("<div class='rr-section'>1 · Add a project</div>", unsafe_allow_html=True)
with st.container(border=True):
    source_kind = st.radio("Where is your project?", ["GitHub or Git URL", "Folder on this computer"], horizontal=True, label_visibility="collapsed")
    with st.form("scan_form"):
        if source_kind == "GitHub or Git URL":
            repo_url = st.text_input("Repository address", placeholder="https://github.com/owner/project.git", help="For a private project, make sure you can access it from this computer.")
            submitted = st.form_submit_button("Add project", type="primary", use_container_width=True)
            if submitted:
                if not repo_url.strip():
                    st.error("Enter a Git repository URL first.")
                else:
                    try:
                        with st.spinner("Adding your project and mapping its code…"):
                            store = _store(db_path)
                            repository_id, counts, warnings = _index_url(repo_url, store)
                        _record_scan(repository_id, counts, warnings, db_path, repo_url.strip())
                        st.success(f"{_repo_label(repository_id)} is ready to explore.")
                    except Exception as exc:
                        _log_ui_error("Could not add Git repository", exc)
                        st.error("We couldn't read that repository. Check its address and access permissions, then try again.")
        else:
            local_path = st.text_input("Project folder", placeholder="/home/you/projects/my-app", help="Choose a folder that this computer can access.")
            submitted = st.form_submit_button("Add project", type="primary", use_container_width=True)
            if submitted:
                root = Path(local_path).expanduser()
                if not root.is_dir():
                    st.error("That folder does not exist or is not accessible to the app.")
                else:
                    try:
                        with st.spinner("Adding your project and mapping its code…"):
                            store = _store(db_path)
                            repository_id, counts, warnings = _index_local(root, store)
                        _record_scan(repository_id, counts, warnings, db_path, str(root.resolve()))
                        st.success(f"{_repo_label(repository_id)} is ready to explore.")
                    except Exception as exc:
                        _log_ui_error("Could not add local project folder", exc)
                        st.error("We couldn't read that folder. Check that it exists and you have permission to open it.")


try:
    indexed_store = _store(db_path)
    indexed_repositories = indexed_store.list_repositories()
except Exception as exc:
    _log_ui_error("Could not load saved project indexes", exc)
    indexed_store = None
    indexed_repositories = []
    st.warning("Saved projects couldn't be loaded. Restart RepoRadar and try again.")

if indexed_repositories:
    st.markdown("<div class='rr-section'>Your projects</div>", unsafe_allow_html=True)
    st.caption("Saved projects open from their existing index. Refresh only when you want to include newer source changes.")
    repositories_by_id = {item["repository_id"]: item for item in indexed_repositories}
    indexed_id = st.selectbox(
        "Saved repository",
        list(repositories_by_id),
        format_func=lambda repository_id: (
            f"{_repo_label(repository_id)} · {repositories_by_id[repository_id]['symbols']} items · "
            f"updated {(repositories_by_id[repository_id].get('indexed_at') or 'date unavailable').split('T')[0]}"
        ),
        key="saved_repository_choice",
    )
    if not st.session_state.get("active_repository"):
        selected_repository = repositories_by_id[indexed_id]
        counts = {
            "symbols": int(selected_repository["symbols"]),
            "relationships": indexed_store.repository_relationship_count(indexed_id),
        }
        _record_scan(indexed_id, counts, [], db_path, indexed_id)
    use_col, refresh_col, remove_col = st.columns([1, 1, 1])
    with use_col:
        if st.button("Use saved index", key="use_saved_index", type="primary", use_container_width=True):
            selected_repository = repositories_by_id[indexed_id]
            counts = {
                "symbols": int(selected_repository["symbols"]),
                "relationships": indexed_store.repository_relationship_count(indexed_id),
            }
            _record_scan(indexed_id, counts, [], db_path, indexed_id)
            st.success(f"{_repo_label(indexed_id)} is ready to explore.")
    with refresh_col:
        if st.button("Refresh from source", key="refresh_saved_index", use_container_width=True):
            try:
                with st.spinner("Updating the saved graph from the latest source…"):
                    if indexed_id.startswith("git:"):
                        repository_id, counts, warnings = _index_url(indexed_id[4:], indexed_store)
                    else:
                        repository_path = Path(indexed_id).expanduser()
                        if not repository_path.is_dir():
                            raise FileNotFoundError(f"Local repository folder is unavailable: {repository_path}")
                        repository_id, counts, warnings = _index_local(repository_path, indexed_store)
                _record_scan(repository_id, counts, warnings, db_path, indexed_id)
                st.success(f"{_repo_label(repository_id)} is up to date.")
            except Exception as exc:
                _log_ui_error("Could not refresh saved project", exc)
                st.error("We couldn't refresh this project. Check that the source is available; your saved version is still there.")
    with remove_col:
        if st.button("Remove saved data", key="remove_saved_index", use_container_width=True):
            st.session_state["confirm_remove_repository"] = indexed_id
    if st.session_state.get("confirm_remove_repository") == indexed_id:
        st.warning(f"Remove the saved RepoRadar data for {_repo_label(indexed_id)}? This does not delete the source repository.")
        confirm_col, cancel_col, _ = st.columns([1, 1, 2])
        with confirm_col:
            if st.button("Yes, remove data", key="confirm_remove_saved_index", type="primary"):
                try:
                    indexed_store.delete_repository(indexed_id)
                    if st.session_state.get("active_repository") == indexed_id:
                        for key in ("active_repository", "active_db", "active_label", "scan_counts", "scan_warnings", "impact_report"):
                            st.session_state.pop(key, None)
                    st.session_state.pop("confirm_remove_repository", None)
                    st.success(f"Saved RepoRadar data for {_repo_label(indexed_id)} was removed.")
                    st.rerun()
                except Exception as exc:
                    _log_ui_error("Could not remove saved repository data", exc)
                    st.error("We couldn't remove this saved project. Please try again.")
        with cancel_col:
            if st.button("Keep saved data", key="cancel_remove_saved_index"):
                st.session_state.pop("confirm_remove_repository", None)
                st.rerun()


active_repository = st.session_state.get("active_repository")
active_db = st.session_state.get("active_db")
if active_repository and active_db:
    st.markdown("<div class='rr-section'>2 · Explore a change</div>", unsafe_allow_html=True)
    try:
        store = _store(active_db)
        search = st.text_input("Find a function or file", placeholder="Search your project…", key="target_search")
        options = store.search_symbols(active_repository, search, limit=250)
        if not options:
            st.info("No matches found. Try another name, or refresh the project if its code has changed.")
        else:
            def _label(symbol: dict) -> str:
                return f"{symbol['qualified_name']}  ·  {symbol['path']}:{symbol['line']}"

            selected = st.selectbox("Choose what may change", options, format_func=_label, label_visibility="collapsed")
            if st.button("Analyze change impact", type="primary", use_container_width=True):
                try:
                    with st.spinner("Checking connected parts of your project…"):
                        report = ImpactAnalyzer(store, explainer).analyze(selected["id"])
                    st.session_state["impact_report"] = report.to_dict()
                except Exception as exc:
                    _log_ui_error("Could not analyze selected code", exc)
                    st.error("We couldn't create an impact report for that selection. Try another item or refresh the project.")

        scan_info = st.session_state.get("scan_counts")
        if scan_info:
            metric_a, metric_b, metric_c = st.columns(3)
            metric_a.metric("Code items mapped", scan_info["symbols"])
            metric_b.metric("Connections mapped", scan_info["relationships"])
            metric_c.metric("Project", "Ready")
            st.caption(f"Project: {_repo_label(active_repository)}")

        with st.expander("Check with your tests", expanded=False):
            st.write("Run this project’s tests to see which parts of the code they exercise. This runs project code on your computer.")
            coverage_timeout = st.number_input(
                "Stop after (seconds)", min_value=10, max_value=3600,
                value=120, step=30,
                help="Includes updating the project, running tests and saving the results.",
            )
            if st.button("Run tests and check coverage", key="run_coverage", type="primary"):
                try:
                    with st.spinner(f"Checking the project and running its tests (up to {int(coverage_timeout)} seconds)…"):
                        outcome = run_test_impact_job(
                            str(active_repository), active_db,
                            timeout_seconds=int(coverage_timeout),
                        )
                    if outcome["pytest_succeeded"]:
                        st.success("The tests passed. RepoRadar updated its view of which code they exercise.")
                    else:
                        st.warning("Some tests did not pass. RepoRadar saved the test information it could collect.")
                    st.session_state.pop("impact_report", None)
                    st.info("Create the impact report again to include the latest test results.")
                except Exception as exc:
                    _log_ui_error("Could not run project tests", exc)
                    if isinstance(exc, TimeoutError):
                        st.error("This took longer than the time limit. Increase the limit or choose a smaller project.")
                    else:
                        st.error("We couldn't run the project tests. Check that the project has a working test setup and try again.")

        report_data = st.session_state.get("impact_report")
        if report_data:
            st.markdown("<div class='rr-section'>Impact report</div>", unsafe_allow_html=True)
            st.markdown(f"### {report_data['target']['qualified_name']}")
            st.write(report_data["summary"])
            st.markdown("#### Connected code and tests")
            graph_html, hidden_nodes = _impact_graph(report_data)
            st.components.v1.html(graph_html, height=min(760, max(320, 104 + max(len(report_data['impacted']), len(report_data['tests']), 1) * 112)), scrolling=True)
            st.caption("Blue connections are inferred from the code. Gold connections were seen while tests ran.")
            if hidden_nodes:
                st.caption(f"Showing the 12 closest connections in each group; {hidden_nodes} more are listed below.")
            impacted, tests = report_data["impacted"], report_data["tests"]
            m1, m2 = st.columns(2)
            m1.metric("Likely affected code", len(impacted))
            m2.metric("Likely affected tests", len(tests))
            code_col, test_col = st.columns(2)
            with code_col:
                st.markdown("#### Downstream code")
                if impacted:
                    for item in impacted:
                        _show_item(item, "AFFECTED CODE")
                else:
                    st.caption("No connected callers found.")
            with test_col:
                st.markdown("#### Tests to review")
                if tests:
                    for item in tests:
                        _show_item(item, "TEST")
                else:
                    st.caption("No connected tests found yet. Run your project’s tests to look for more connections.")
            st.caption("This is an estimate based on the code and tests RepoRadar could inspect. Review the suggested files before making a change.")
    except Exception as exc:
        _log_ui_error("Could not open saved project graph", exc)
        st.error("We couldn't open this project. Try refreshing it from its source.")
else:
    st.markdown("<div class='rr-section'>2 · Explore a change</div>", unsafe_allow_html=True)
    st.info("Add a project or open one of your saved projects to get started.")

st.divider()
st.caption("RepoRadar · Understand what your next code change could affect.")
