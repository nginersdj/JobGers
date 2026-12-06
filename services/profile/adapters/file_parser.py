"""PDF, DOCX, and plain-text resume file parser with magic-byte & size validation."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from docx import Document
from jobgers_shared.errors import DomainError
from pypdf import PdfReader

from services.profile.domain.rules import MAX_UPLOAD_BYTES

ALLOWED_EXTENSIONS: frozenset[str] = frozenset({".pdf", ".docx", ".txt", ".md"})
PDF_MAGIC = b"%PDF-"
ZIP_MAGIC = b"PK\x03\x04"


class ResumeFileParser:
    """Validates file size, extension, and magic bytes before extracting resume text."""

    def __init__(self, max_upload_bytes: int = MAX_UPLOAD_BYTES) -> None:
        self._max_upload_bytes = max_upload_bytes

    def extract_text(self, filename: str | None, content: bytes) -> str:
        """Extract UTF-8 text from `.pdf`, `.docx`, `.txt`, or `.md` resume bytes."""
        if len(content) > self._max_upload_bytes:
            raise DomainError(
                "FILE_TOO_LARGE",
                "Uploaded resume exceeds the 10 MB limit",
                status_code=413,
            )
        if not content or not content.strip():
            raise DomainError(
                "INVALID_RESUME_FILE",
                "Uploaded resume file is empty or unreadable",
                status_code=422,
            )

        ext = Path(filename).suffix.lower() if filename else self._infer_extension(content)
        if ext not in ALLOWED_EXTENSIONS:
            ext_label = ext or "<none>"
            raise DomainError(
                "INVALID_RESUME_FILE",
                f"Unsupported resume file extension '{ext_label}'. Use PDF, DOCX, TXT, or MD.",
                status_code=422,
            )

        if ext == ".pdf":
            return self._extract_pdf_text(content)
        if ext == ".docx":
            return self._extract_docx_text(content)
        return self._extract_plain_text(content)

    @staticmethod
    def _infer_extension(content: bytes) -> str:
        if content.startswith(PDF_MAGIC):
            return ".pdf"
        if content.startswith(ZIP_MAGIC):
            return ".docx"
        return ".txt"

    @staticmethod
    def _extract_pdf_text(content: bytes) -> str:
        if not content.startswith(PDF_MAGIC):
            raise DomainError(
                "INVALID_RESUME_FILE",
                "File claims to be a PDF but fails PDF magic-byte validation",
                status_code=422,
            )
        try:
            reader = PdfReader(io.BytesIO(content))
            pages = [page.extract_text() or "" for page in reader.pages]
        except Exception as exc:
            raise DomainError(
                "INVALID_RESUME_FILE",
                "Uploaded PDF file is corrupted or unreadable",
                status_code=422,
            ) from exc

        extracted = "\n".join(part for part in pages if part.strip()).strip()
        if not extracted:
            raise DomainError(
                "INVALID_RESUME_FILE",
                "Uploaded PDF contains no extractable text",
                status_code=422,
            )
        return extracted

    @staticmethod
    def _extract_docx_text(content: bytes) -> str:
        if not content.startswith(ZIP_MAGIC):
            raise DomainError(
                "INVALID_RESUME_FILE",
                "File claims to be a DOCX but fails ZIP/DOCX magic-byte validation",
                status_code=422,
            )
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                if "word/document.xml" not in archive.namelist():
                    raise ValueError("Missing word/document.xml")
            doc = Document(io.BytesIO(content))
            lines = [para.text.strip() for para in doc.paragraphs if para.text.strip()]
            for table in doc.tables:
                for row in table.rows:
                    row_text = " ".join(
                        cell.text.strip() for cell in row.cells if cell.text.strip()
                    )
                    if row_text:
                        lines.append(row_text)
        except DomainError:
            raise
        except Exception as exc:
            raise DomainError(
                "INVALID_RESUME_FILE",
                "Uploaded DOCX file is corrupted or unreadable",
                status_code=422,
            ) from exc

        extracted = "\n".join(lines).strip()
        if not extracted:
            raise DomainError(
                "INVALID_RESUME_FILE",
                "Uploaded DOCX contains no readable text",
                status_code=422,
            )
        return extracted

    @staticmethod
    def _extract_plain_text(content: bytes) -> str:
        if content.startswith((PDF_MAGIC, ZIP_MAGIC)) or b"\x00" in content:
            raise DomainError(
                "INVALID_RESUME_FILE",
                "Uploaded text file contains invalid binary content",
                status_code=422,
            )
        try:
            text = content.decode("utf-8").strip()
        except UnicodeDecodeError as exc:
            raise DomainError(
                "INVALID_RESUME_FILE",
                "Uploaded text resume must be valid UTF-8",
                status_code=422,
            ) from exc

        if not text:
            raise DomainError(
                "INVALID_RESUME_FILE",
                "Uploaded resume file is empty",
                status_code=422,
            )
        return text
