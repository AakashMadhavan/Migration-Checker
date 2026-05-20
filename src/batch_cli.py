from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any, Dict, List

from .ai_analyzer import OpenAIMigrationAnalyzer, RuleBasedMigrationAnalyzer
from .document_parser import SUPPORTED_EXTENSIONS, parse_document
from .image_extractor import extract_images_to_output
from .metrics import extract_metrics
from .reporting import (
    build_result,
    save_csv_export,
    save_excel_export,
    save_json_report,
    save_markdown_report,
)


def analyze_file(path: Path, output_dir: Path, use_openai: bool = False) -> Dict[str, Any]:
    analyzer = OpenAIMigrationAnalyzer() if use_openai else RuleBasedMigrationAnalyzer()
    parsed_doc = parse_document(path)
    parsed = parsed_doc.to_safe_dict(include_text=True)
    metrics = extract_metrics(parsed_doc)
    extracted_images = extract_images_to_output(path, output_dir / "extracted_images", original_file_name=path.name)
    metrics["saved_image_count"] = len(extracted_images)
    metrics["image_output_folder"] = str(output_dir / "extracted_images" / f"{path.stem.replace(' ', '_')}_{path.suffix.lower().lstrip('.')}")
    analysis = analyzer.analyze(parsed, metrics)
    result = build_result(parsed_doc.to_safe_dict(include_text=False), metrics, analysis)
    result["assets"] = {
        "images_output_root": str(output_dir / "extracted_images"),
        "extracted_images": extracted_images,
    }

    safe_stem = f"{path.stem}_{path.suffix.lower().lstrip('.')}".replace(" ", "_")
    json_path = output_dir / f"{safe_stem}_migration_readiness.json"
    md_path = output_dir / f"{safe_stem}_migration_readiness.md"
    save_json_report(result, json_path)
    save_markdown_report(result, md_path)
    result["_json_path"] = str(json_path)
    result["_markdown_path"] = str(md_path)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze DOCX/PDF files for migration readiness.")
    parser.add_argument("input", help="File or folder containing .docx/.pdf files")
    parser.add_argument("--output", "-o", default="output", help="Output folder for reports")
    parser.add_argument("--openai", action="store_true", help="Use OpenAI analysis if OPENAI_API_KEY is available")
    parser.add_argument("--no-summary", action="store_true", help="Do not create combined CSV/XLSX summary exports")
    args = parser.parse_args()

    input_path = Path(args.input)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    if input_path.is_file():
        files = [input_path]
    else:
        files = [p for p in input_path.rglob("*") if p.suffix.lower() in SUPPORTED_EXTENSIONS]

    if not files:
        raise SystemExit("No supported .docx or .pdf files found.")

    results: List[Dict[str, Any]] = []
    for file_path in files:
        result = analyze_file(file_path, output_dir, use_openai=args.openai)
        results.append({k: v for k, v in result.items() if not k.startswith("_")})
        print(f"Created: {result['_json_path']}")
        if result.get("assets", {}).get("extracted_images"):
            print(f"Extracted images: {result['metrics'].get('saved_image_count', 0)} -> {result['metrics'].get('image_output_folder')}")

    if not args.no_summary:
        csv_path = output_dir / "migration_readiness_summary.csv"
        xlsx_path = output_dir / "migration_readiness_summary.xlsx"
        save_csv_export(results, csv_path)
        save_excel_export(results, xlsx_path)
        print(f"Created: {csv_path}")
        print(f"Created: {xlsx_path}")


if __name__ == "__main__":
    main()
