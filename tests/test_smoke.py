
from pathlib import Path

from src.ai_analyzer import RuleBasedMigrationAnalyzer
from src.document_parser import ParsedDocument
from src.metrics import extract_metrics


def test_metrics_and_analysis_smoke():
    doc = ParsedDocument(
        file_name="sample.docx",
        file_type="docx",
        text="Introduction\n\nThis is a simple paragraph. It is clear and readable.",
        pages=1,
        paragraphs=["This is a simple paragraph. It is clear and readable."],
        headings=["Introduction"],
        sections=[{"title": "Introduction"}],
    )
    metrics = extract_metrics(doc)
    analysis = RuleBasedMigrationAnalyzer().analyze(doc.to_safe_dict(include_text=True), metrics)
    assert metrics["word_count"] > 0
    assert analysis["readiness_score"] >= 0
