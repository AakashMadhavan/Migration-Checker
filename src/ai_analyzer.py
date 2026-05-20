from __future__ import annotations

import json
import os
from typing import Any, Dict, List


class RuleBasedMigrationAnalyzer:
    """Deterministic AI-style analyzer.

    This fallback produces consistent migration-readiness recommendations without
    needing an API key. If OPENAI_API_KEY is configured, the Streamlit UI can call
    OpenAI and still fall back to this class on failure.
    """

    def analyze(self, parsed: Dict[str, Any], metrics: Dict[str, Any]) -> Dict[str, Any]:
        score = self._score(metrics)
        readability = self._readability(metrics)
        clarity = self._clarity(metrics)
        structure = self._structure(metrics)
        consistency = self._consistency(metrics)
        readiness = self._readiness_label(score)
        suggestions = self._suggestions(metrics, readiness)
        strengths = self._strengths(metrics)
        risk_flags = self._risk_flags(metrics)

        return {
            "readiness_score": score,
            "readiness_score_scale": "0-100",
            "readability_level": readability,
            "content_clarity": clarity,
            "content_consistency": consistency,
            "structural_quality": structure,
            "migration_readiness": readiness,
            "strengths": strengths,
            "risk_flags": risk_flags,
            "suggestions": suggestions,
            "executive_summary": self._summary(readiness, score, readability, structure, risk_flags),
            "analysis_method": "rule-based local analyzer",
        }

    def _score(self, m: Dict[str, Any]) -> int:
        score = 100
        if m["word_count"] == 0:
            return 0
        if m["word_count"] < 80:
            score -= 12
        if m["paragraph_count"] == 0:
            score -= 25
        if m["heading_count"] == 0 and m["word_count"] > 300:
            score -= 15
        if m["word_count"] > 800 and m["heading_count"] / max(m["word_count"], 1) < 1 / 900:
            score -= 8
        if m["average_words_per_paragraph"] > 120:
            score -= 16
        elif m["average_words_per_paragraph"] > 80:
            score -= 8
        if m["long_paragraph_count"] > 10:
            score -= 14
        elif m["long_paragraph_count"] > 3:
            score -= 8
        if m["very_long_paragraph_count"] > 0:
            score -= min(10, m["very_long_paragraph_count"] * 2)
        if m["unsupported_html_issue_count"] > 0:
            score -= 12
        if m["unusual_character_ratio"] > 0.03:
            score -= 18
        elif m["unusual_character_ratio"] > 0.01:
            score -= 9
        if m["page_artifact_count"] > max(5, m["pages"]):
            score -= 8
        if m["readability_scores"]["flesch_kincaid_grade"] > 14:
            score -= 10
        elif m["readability_scores"]["flesch_kincaid_grade"] > 11:
            score -= 5
        if m["duplicate_heading_count"] > 0:
            score -= min(8, m["duplicate_heading_count"] * 2)
        title_status = m.get("title_slug_readiness", {}).get("status")
        if title_status == "Not ready":
            score -= 10
        elif title_status == "Needs review":
            score -= 4
        if m.get("extraction_warnings"):
            score -= min(10, len(m["extraction_warnings"]) * 4)
        return max(0, min(100, int(score)))

    def _readability(self, m: Dict[str, Any]) -> str:
        grade = m["readability_scores"]["flesch_kincaid_grade"]
        avg_sentence = m["average_words_per_sentence"]
        if grade <= 8 and avg_sentence <= 18:
            return "Easy"
        if grade <= 12 and avg_sentence <= 26:
            return "Medium"
        return "Complex"

    def _clarity(self, m: Dict[str, Any]) -> str:
        if m["unusual_character_ratio"] > 0.02 or m["very_long_paragraph_count"] > 3:
            return "Needs improvement"
        if m["long_paragraph_count"] > 3 or m["average_words_per_sentence"] > 26:
            return "Fair"
        return "Good"

    def _structure(self, m: Dict[str, Any]) -> str:
        if m["heading_count"] == 0 and m["word_count"] > 300:
            return "Fragmented / missing headings"
        if m["average_words_per_paragraph"] > 120:
            return "Fragmented / dense paragraphs"
        if m["heading_count"] >= 2 and m["paragraph_count"] >= 3:
            return "Well-organized"
        return "Basic structure"

    def _consistency(self, m: Dict[str, Any]) -> str:
        if m["duplicate_heading_count"] > 3 or m["unusual_character_ratio"] > 0.03:
            return "Inconsistent"
        if m["duplicate_heading_count"] > 0 or m["unsupported_html_issue_count"] > 0:
            return "Minor issues"
        return "Consistent"

    def _readiness_label(self, score: int) -> str:
        if score >= 85:
            return "Ready for migration"
        if score >= 70:
            return "Mostly ready; minor cleanup recommended"
        if score >= 50:
            return "Requires restructuring before migration"
        return "Not ready; major cleanup required"

    def _suggestions(self, m: Dict[str, Any], readiness: str) -> List[str]:
        suggestions: List[str] = []
        title_slug = m.get("title_slug_readiness", {})
        if m["heading_count"] == 0 and m["word_count"] > 300:
            suggestions.append("Add clear H2/H3 headings so the document can map cleanly into knowledge-base sections.")
        if m["average_words_per_paragraph"] > 80 or m["long_paragraph_count"] > 0:
            suggestions.append("Split long paragraphs into shorter task-based blocks; target 40–80 words per paragraph for help-center readability.")
        if m["readability_scores"]["flesch_kincaid_grade"] > 11:
            suggestions.append("Simplify long sentences and replace heavy wording with direct, procedural language.")
        if m["unsupported_html_issue_count"] > 0:
            suggestions.append("Review unsupported/custom HTML tags before importing into Document360 or another knowledge-base editor.")
        if m["unusual_character_ratio"] > 0.01:
            suggestions.append("Clean encoding/OCR artifacts and special symbols that may break formatting after migration.")
        if m["duplicate_heading_count"] > 0:
            suggestions.append("Rename duplicate headings so each migrated article section has a unique title and URL slug.")
        if title_slug.get("status") != "Ready":
            suggestions.extend(title_slug.get("suggestions", []))
        if m["page_artifact_count"] > max(5, m["pages"]):
            suggestions.append("Remove repeated page headers/footers before migration to avoid noisy article content.")
        if m["tables_count"] > 0:
            suggestions.append("Check tables after migration because table formatting can change between Word/PDF and knowledge-base editors.")
        if m["images_count"] > 0:
            suggestions.append("Validate image placement, alt text, and captions after import.")
        if m.get("ocr_applied"):
            suggestions.append("Review OCR-extracted text manually because scanned PDF text may contain recognition errors.")
        # Preserve order while removing duplicates.
        suggestions = list(dict.fromkeys(suggestions))
        if not suggestions:
            suggestions.append("Document is in good condition. Perform a final visual review after importing into the target knowledge base.")
        return suggestions

    def _strengths(self, m: Dict[str, Any]) -> List[str]:
        strengths = []
        if m["heading_count"] > 0:
            strengths.append("Contains detectable headings/sections.")
        if m["paragraph_count"] > 0 and m["average_words_per_paragraph"] <= 80:
            strengths.append("Paragraph length is suitable for web documentation.")
        if m["unsupported_html_issue_count"] == 0:
            strengths.append("No unsupported HTML patterns were detected in extracted text.")
        if m["unusual_character_ratio"] <= 0.01:
            strengths.append("Text extraction appears clean with low encoding noise.")
        if m.get("title_slug_readiness", {}).get("status") == "Ready":
            strengths.append("Title and URL slug candidate are migration-ready.")
        return strengths or ["Readable content was extracted successfully."]

    def _risk_flags(self, m: Dict[str, Any]) -> List[str]:
        flags = []
        if m["word_count"] == 0:
            flags.append("empty_or_image_only_document")
        if m["heading_count"] == 0 and m["word_count"] > 300:
            flags.append("missing_structure")
        if m["long_paragraph_count"] > 0:
            flags.append("long_paragraphs")
        if m["unsupported_html_issue_count"] > 0:
            flags.append("unsupported_html")
        if m["unusual_character_ratio"] > 0.01:
            flags.append("encoding_or_ocr_noise")
        if m.get("title_slug_readiness", {}).get("status") != "Ready":
            flags.append("title_or_slug_needs_review")
        if m.get("ocr_applied"):
            flags.append("ocr_text_needs_manual_review")
        if m.get("extraction_warnings"):
            flags.append("parser_warnings")
        return flags

    def _summary(self, readiness: str, score: int, readability: str, structure: str, risk_flags: List[str]) -> str:
        risk_text = ", ".join(risk_flags) if risk_flags else "no major risk flags"
        return (
            f"Migration decision: {readiness}. Score: {score}/100. "
            f"Readability is {readability}. Structure assessment: {structure}. "
            f"Detected risks: {risk_text}."
        )


class OpenAIMigrationAnalyzer:
    """Optional OpenAI-backed analyzer with local fallback.

    To enable it, install the `openai` package and set OPENAI_API_KEY.
    """

    def __init__(self, model: str = "gpt-4.1-mini") -> None:
        self.model = model
        self.fallback = RuleBasedMigrationAnalyzer()

    def analyze(self, parsed: Dict[str, Any], metrics: Dict[str, Any]) -> Dict[str, Any]:
        if not os.getenv("OPENAI_API_KEY"):
            result = self.fallback.analyze(parsed, metrics)
            result["analysis_method"] = "rule-based local analyzer (OPENAI_API_KEY not set)"
            return result
        try:
            from openai import OpenAI

            client = OpenAI()
            excerpt = (parsed.get("text") or "")[:8000]
            prompt = {
                "instruction": "Analyze this document for migration readiness. Return strict JSON only.",
                "metrics": metrics,
                "headings": parsed.get("headings", [])[:50],
                "text_excerpt": excerpt,
                "schema": {
                    "readiness_score": "integer 0-100",
                    "readiness_score_scale": "0-100",
                    "readability_level": "Easy | Medium | Complex",
                    "content_clarity": "Good | Fair | Needs improvement",
                    "content_consistency": "Consistent | Minor issues | Inconsistent",
                    "structural_quality": "Well-organized | Basic structure | Fragmented / missing headings | Fragmented / dense paragraphs",
                    "migration_readiness": "Ready for migration | Mostly ready; minor cleanup recommended | Requires restructuring before migration | Not ready; major cleanup required",
                    "strengths": ["string"],
                    "risk_flags": ["string"],
                    "suggestions": ["string"],
                    "executive_summary": "string",
                },
            }
            response = client.chat.completions.create(
                model=self.model,
                temperature=0.1,
                messages=[
                    {"role": "system", "content": "You are a content migration QA analyst. Return valid JSON only."},
                    {"role": "user", "content": json.dumps(prompt)},
                ],
            )
            content = response.choices[0].message.content or "{}"
            result = json.loads(content)
            result.setdefault("readiness_score_scale", "0-100")
            result["analysis_method"] = f"OpenAI model: {self.model}"
            return result
        except Exception as exc:
            result = self.fallback.analyze(parsed, metrics)
            result["analysis_method"] = f"rule-based local analyzer (OpenAI call failed: {exc})"
            return result
