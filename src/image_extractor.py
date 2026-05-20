from __future__ import annotations

import hashlib
import re
import shutil
import zipfile
from pathlib import Path
from typing import Any, Dict, List

SUPPORTED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tiff", ".tif", ".webp", ".emf", ".wmf"}


def safe_name(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "_", value or "file")
    value = re.sub(r"_+", "_", value).strip("_")
    return value or "file"


def document_asset_folder(file_name: str, output_root: str | Path) -> Path:
    path = Path(output_root)
    suffix = Path(file_name).suffix.lower().lstrip(".") or "file"
    stem = safe_name(Path(file_name).stem)
    return path / f"{stem}_{suffix}"


def extract_images_to_output(
    source_path: str | Path,
    output_root: str | Path,
    original_file_name: str | None = None,
    overwrite: bool = True,
) -> List[Dict[str, Any]]:
    """
    Extract embedded images from DOCX/PDF files and save them under:

        <output_root>/<document_stem>_<extension>/

    Returns a list of saved image metadata dictionaries.
    """
    source = Path(source_path)
    file_name = original_file_name or source.name
    target_dir = document_asset_folder(file_name, output_root)

    if overwrite and target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    suffix = source.suffix.lower()
    if suffix == ".docx":
        images = extract_docx_images(source, target_dir)
    elif suffix == ".pdf":
        images = extract_pdf_images(source, target_dir)
    else:
        images = []

    if not images:
        # Remove empty asset folders to keep the output clean.
        try:
            target_dir.rmdir()
        except OSError:
            pass
    return images


def extract_docx_images(path: Path, target_dir: Path) -> List[Dict[str, Any]]:
    saved: List[Dict[str, Any]] = []
    with zipfile.ZipFile(path) as zf:
        media_files = [name for name in zf.namelist() if name.startswith("word/media/")]
        for index, media_name in enumerate(media_files, start=1):
            ext = Path(media_name).suffix.lower()
            if ext not in SUPPORTED_IMAGE_EXTENSIONS:
                ext = ".bin"
            data = zf.read(media_name)
            digest = hashlib.sha256(data).hexdigest()[:12]
            file_name = f"docx_image_{index:03d}_{digest}{ext}"
            output_path = target_dir / file_name
            output_path.write_bytes(data)
            saved.append(
                {
                    "source": "docx",
                    "image_index": index,
                    "original_name": Path(media_name).name,
                    "saved_file_name": file_name,
                    "saved_path": str(output_path),
                    "size_bytes": len(data),
                    "sha256_12": digest,
                }
            )
    return saved


def extract_pdf_images(path: Path, target_dir: Path) -> List[Dict[str, Any]]:
    saved: List[Dict[str, Any]] = []
    try:
        import fitz  # PyMuPDF
    except Exception as exc:  # pragma: no cover
        raise ImportError("PyMuPDF is required to extract PDF images") from exc

    doc = fitz.open(str(path))
    seen_hashes: set[str] = set()
    image_index = 0
    try:
        for page_number, page in enumerate(doc, start=1):
            for page_image_number, image_ref in enumerate(page.get_images(full=True), start=1):
                xref = image_ref[0]
                try:
                    extracted = doc.extract_image(xref)
                except Exception:
                    continue
                data = extracted.get("image") or b""
                if not data:
                    continue
                digest = hashlib.sha256(data).hexdigest()[:12]
                # Avoid saving the same embedded image multiple times if reused across pages.
                if digest in seen_hashes:
                    continue
                seen_hashes.add(digest)
                image_index += 1
                ext = "." + (extracted.get("ext") or "png").lower().lstrip(".")
                file_name = f"page_{page_number:03d}_image_{page_image_number:03d}_{digest}{ext}"
                output_path = target_dir / file_name
                output_path.write_bytes(data)
                saved.append(
                    {
                        "source": "pdf",
                        "page": page_number,
                        "image_index": image_index,
                        "page_image_index": page_image_number,
                        "xref": xref,
                        "saved_file_name": file_name,
                        "saved_path": str(output_path),
                        "width": extracted.get("width"),
                        "height": extracted.get("height"),
                        "colorspace": extracted.get("colorspace"),
                        "size_bytes": len(data),
                        "sha256_12": digest,
                    }
                )
    finally:
        doc.close()
    return saved
