from __future__ import annotations

import io
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, List
import zipfile

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from src.ai_analyzer import OpenAIMigrationAnalyzer, RuleBasedMigrationAnalyzer
from src.document_parser import SUPPORTED_EXTENSIONS, parse_document
from src.image_extractor import extract_images_to_output
from src.metrics import extract_metrics
from src.reporting import build_csv_export, build_excel_export, build_markdown_report, build_result
from src.document360_client import Document360Client, best_id, best_label, extract_records


load_dotenv()

st.set_page_config(
    page_title="Document Migration Readiness Tool",
    page_icon="📄",
    layout="wide",
)

st.title("📄 Document Analysis & Migration Readiness Tool")
st.caption("Upload Word or PDF files to check structure, OCR extraction, title/slug readiness, readability, and migration readiness.")

with st.sidebar:
    st.header("Settings")
    analysis_mode = st.radio(
        "Analysis engine",
        options=["Local rule-based AI", "OpenAI if API key is configured"],
        help="The local analyzer works without internet/API keys. OpenAI mode falls back to local analysis if no API key is found.",
    )
    show_text_preview = st.checkbox("Show extracted text preview", value=False)
    show_image_preview = st.checkbox("Show extracted image previews", value=False)
    image_output_root = st.text_input("Image output folder", value="output/extracted_images")
    st.markdown("---")
    st.markdown("**Supported files:** `.docx`, `.pdf`")
    st.markdown("**Output:** JSON + Markdown + CSV + Excel")
    st.caption("OCR is attempted for scanned/low-text PDFs when Tesseract is installed.")



def render_document360_connector_demo() -> None:
    """Show a safe Document360 connection demo without requiring IDs upfront."""
    st.subheader("🔌 Document360 API Connection Demo")
    st.caption(
        "For a quick showcase, you only need the API key. The app fetches project versions, team accounts, "
        "and categories so you can prove the tool can connect to Document360."
    )

    c1, c2 = st.columns([2, 1])
    with c1:
        api_token = st.text_input(
            "Document360 API token",
            value=os.getenv("D360_API_TOKEN", ""),
            type="password",
            help="Paste it only locally during the demo. Do not commit it to GitHub.",
        )
    with c2:
        base_url = st.selectbox(
            "Base URL",
            [
                "https://apihub.document360.io",
                "https://apihub.us.document360.io",
                "https://apihub.eu.document360.io",
            ],
            index=0,
        )

    if st.button("Test Document360 connection", type="secondary"):
        if not api_token.strip():
            st.error("Enter your Document360 API token first.")
            return
        try:
            client = Document360Client(api_token=api_token, base_url=base_url)
            project_versions_response = client.get_project_versions()
            teams_response = client.get_team_accounts()
            st.session_state["d360_project_versions_response"] = project_versions_response
            st.session_state["d360_teams_response"] = teams_response
            st.session_state["d360_base_url"] = base_url
            st.session_state["d360_api_token_present"] = True
            st.success("Connected to Document360 successfully. Project versions and team accounts were fetched.")
        except Exception as exc:
            st.error(f"Document360 connection failed: {exc}")

    project_versions = extract_records(st.session_state.get("d360_project_versions_response", {}))
    team_accounts = extract_records(st.session_state.get("d360_teams_response", {}))

    if project_versions:
        st.markdown("**Project versions found**")
        st.dataframe(project_versions, use_container_width=True)
        selected_version = st.selectbox(
            "Select project version",
            project_versions,
            format_func=best_label,
            key="d360_selected_project_version",
        )
        project_version_id = best_id(selected_version)

        if st.button("Fetch categories for selected project version"):
            try:
                client = Document360Client(api_token=api_token, base_url=base_url)
                categories_response = client.get_categories(project_version_id)
                st.session_state["d360_categories_response"] = categories_response
                st.success("Categories fetched successfully.")
            except Exception as exc:
                st.error(f"Could not fetch categories: {exc}")

        categories = extract_records(st.session_state.get("d360_categories_response", {}))
        if categories:
            st.markdown("**Categories found**")
            st.dataframe(categories, use_container_width=True)
            selected_category = st.selectbox(
                "Select target category",
                categories,
                format_func=best_label,
                key="d360_selected_category",
            )
            category_id = best_id(selected_category)
        else:
            category_id = "select_category_after_fetch"

        if team_accounts:
            st.markdown("**Team accounts found**")
            st.dataframe(team_accounts, use_container_width=True)
            selected_user = st.selectbox(
                "Select user/team account",
                team_accounts,
                format_func=best_label,
                key="d360_selected_user",
            )
            user_id = best_id(selected_user)
        else:
            user_id = "select_user_after_fetch"

        st.markdown("**Values to copy into `.env` later**")
        env_preview = f"""D360_API_TOKEN=your_document360_token_here
D360_BASE_URL={base_url}
D360_PROJECT_VERSION_ID={project_version_id}
D360_CATEGORY_ID={category_id}
D360_USER_ID={user_id}"""
        st.code(env_preview, language="bash")

        st.markdown("**Dry-run article payload preview**")
        st.caption("This proves the integration path without creating or publishing anything in Document360.")
        dry_title = "Sample Migrated Article from Readiness Tool"
        dry_slug = "sample-migrated-article-from-readiness-tool"
        dry_content = "# Sample Migrated Article\n\nThis is a dry-run payload generated by the migration readiness tool."
        dry_payload = {
            "title": dry_title,
            "slug": dry_slug,
            "content": dry_content,
            "project_version_id": project_version_id,
            "category_id": category_id,
            "user_id": user_id,
            "content_type": "markdown",
        }
        st.json(dry_payload)
    else:
        st.info("Click **Test Document360 connection** to fetch project versions and team accounts.")


with st.expander("Document360 connector demo", expanded=False):
    render_document360_connector_demo()

uploaded_files = st.file_uploader(
    "Upload documents",
    type=["docx", "pdf"],
    accept_multiple_files=True,
)


def get_analyzer():
    if analysis_mode.startswith("OpenAI"):
        return OpenAIMigrationAnalyzer()
    return RuleBasedMigrationAnalyzer()


def analyze_uploaded_file(uploaded_file) -> Dict[str, Any]:
    suffix = Path(uploaded_file.name).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Unsupported file type: {suffix}")

    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(uploaded_file.getvalue())
        tmp_path = Path(tmp.name)

    parsed_doc = parse_document(tmp_path)
    # Keep the user-facing file name rather than temp name.
    parsed_doc.file_name = uploaded_file.name
    metrics = extract_metrics(parsed_doc)
    extracted_images = extract_images_to_output(
        tmp_path,
        image_output_root,
        original_file_name=uploaded_file.name,
    )
    metrics["saved_image_count"] = len(extracted_images)
    metrics["image_output_folder"] = str(Path(image_output_root) / f"{Path(uploaded_file.name).stem.replace(' ', '_')}_{suffix.lstrip('.')}")
    parsed_with_text = parsed_doc.to_safe_dict(include_text=True)
    analysis = get_analyzer().analyze(parsed_with_text, metrics)
    result = build_result(parsed_doc.to_safe_dict(include_text=False), metrics, analysis)
    result["assets"] = {
        "images_output_root": str(image_output_root),
        "extracted_images": extracted_images,
    }
    return result | {"_text_preview": parsed_doc.text[:3000]}


if uploaded_files:
    if st.button("Analyze documents", type="primary"):
        results: List[Dict[str, Any]] = []
        errors: List[str] = []
        with st.spinner("Analyzing documents..."):
            for uploaded_file in uploaded_files:
                try:
                    results.append(analyze_uploaded_file(uploaded_file))
                except Exception as exc:
                    errors.append(f"{uploaded_file.name}: {exc}")
        st.session_state["results"] = results
        st.session_state["errors"] = errors

if "errors" in st.session_state and st.session_state["errors"]:
    for error in st.session_state["errors"]:
        st.error(error)

results = st.session_state.get("results", [])

if not results:
    st.info("Upload one or more `.docx` or `.pdf` files, then click **Analyze documents**.")
else:
    clean_results = [{k: v for k, v in r.items() if k != "_text_preview"} for r in results]
    summary_rows = []
    for result in results:
        title_slug = result["metrics"].get("title_slug_readiness", {})
        summary_rows.append({
            "File": result["document"]["file_name"],
            "Type": result["document"]["file_type"].upper(),
            "Pages": result["metrics"]["pages"],
            "Words": result["metrics"]["word_count"],
            "Paragraphs": result["metrics"]["paragraph_count"],
            "Headings": result["metrics"]["heading_count"],
            "Images": result["metrics"].get("images_count", 0),
            "Saved Images": result["metrics"].get("saved_image_count", 0),
            "Tables": result["metrics"].get("tables_count", 0),
            "OCR": "Yes" if result["metrics"].get("ocr_applied") else "No",
            "Title/Slug": title_slug.get("status"),
            "Readability": result["analysis"]["readability_level"],
            "Score /100": result["analysis"]["readiness_score"],
            "Decision": result["analysis"]["migration_readiness"],
        })

    df = pd.DataFrame(summary_rows)
    st.subheader("Migration Readiness Dashboard")
    col1, col2, col3, col4, col5, col6 = st.columns(6)
    col1.metric("Documents", len(results))
    col2.metric("Average score /100", round(df["Score /100"].mean(), 1))
    col3.metric("Total words", int(df["Words"].sum()))
    col4.metric("Total images", int(df["Images"].sum()))
    col5.metric("Saved images", int(df["Saved Images"].sum()))
    col6.metric("Ready docs", int(df["Decision"].str.startswith("Ready", na=False).sum()))
    st.dataframe(df, use_container_width=True, hide_index=True)

    tab_details, tab_json, tab_download = st.tabs(["Detailed analysis", "JSON output", "Downloads"])

    with tab_details:
        for result in results:
            with st.expander(f"{result['document']['file_name']} — {result['analysis']['migration_readiness']}", expanded=True):
                m = result["metrics"]
                a = result["analysis"]
                title_slug = m.get("title_slug_readiness", {})
                st.write(a["executive_summary"])
                c1, c2, c3, c4, c5, c6, c7, c8 = st.columns(8)
                c1.metric("Pages", m["pages"])
                c2.metric("Words", m["word_count"])
                c3.metric("Paragraphs", m["paragraph_count"])
                c4.metric("Headings", m["heading_count"])
                c5.metric("Images", m.get("images_count", 0))
                c6.metric("Saved images", m.get("saved_image_count", 0))
                c7.metric("Avg words/para", m["average_words_per_paragraph"])
                c8.metric("Score /100", a["readiness_score"])

                st.markdown("**Title and slug readiness**")
                st.write({
                    "status": title_slug.get("status"),
                    "title_candidate": title_slug.get("title_candidate"),
                    "slug_candidate": title_slug.get("slug_candidate"),
                    "issues": title_slug.get("issues", []),
                })

                if result.get("assets", {}).get("extracted_images"):
                    st.markdown("**Extracted image files**")
                    st.caption(f"Saved to: {m.get('image_output_folder')}")
                    image_files = result["assets"]["extracted_images"]
                    st.write([img.get("saved_file_name") for img in image_files[:20]])
                    if show_image_preview:
                        preview_cols = st.columns(3)
                        for idx, image_meta in enumerate(image_files[:6]):
                            image_path = image_meta.get("saved_path")
                            if image_path and Path(image_path).exists():
                                preview_cols[idx % 3].image(image_path, caption=image_meta.get("saved_file_name"), use_container_width=True)

                if m.get("ocr_applied"):
                    st.info(f"OCR processed {m.get('ocr_pages_processed', 0)} scanned/low-text page(s). Manually review OCR text for errors.")

                st.markdown("**Suggestions**")
                for suggestion in a.get("suggestions", []):
                    st.markdown(f"- {suggestion}")
                if a.get("risk_flags"):
                    st.markdown("**Risk flags**")
                    st.write(a.get("risk_flags"))
                if result["structure"].get("headings"):
                    st.markdown("**Detected headings**")
                    st.write(result["structure"]["headings"][:30])
                if result.get("warnings"):
                    st.warning("; ".join(result["warnings"]))
                if show_text_preview:
                    st.markdown("**Extracted text preview**")
                    st.text(result.get("_text_preview", ""))

    with tab_json:
        st.json(clean_results)

    with tab_download:
        combined_json = json.dumps(clean_results, indent=2, ensure_ascii=False)
        csv_data = build_csv_export(clean_results)
        excel_data = build_excel_export(clean_results)

        st.download_button("Download combined JSON", combined_json, "migration_readiness_results.json", "application/json")
        st.download_button("Download CSV summary", csv_data, "migration_readiness_summary.csv", "text/csv")
        st.download_button(
            "Download Excel summary",
            excel_data,
            "migration_readiness_summary.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("migration_readiness_summary.csv", csv_data)
            zf.writestr("migration_readiness_summary.xlsx", excel_data)
            for result in clean_results:
                file_path = Path(result["document"]["file_name"])
                safe_name = f"{file_path.stem}_{file_path.suffix.lower().lstrip('.')}".replace(" ", "_")
                zf.writestr(f"{safe_name}.json", json.dumps(result, indent=2, ensure_ascii=False))
                zf.writestr(f"{safe_name}.md", build_markdown_report(result))
                for image_meta in result.get("assets", {}).get("extracted_images", []):
                    image_path = Path(image_meta.get("saved_path", ""))
                    if image_path.exists():
                        zf.write(image_path, arcname=f"extracted_images/{safe_name}/{image_path.name}")
        st.download_button(
            "Download all reports as ZIP",
            zip_buffer.getvalue(),
            "migration_readiness_reports.zip",
            "application/zip",
        )
