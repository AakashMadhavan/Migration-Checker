from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from typing import Any, Dict, List, Tuple

from .document_parser import ParsedDocument, count_words


UNSUPPORTED_HTML_PATTERNS = [
    r"<\s*script\b",
    r"<\s*marquee\b",
    r"<\s*blink\b",
    r"onmouseover\s*=",
    r"onerror\s*=",
    r"javascript:",
    r"<\s*editor360-custom-block\b",
]

TITLE_MAX_LENGTH = 300
TITLE_RECOMMENDED_LENGTH = 70
SLUG_RECOMMENDED_MAX_LENGTH = 120


def extract_metrics(parsed: ParsedDocument) -> Dict[str, Any]:
    text = parsed.text or ""
    paragraphs = [p for p in parsed.paragraphs if count_words(p) > 0]
    words = tokenize_words(text)
    word_count = len(words)
    paragraph_count = len(paragraphs)
    heading_count = len(parsed.headings)
    sentence_count = count_sentences(text)
    avg_words_per_paragraph = round(word_count / paragraph_count, 2) if paragraph_count else 0
    avg_words_per_sentence = round(word_count / sentence_count, 2) if sentence_count else 0
    long_paragraphs = [p for p in paragraphs if count_words(p) >= 120]
    very_long_paragraphs = [p for p in paragraphs if count_words(p) >= 200]
    duplicate_headings = find_duplicates(parsed.headings)
    page_artifacts = len(re.findall(r"\bPage\s*:?\s*\d+\s*(of\s*\d+)?\b", text, flags=re.I))
    unsupported_html_hits = find_pattern_hits(text, UNSUPPORTED_HTML_PATTERNS)
    unusual_char_ratio = calculate_unusual_character_ratio(text)
    list_like_lines = count_list_like_lines(text)
    url_count = len(re.findall(r"https?://\S+", text))
    internal_anchor_count = len(re.findall(r"#[A-Za-z0-9_-]+", text))
    acronym_count = len(re.findall(r"\b[A-Z]{2,}\b", text))
    flesch = flesch_reading_ease(text)
    grade = flesch_kincaid_grade(text)
    title_slug_readiness = assess_title_slug_readiness(parsed)

    return {
        "file_name": parsed.file_name,
        "file_type": parsed.file_type,
        "pages": parsed.pages,
        "word_count": word_count,
        "paragraph_count": paragraph_count,
        "heading_count": heading_count,
        "section_count": len(parsed.sections) or heading_count,
        "sentence_count": sentence_count,
        "average_words_per_paragraph": avg_words_per_paragraph,
        "average_words_per_sentence": avg_words_per_sentence,
        "long_paragraph_count": len(long_paragraphs),
        "very_long_paragraph_count": len(very_long_paragraphs),
        "duplicate_heading_count": len(duplicate_headings),
        "duplicate_headings": duplicate_headings,
        "tables_count": parsed.tables_count,
        "images_count": parsed.images_count,
        "list_like_line_count": list_like_lines,
        "url_count": url_count,
        "internal_anchor_count": internal_anchor_count,
        "acronym_count": acronym_count,
        "unsupported_html_issue_count": len(unsupported_html_hits),
        "unsupported_html_hits": unsupported_html_hits,
        "page_artifact_count": page_artifacts,
        "unusual_character_ratio": round(unusual_char_ratio, 4),
        "title_slug_readiness": title_slug_readiness,
        "ocr_applied": bool(parsed.metadata.get("ocr_applied")),
        "ocr_pages_processed": int(parsed.metadata.get("ocr_pages_processed") or 0),
        "readability_scores": {
            "flesch_reading_ease": round(flesch, 2),
            "flesch_kincaid_grade": round(grade, 2),
        },
        "extraction_warnings": parsed.extraction_warnings,
    }


def assess_title_slug_readiness(parsed: ParsedDocument) -> Dict[str, Any]:
    title_source, title = extract_title_candidate(parsed)
    title = normalize_spaces(title)
    slug = slugify(title)
    issues: List[str] = []
    suggestions: List[str] = []

    if not title:
        issues.append("missing_title")
        suggestions.append("Add a clear article title before migration.")
    if title and len(title) > TITLE_MAX_LENGTH:
        issues.append("title_exceeds_document360_limit")
        suggestions.append(f"Shorten the title to {TITLE_MAX_LENGTH} characters or fewer.")
    elif title and len(title) > TITLE_RECOMMENDED_LENGTH:
        issues.append("title_long_for_knowledge_base")
        suggestions.append(f"Consider shortening the title to around {TITLE_RECOMMENDED_LENGTH} characters for easier scanning.")
    if title and re.search(r"\s{2,}", title):
        issues.append("extra_spaces_in_title")
        suggestions.append("Remove repeated spaces from the title.")
    if title and re.search(r"[\n\r\t]", title):
        issues.append("line_breaks_in_title")
        suggestions.append("Remove line breaks or tabs from the title.")
    if title and re.search(r"[^\w\s\-:,/&()'\"?]+", title, flags=re.UNICODE):
        issues.append("special_characters_in_title")
        suggestions.append("Review special symbols in the title because they may be removed from the generated URL slug.")
    if not slug:
        issues.append("empty_slug")
        suggestions.append("Use at least one alphanumeric word in the title so a valid slug can be generated.")
    if slug and len(slug) > SLUG_RECOMMENDED_MAX_LENGTH:
        issues.append("slug_too_long")
        suggestions.append(f"Shorten the title/slug to around {SLUG_RECOMMENDED_MAX_LENGTH} characters for cleaner URLs.")
    generic_file_titles = {"document", "untitled", "new document", "sample", "test"}
    if title_source == "file_name" and title.lower() in generic_file_titles:
        issues.append("generic_file_name_title")
        suggestions.append("Rename the file or add a clear H1/H2 heading before migration so the article title is meaningful.")

    if not issues:
        status = "Ready"
    elif any(issue in issues for issue in ["missing_title", "title_exceeds_document360_limit", "empty_slug"]):
        status = "Not ready"
    else:
        status = "Needs review"

    return {
        "status": status,
        "title_candidate": title,
        "title_source": title_source,
        "title_length": len(title),
        "slug_candidate": slug,
        "slug_length": len(slug),
        "issues": issues,
        "suggestions": suggestions,
        "rules": {
            "title_max_length": TITLE_MAX_LENGTH,
            "title_recommended_length": TITLE_RECOMMENDED_LENGTH,
            "slug_recommended_max_length": SLUG_RECOMMENDED_MAX_LENGTH,
        },
    }


def extract_title_candidate(parsed: ParsedDocument) -> Tuple[str, str]:
    # Document360 import flows commonly generate the article name and slug from
    # the uploaded file name, so the file name is the safest default candidate.
    file_title = normalize_spaces(parsed.file_name.rsplit(".", 1)[0].replace("_", " ").replace("-", " "))
    if file_title and len(file_title) <= TITLE_MAX_LENGTH:
        return "file_name", file_title

    generic_titles = {
        "plans supporting this feature",
        "page",
        "note",
        "caution",
        "pro tip",
        "powered by document360",
    }
    for heading in parsed.headings:
        heading = normalize_spaces(heading)
        normalized = re.sub(r"[^a-z0-9 ]", "", heading.lower()).strip()
        if normalized in generic_titles:
            continue
        if 1 <= count_words(heading) <= 18 and len(heading) <= TITLE_MAX_LENGTH:
            return "first_detected_heading", heading
    for paragraph in parsed.paragraphs[:8]:
        paragraph = normalize_spaces(paragraph)
        normalized = re.sub(r"[^a-z0-9 ]", "", paragraph.lower()).strip()
        if normalized in generic_titles:
            continue
        if 1 <= count_words(paragraph) <= 18 and len(paragraph) <= TITLE_MAX_LENGTH:
            return "early_short_paragraph", paragraph
    return "missing", ""

def normalize_spaces(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def slugify(value: str) -> str:
    value = unicodedata.normalize("NFKD", value or "")
    value = value.encode("ascii", "ignore").decode("ascii")
    value = re.sub(r"[^A-Za-z0-9\s-]", "", value).strip().lower()
    value = re.sub(r"[\s-]+", "-", value)
    return value.strip("-")


def tokenize_words(text: str) -> List[str]:
    return re.findall(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)?", text or "")


def count_sentences(text: str) -> int:
    parts = re.split(r"[.!?]+", text or "")
    return max(1, len([p for p in parts if len(p.strip()) > 2])) if text.strip() else 0


def syllable_count(word: str) -> int:
    word = re.sub(r"[^a-z]", "", word.lower())
    if not word:
        return 0
    vowels = "aeiouy"
    count = 0
    previous_is_vowel = False
    for char in word:
        is_vowel = char in vowels
        if is_vowel and not previous_is_vowel:
            count += 1
        previous_is_vowel = is_vowel
    if word.endswith("e") and count > 1:
        count -= 1
    return max(count, 1)


def total_syllables(text: str) -> int:
    return sum(syllable_count(w) for w in tokenize_words(text))


def flesch_reading_ease(text: str) -> float:
    words = tokenize_words(text)
    sentence_count = count_sentences(text)
    if not words or not sentence_count:
        return 0.0
    syllables = total_syllables(text)
    return 206.835 - 1.015 * (len(words) / sentence_count) - 84.6 * (syllables / len(words))


def flesch_kincaid_grade(text: str) -> float:
    words = tokenize_words(text)
    sentence_count = count_sentences(text)
    if not words or not sentence_count:
        return 0.0
    syllables = total_syllables(text)
    return 0.39 * (len(words) / sentence_count) + 11.8 * (syllables / len(words)) - 15.59


def find_duplicates(items: List[str]) -> List[str]:
    counts = Counter(i.strip().lower() for i in items if i.strip())
    duplicates = [item for item, count in counts.items() if count > 1]
    return sorted(duplicates)


def find_pattern_hits(text: str, patterns: List[str]) -> List[str]:
    hits: List[str] = []
    for pattern in patterns:
        if re.search(pattern, text or "", flags=re.I):
            hits.append(pattern)
    return hits


def calculate_unusual_character_ratio(text: str) -> float:
    if not text:
        return 0.0
    normal = re.findall(r"[A-Za-z0-9\s\.,;:\-_'\"/()\[\]{}!?@#$%&*+=<>|\\\n\r\t]", text)
    unusual_count = max(0, len(text) - len(normal))
    return unusual_count / max(len(text), 1)


def count_list_like_lines(text: str) -> int:
    lines = [line.strip() for line in re.split(r"[\n\r]+", text or "")]
    return sum(1 for line in lines if re.match(r"^([\-•*]|\d+[\.)]|[a-zA-Z][\.)])\s+", line))
