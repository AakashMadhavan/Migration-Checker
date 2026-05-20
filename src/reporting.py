from __future__ import annotations

import csv
import io
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List


def build_result(parsed: Dict[str, Any], metrics: Dict[str, Any], analysis: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "generated_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        "document": {
            "file_name": parsed["file_name"],
            "file_type": parsed["file_type"],
            "pages": parsed["pages"],
        },
        "metrics": metrics,
        "analysis": analysis,
        "structure": {
            "headings": parsed.get("headings", []),
            "sections": parsed.get("sections", []),
        },
        "warnings": parsed.get("extraction_warnings", []),
    }


def save_json_report(result: Dict[str, Any], output_path: str | Path) -> None:
    Path(output_path).write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")


def build_markdown_report(result: Dict[str, Any]) -> str:
    doc = result["document"]
    metrics = result["metrics"]
    analysis = result["analysis"]
    headings = result["structure"].get("headings", [])
    warnings = result.get("warnings", [])
    title_slug = metrics.get("title_slug_readiness", {})

    lines: List[str] = []
    lines.append(f"# Migration Readiness Report: {doc['file_name']}")
    lines.append("")
    lines.append(f"**Generated at:** {result['generated_at']}")
    lines.append("")
    lines.append("## Decision")
    lines.append(f"- **Migration readiness:** {analysis.get('migration_readiness')}")
    lines.append(f"- **Readiness score:** {analysis.get('readiness_score')}/100")
    lines.append(f"- **Readability:** {analysis.get('readability_level')}")
    lines.append(f"- **Structure:** {analysis.get('structural_quality')}")
    lines.append(f"- **Summary:** {analysis.get('executive_summary')}")
    lines.append("")
    lines.append("## Key Metrics")
    metric_rows = [
        ("Pages", metrics.get("pages")),
        ("Words", metrics.get("word_count")),
        ("Paragraphs", metrics.get("paragraph_count")),
        ("Headings/sections", metrics.get("heading_count")),
        ("Average words per paragraph", metrics.get("average_words_per_paragraph")),
        ("Long paragraphs", metrics.get("long_paragraph_count")),
        ("Tables", metrics.get("tables_count")),
        ("Images detected", metrics.get("images_count")),
        ("Images saved", metrics.get("saved_image_count")),
        ("OCR applied", metrics.get("ocr_applied")),
        ("OCR pages processed", metrics.get("ocr_pages_processed")),
        ("Unsupported HTML issues", metrics.get("unsupported_html_issue_count")),
        ("Encoding/OCR noise ratio", metrics.get("unusual_character_ratio")),
    ]
    for name, value in metric_rows:
        lines.append(f"- **{name}:** {value}")
    lines.append("")
    if metrics.get("saved_image_count"):
        lines.append("## Extracted Images")
        lines.append(f"- **Images saved:** {metrics.get('saved_image_count')}")
        lines.append(f"- **Output folder:** `{metrics.get('image_output_folder')}`")
        extracted = result.get("assets", {}).get("extracted_images", [])
        for image_meta in extracted[:20]:
            lines.append(f"- {image_meta.get('saved_file_name')} ({image_meta.get('size_bytes')} bytes)")
        lines.append("")

    lines.append("## Title and Slug Readiness")
    lines.append(f"- **Status:** {title_slug.get('status')}")
    lines.append(f"- **Title candidate:** {title_slug.get('title_candidate')}")
    lines.append(f"- **Slug candidate:** `{title_slug.get('slug_candidate')}`")
    lines.append(f"- **Issues:** {', '.join(title_slug.get('issues', [])) or 'None'}")
    if title_slug.get("suggestions"):
        lines.append("- **Title/slug suggestions:**")
        for item in title_slug.get("suggestions", []):
            lines.append(f"  - {item}")
    lines.append("")
    lines.append("## Strengths")
    for item in analysis.get("strengths", []):
        lines.append(f"- {item}")
    lines.append("")
    lines.append("## Suggestions")
    for item in analysis.get("suggestions", []):
        lines.append(f"- {item}")
    if analysis.get("risk_flags"):
        lines.append("")
        lines.append("## Risk Flags")
        for flag in analysis.get("risk_flags", []):
            lines.append(f"- `{flag}`")
    if headings:
        lines.append("")
        lines.append("## Detected Headings")
        for heading in headings[:30]:
            lines.append(f"- {heading}")
    if warnings:
        lines.append("")
        lines.append("## Parser Warnings")
        for warning in warnings:
            lines.append(f"- {warning}")
    lines.append("")
    lines.append(f"_Analysis method: {analysis.get('analysis_method')}_")
    return "\n".join(lines)


def save_markdown_report(result: Dict[str, Any], output_path: str | Path) -> None:
    Path(output_path).write_text(build_markdown_report(result), encoding="utf-8")


def flatten_result_for_export(result: Dict[str, Any]) -> Dict[str, Any]:
    doc = result.get("document", {})
    metrics = result.get("metrics", {})
    analysis = result.get("analysis", {})
    title_slug = metrics.get("title_slug_readiness", {})
    return {
        "file_name": doc.get("file_name"),
        "file_type": str(doc.get("file_type", "")).upper(),
        "pages": metrics.get("pages"),
        "word_count": metrics.get("word_count"),
        "paragraph_count": metrics.get("paragraph_count"),
        "heading_count": metrics.get("heading_count"),
        "section_count": metrics.get("section_count"),
        "avg_words_per_paragraph": metrics.get("average_words_per_paragraph"),
        "long_paragraph_count": metrics.get("long_paragraph_count"),
        "tables_count": metrics.get("tables_count"),
        "images_count": metrics.get("images_count"),
        "saved_image_count": metrics.get("saved_image_count"),
        "image_output_folder": metrics.get("image_output_folder"),
        "ocr_applied": metrics.get("ocr_applied"),
        "ocr_pages_processed": metrics.get("ocr_pages_processed"),
        "title_candidate": title_slug.get("title_candidate"),
        "slug_candidate": title_slug.get("slug_candidate"),
        "title_slug_status": title_slug.get("status"),
        "title_slug_issues": "; ".join(title_slug.get("issues", [])),
        "readability_level": analysis.get("readability_level"),
        "readiness_score_100": analysis.get("readiness_score"),
        "migration_readiness": analysis.get("migration_readiness"),
        "content_clarity": analysis.get("content_clarity"),
        "content_consistency": analysis.get("content_consistency"),
        "structural_quality": analysis.get("structural_quality"),
        "risk_flags": "; ".join(analysis.get("risk_flags", [])),
        "top_suggestions": " | ".join(analysis.get("suggestions", [])[:5]),
        "warnings": " | ".join(result.get("warnings", [])),
    }


def flatten_results_for_export(results: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [flatten_result_for_export(r) for r in results]


def build_csv_export(results: Iterable[Dict[str, Any]]) -> str:
    rows = flatten_results_for_export(results)
    output = io.StringIO()
    if not rows:
        return ""
    writer = csv.DictWriter(output, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def save_csv_export(results: Iterable[Dict[str, Any]], output_path: str | Path) -> None:
    Path(output_path).write_text(build_csv_export(results), encoding="utf-8")


def build_excel_export(results: Iterable[Dict[str, Any]]) -> bytes:
    import pandas as pd

    clean_results = list(results)
    summary_rows = flatten_results_for_export(clean_results)
    summary_df = pd.DataFrame(summary_rows)

    issue_rows: List[Dict[str, Any]] = []
    for result in clean_results:
        file_name = result.get("document", {}).get("file_name")
        title_slug = result.get("metrics", {}).get("title_slug_readiness", {})
        for issue in title_slug.get("issues", []):
            issue_rows.append({"file_name": file_name, "issue_type": "title_slug", "issue": issue})
        for flag in result.get("analysis", {}).get("risk_flags", []):
            issue_rows.append({"file_name": file_name, "issue_type": "risk_flag", "issue": flag})
        for warning in result.get("warnings", []):
            issue_rows.append({"file_name": file_name, "issue_type": "parser_warning", "issue": warning})
    issues_df = pd.DataFrame(issue_rows)

    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        summary_df.to_excel(writer, sheet_name="Summary", index=False)
        if not issues_df.empty:
            issues_df.to_excel(writer, sheet_name="Issues", index=False)
        else:
            pd.DataFrame([{"message": "No issues found"}]).to_excel(writer, sheet_name="Issues", index=False)

        workbook = writer.book
        for sheet_name in writer.sheets:
            worksheet = writer.sheets[sheet_name]
            worksheet.freeze_panes = "A2"
            for column_cells in worksheet.columns:
                max_length = 0
                column_letter = column_cells[0].column_letter
                for cell in column_cells:
                    value = "" if cell.value is None else str(cell.value)
                    max_length = max(max_length, len(value))
                worksheet.column_dimensions[column_letter].width = min(max(max_length + 2, 12), 45)
            for cell in worksheet[1]:
                cell.style = "Headline 4"
    return output.getvalue()


def save_excel_export(results: Iterable[Dict[str, Any]], output_path: str | Path) -> None:
    Path(output_path).write_bytes(build_excel_export(results))
