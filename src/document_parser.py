from __future__ import annotations

import io
import os
import re
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional


SUPPORTED_EXTENSIONS = {".docx", ".pdf"}


@dataclass
class ParsedDocument:
    file_name: str
    file_type: str
    text: str
    pages: int
    paragraphs: List[str] = field(default_factory=list)
    headings: List[str] = field(default_factory=list)
    sections: List[Dict[str, Any]] = field(default_factory=list)
    tables_count: int = 0
    images_count: int = 0
    extraction_warnings: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_safe_dict(self, include_text: bool = False) -> Dict[str, Any]:
        data = {
            "file_name": self.file_name,
            "file_type": self.file_type,
            "pages": self.pages,
            "paragraph_count_raw": len(self.paragraphs),
            "heading_count_raw": len(self.headings),
            "headings": self.headings[:80],
            "sections": self.sections[:80],
            "tables_count": self.tables_count,
            "images_count": self.images_count,
            "extraction_warnings": self.extraction_warnings,
            "metadata": self.metadata,
        }
        if include_text:
            data["text"] = self.text
        return data


def parse_document(file_path: str | Path) -> ParsedDocument:
    path = Path(file_path)
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Unsupported file type: {suffix}. Supported: .docx, .pdf")
    if suffix == ".docx":
        return parse_docx(path)
    return parse_pdf(path)


def parse_docx(path: Path) -> ParsedDocument:
    warnings: List[str] = []
    try:
        from docx import Document
    except Exception as exc:  # pragma: no cover
        raise ImportError("python-docx is required to parse DOCX files") from exc

    document = Document(str(path))
    paragraphs: List[str] = []
    headings: List[str] = []
    sections: List[Dict[str, Any]] = []
    current_section: Optional[Dict[str, Any]] = None

    for paragraph in document.paragraphs:
        text = clean_text(paragraph.text)
        if not text:
            continue

        style_name = (paragraph.style.name if paragraph.style is not None else "").strip()
        is_heading = style_name.lower().startswith("heading") or is_heading_candidate(text)

        if is_heading:
            headings.append(text)
            current_section = {
                "title": text,
                "level": extract_heading_level(style_name),
                "paragraphs": 0,
                "words": 0,
            }
            sections.append(current_section)
        else:
            paragraphs.append(text)
            if current_section is not None:
                current_section["paragraphs"] += 1
                current_section["words"] += count_words(text)

    tables_count = len(document.tables)
    for table in document.tables:
        for row in table.rows:
            cells = [clean_text(cell.text) for cell in row.cells]
            row_text = " | ".join([cell for cell in cells if cell])
            if row_text:
                paragraphs.append(row_text)

    images_count = 0
    try:
        rels = document.part._rels
        images_count = sum(1 for rel in rels.values() if "image" in rel.reltype.lower())
    except Exception:
        warnings.append("Could not count embedded images in the DOCX file.")

    pages = read_docx_page_count(path)
    if pages is None:
        estimated_pages = estimate_pages_from_words("\n".join(paragraphs + headings))
        pages = estimated_pages
        warnings.append("DOCX page count was not available; page count was estimated from word count.")

    full_text = "\n\n".join([*headings, *paragraphs])
    if not full_text.strip():
        warnings.append("No readable text was extracted. The file may be empty or image-only.")

    return ParsedDocument(
        file_name=path.name,
        file_type="docx",
        text=full_text,
        pages=pages,
        paragraphs=paragraphs,
        headings=dedupe_preserve_order(headings),
        sections=sections,
        tables_count=tables_count,
        images_count=images_count,
        extraction_warnings=warnings,
        metadata={"source": "python-docx", "ocr_applied": False},
    )


def parse_pdf(path: Path) -> ParsedDocument:
    # PyMuPDF gives better page, image, OCR and heading extraction. pypdf fallback is included
    # for environments where PyMuPDF is unavailable.
    try:
        return parse_pdf_with_pymupdf(path)
    except Exception as exc:
        parsed = parse_pdf_with_pypdf(path)
        parsed.extraction_warnings.append(f"PyMuPDF parser failed; used pypdf fallback. Reason: {exc}")
        parsed.extraction_warnings.append("OCR was not attempted because OCR support requires PyMuPDF rendering.")
        return parsed


def parse_pdf_with_pymupdf(path: Path) -> ParsedDocument:
    import fitz  # PyMuPDF

    warnings: List[str] = []
    doc = fitz.open(str(path))
    pages = doc.page_count
    paragraphs: List[str] = []
    headings: List[str] = []
    sections: List[Dict[str, Any]] = []
    all_text_parts: List[str] = []
    total_images = 0

    font_sizes: List[float] = []
    page_lines: List[Dict[str, Any]] = []
    page_text_lengths: List[int] = []
    page_image_counts: List[int] = []

    for page_number, page in enumerate(doc, start=1):
        page_images = len(page.get_images(full=True))
        page_image_counts.append(page_images)
        total_images += page_images
        page_parts: List[str] = []
        page_dict = page.get_text("dict")
        for block in page_dict.get("blocks", []):
            if block.get("type") != 0:
                continue
            block_lines: List[str] = []
            block_max_size = 0.0
            for line in block.get("lines", []):
                spans = line.get("spans", [])
                line_text = clean_text(" ".join(span.get("text", "") for span in spans))
                if not line_text:
                    continue
                max_size = max((float(span.get("size", 0)) for span in spans), default=0.0)
                font_sizes.append(max_size)
                block_max_size = max(block_max_size, max_size)
                page_lines.append({"page": page_number, "text": line_text, "font_size": max_size})
                block_lines.append(line_text)
            block_text = clean_text(" ".join(block_lines))
            if block_text and not is_page_footer_artifact(block_text):
                paragraphs.append(block_text)
                all_text_parts.append(block_text)
                page_parts.append(block_text)
        page_text_lengths.append(len(" ".join(page_parts)))

    ocr_pages_processed = 0
    ocr_text_parts: List[str] = []
    if should_attempt_ocr(page_text_lengths, page_image_counts):
        ocr_text_parts, ocr_pages_processed, ocr_warnings = ocr_pdf_pages_with_pymupdf(doc, page_text_lengths, page_image_counts)
        warnings.extend(ocr_warnings)
        if ocr_text_parts:
            for text in ocr_text_parts:
                all_text_parts.append(text)
                for para in split_paragraphs(text):
                    if para and not is_page_footer_artifact(para):
                        paragraphs.append(para)

    avg_size = sum(font_sizes) / len(font_sizes) if font_sizes else 0
    for line in page_lines:
        line_text = line["text"]
        looks_like_pdf_heading = (
            line["font_size"] >= avg_size + 1.5
            and 2 <= count_words(line_text) <= 14
            and not is_page_footer_artifact(line_text)
        )
        if looks_like_pdf_heading or is_heading_candidate(line_text):
            headings.append(line_text)
            sections.append({"title": line_text, "level": None, "page": line["page"]})

    # OCR output does not contain font metadata, so use the normal heading heuristic.
    for para in paragraphs:
        if is_heading_candidate(para):
            headings.append(para)
            if not any(s.get("title") == para for s in sections):
                sections.append({"title": para, "level": None, "source": "OCR/heuristic"})

    full_text = "\n\n".join(all_text_parts)
    if not full_text.strip():
        warnings.append("No readable text was extracted. The PDF may be scanned/image-only. Install Tesseract OCR to read scanned PDFs.")
    elif ocr_pages_processed > 0:
        warnings.append(f"OCR was applied to {ocr_pages_processed} page(s) with little/no embedded text.")

    doc.close()
    return ParsedDocument(
        file_name=path.name,
        file_type="pdf",
        text=full_text,
        pages=pages,
        paragraphs=paragraphs,
        headings=dedupe_preserve_order(headings),
        sections=sections,
        images_count=total_images,
        extraction_warnings=warnings,
        metadata={
            "source": "PyMuPDF + OCR" if ocr_pages_processed else "PyMuPDF",
            "ocr_applied": bool(ocr_pages_processed),
            "ocr_pages_processed": ocr_pages_processed,
            "ocr_engine": "pytesseract" if ocr_pages_processed else None,
        },
    )


def should_attempt_ocr(page_text_lengths: List[int], page_image_counts: List[int]) -> bool:
    enabled = os.getenv("ENABLE_OCR", "1").strip().lower() not in {"0", "false", "no"}
    if not enabled:
        return False
    if not page_text_lengths:
        return False
    min_chars = int(os.getenv("OCR_MIN_TEXT_CHARS_PER_PAGE", "25"))
    return any(text_len < min_chars and (img_count > 0 or sum(page_text_lengths) == 0) for text_len, img_count in zip(page_text_lengths, page_image_counts))


def ocr_pdf_pages_with_pymupdf(doc: Any, page_text_lengths: List[int], page_image_counts: List[int]) -> tuple[List[str], int, List[str]]:
    warnings: List[str] = []
    text_parts: List[str] = []
    processed = 0
    min_chars = int(os.getenv("OCR_MIN_TEXT_CHARS_PER_PAGE", "25"))
    max_pages = int(os.getenv("OCR_MAX_PAGES", "50"))
    dpi_scale = float(os.getenv("OCR_RENDER_SCALE", "2.0"))

    try:
        import pytesseract
        from PIL import Image
        import fitz  # PyMuPDF
    except Exception as exc:
        return [], 0, [f"OCR was needed but OCR libraries are not installed/configured: {exc}"]

    candidate_indexes = [
        index
        for index, (text_len, img_count) in enumerate(zip(page_text_lengths, page_image_counts))
        if text_len < min_chars and (img_count > 0 or sum(page_text_lengths) == 0)
    ]
    if len(candidate_indexes) > max_pages:
        warnings.append(f"OCR limited to first {max_pages} low-text page(s). Increase OCR_MAX_PAGES for larger scanned PDFs.")
        candidate_indexes = candidate_indexes[:max_pages]

    for page_index in candidate_indexes:
        try:
            page = doc[page_index]
            pix = page.get_pixmap(matrix=fitz.Matrix(dpi_scale, dpi_scale), alpha=False)
            image = Image.open(io.BytesIO(pix.tobytes("png")))
            ocr_text = clean_text(pytesseract.image_to_string(image))
            if ocr_text:
                text_parts.append(ocr_text)
            processed += 1
        except Exception as exc:
            warnings.append(f"OCR failed on page {page_index + 1}: {exc}")
    return text_parts, processed, warnings


def parse_pdf_with_pypdf(path: Path) -> ParsedDocument:
    from pypdf import PdfReader

    warnings: List[str] = []
    reader = PdfReader(str(path))
    pages = len(reader.pages)
    text_parts: List[str] = []
    paragraphs: List[str] = []

    for page in reader.pages:
        text = page.extract_text() or ""
        text_parts.append(text)
        for para in split_paragraphs(text):
            para = clean_text(para)
            if para and not is_page_footer_artifact(para):
                paragraphs.append(para)

    full_text = "\n\n".join(text_parts)
    headings = [p for p in paragraphs if is_heading_candidate(p)]
    sections = [{"title": h, "level": None} for h in headings]
    if not full_text.strip():
        warnings.append("No readable text was extracted. The PDF may be scanned/image-only.")

    return ParsedDocument(
        file_name=path.name,
        file_type="pdf",
        text=full_text,
        pages=pages,
        paragraphs=paragraphs,
        headings=dedupe_preserve_order(headings),
        sections=sections,
        extraction_warnings=warnings,
        metadata={"source": "pypdf", "ocr_applied": False},
    )


def split_paragraphs(text: str) -> List[str]:
    raw_parts = re.split(r"\n\s*\n|(?<=\.)\s{2,}", text or "")
    return [clean_text(part) for part in raw_parts if clean_text(part)]


def clean_text(text: str) -> str:
    text = (text or "").replace("\u00a0", " ")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def count_words(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)?", text or ""))


def estimate_pages_from_words(text: str, words_per_page: int = 500) -> int:
    words = count_words(text)
    if words == 0:
        return 0
    return max(1, round(words / words_per_page))


def read_docx_page_count(path: Path) -> Optional[int]:
    try:
        with zipfile.ZipFile(path) as zf:
            with zf.open("docProps/app.xml") as f:
                tree = ET.parse(f)
                root = tree.getroot()
                ns = {"ep": "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"}
                pages_el = root.find("ep:Pages", ns)
                if pages_el is not None and pages_el.text and pages_el.text.isdigit():
                    pages = int(pages_el.text)
                    return pages if pages > 0 else None
    except Exception:
        return None
    return None


def extract_heading_level(style_name: str) -> Optional[int]:
    match = re.search(r"(\d+)", style_name or "")
    return int(match.group(1)) if match else None


def is_heading_candidate(text: str) -> bool:
    cleaned = clean_text(text)
    if not cleaned:
        return False
    words = count_words(cleaned)
    if words == 0 or words > 12:
        return False
    if is_page_footer_artifact(cleaned):
        return False
    if re.match(r"^(chapter|section|module|method|step|faq|troubleshooting|overview|introduction)\b", cleaned, re.I):
        return True
    if re.match(r"^\d+(\.\d+)*\s+[A-Z][A-Za-z0-9 ,/&-]+$", cleaned):
        return True
    if cleaned.endswith(":") and words <= 8:
        return True
    # Title-case short lines are often headings in exported help articles.
    alpha_words = re.findall(r"[A-Za-z]+", cleaned)
    if 2 <= len(alpha_words) <= 8:
        starts_upper = sum(1 for w in alpha_words if w[:1].isupper())
        if starts_upper / len(alpha_words) >= 0.7 and len(cleaned) <= 90:
            return True
    return False


def is_page_footer_artifact(text: str) -> bool:
    return bool(re.match(r"^Page\s*:?\s*\d+\s*(of\s*\d+)?$", text.strip(), re.I))


def dedupe_preserve_order(items: List[str]) -> List[str]:
    seen = set()
    out = []
    for item in items:
        key = item.lower().strip()
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out
