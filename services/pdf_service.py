import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Tuple

import pymupdf as fitz  # PyMuPDF
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

DEFAULT_MAX_UPLOAD_MB = 10


class PDFProcessingError(Exception):
    """Raised when an uploaded PDF fails validation or text extraction."""


@dataclass
class ExtractedPDFResult:
    original_filename: str
    stored_filename: str
    file_path: str
    file_size: int
    page_count: int
    extracted_text: str


def get_max_upload_bytes() -> int:
    """Read configured maximum upload size in bytes."""
    try:
        mb = int(os.getenv("MAX_UPLOAD_MB", DEFAULT_MAX_UPLOAD_MB))
    except ValueError:
        mb = DEFAULT_MAX_UPLOAD_MB
    return max(1, mb) * 1024 * 1024


def clean_extracted_text(raw_text: str) -> str:
    """Normalize whitespace and blank lines while preserving readable paragraphs."""
    lines = [line.rstrip() for line in raw_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    cleaned = "\n".join(lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def validate_pdf_bytes(filename: str, file_bytes: bytes, max_bytes: int) -> Tuple[str, int]:
    """Validate filename extension, size limits, and PDF magic signature."""
    if not filename or not filename.strip():
        raise PDFProcessingError("No file selected. Please choose a PDF file to upload.")

    safe_name = secure_filename(filename)
    if not safe_name or not safe_name.lower().endswith(".pdf"):
        raise PDFProcessingError("Invalid file type. Only .pdf files are allowed.")

    size = len(file_bytes)
    if size == 0:
        raise PDFProcessingError("The uploaded PDF file is empty (0 bytes).")

    if size > max_bytes:
        max_mb = round(max_bytes / (1024 * 1024), 1)
        raise PDFProcessingError(f"File exceeds the maximum allowed size of {max_mb} MB.")

    # Verify PDF magic header (%PDF-)
    if not file_bytes.lstrip()[:5].startswith(b"%PDF-"):
        raise PDFProcessingError("Invalid PDF signature. The file does not appear to be a valid PDF.")

    return safe_name, size


def process_and_save_pdf(
    file_storage: FileStorage,
    upload_root: str,
    user_id: int,
) -> ExtractedPDFResult:
    """Validate, extract text with PyMuPDF, and persist an uploaded PDF for a user."""
    if file_storage is None:
        raise PDFProcessingError("No file provided in upload request.")

    raw_bytes = file_storage.read()
    max_bytes = get_max_upload_bytes()
    safe_name, file_size = validate_pdf_bytes(file_storage.filename or "", raw_bytes, max_bytes)

    doc = None
    try:
        doc = fitz.open(stream=raw_bytes, filetype="pdf")
        if doc.needs_pass:
            # Attempt empty password in case of owner-only restrictions
            if not doc.authenticate(""):
                raise PDFProcessingError(
                    "This PDF is password-protected. Please unlock it or export an unprotected PDF before uploading."
                )

        page_count = len(doc)
        if page_count == 0:
            raise PDFProcessingError("The uploaded PDF contains zero pages.")

        page_texts = []
        for idx, page in enumerate(doc, start=1):
            text = page.get_text("text") or ""
            stripped = text.strip()
            if stripped:
                page_texts.append(f"--- Page {idx} ---\n{stripped}")

        combined_text = clean_extracted_text("\n\n".join(page_texts))
        if not combined_text:
            raise PDFProcessingError(
                "No extractable text was found in this PDF (it may contain only scanned images). "
                "Please upload a text-based PDF or paste your notes directly."
            )
    except PDFProcessingError:
        raise
    except (fitz.FileDataError, RuntimeError, ValueError) as exc:
        raise PDFProcessingError(
            "Unable to read this PDF. The file may be corrupted or malformed."
        ) from exc
    finally:
        if doc is not None:
            doc.close()

    # Save validated file inside user-isolated uploads directory
    user_dir = Path(upload_root) / f"user_{int(user_id)}"
    user_dir.mkdir(parents=True, exist_ok=True)
    stored_filename = f"{uuid.uuid4().hex}_{safe_name}"
    dest_path = user_dir / stored_filename
    dest_path.write_bytes(raw_bytes)

    return ExtractedPDFResult(
        original_filename=safe_name,
        stored_filename=stored_filename,
        file_path=str(dest_path),
        file_size=file_size,
        page_count=page_count,
        extracted_text=combined_text,
    )
