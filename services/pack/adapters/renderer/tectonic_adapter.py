"""PORT-004 Tectonic LaTeX PDF renderer adapter (ADR-008, FR-006.AC2..AC3, SEC-007)."""

from __future__ import annotations

import asyncio
import re
import tempfile
from collections.abc import Mapping
from pathlib import Path
from time import monotonic
from typing import Any
from weakref import WeakKeyDictionary

import jinja2
from jobgers_shared.errors import DomainError
from jobgers_shared.logging import get_logger

from services.pack.adapters.renderer.latex_escape import create_latex_jinja_env

_logger = get_logger("services.pack.adapters.renderer.tectonic")

_DEFAULT_TEMPLATES_DIR = Path(__file__).resolve().parents[2] / "templates"
_EMAIL_REDACT_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_REDACT_RE = re.compile(r"\+?\d[\d\s\-()]{7,}\d")


def _redact_error_tail(
    stderr_bytes: bytes,
    stdout_bytes: bytes,
    tmp_dir: str,
    *,
    max_chars: int = 350,
) -> str:
    raw = stderr_bytes.decode("utf-8", errors="replace").strip()
    if not raw:
        raw = stdout_bytes.decode("utf-8", errors="replace").strip()
    if not raw:
        return "Tectonic exited with a non-zero status."

    tail = raw[-max_chars:]
    tail = tail.replace(tmp_dir, "<tmp>")
    tail = _EMAIL_REDACT_RE.sub("[REDACTED_EMAIL]", tail)
    tail = _PHONE_REDACT_RE.sub("[REDACTED_PHONE]", tail)
    return " ".join(tail.splitlines()).strip()


class PdfRenderError(DomainError):
    """Typed error raised when LaTeX PDF compilation fails, carrying `.tex` fallback source."""

    def __init__(
        self,
        message: str = "LaTeX PDF rendering failed. Download the .tex source as fallback.",
        *,
        tex_source: str,
        renderer_error: str,
        status_code: int = 500,
    ) -> None:
        super().__init__(
            code="PDF_RENDER_FAILED",
            message=message,
            status_code=status_code,
            details={
                "tex_source": tex_source,
                "renderer_error": renderer_error,
            },
        )
        self.tex_source = tex_source


class TectonicLatexAdapter:
    """PORT-004 `DocumentRenderer` backed by Jinja2 escaping and Tectonic `0.17.0`."""

    def __init__(
        self,
        *,
        tectonic_bin: str = "tectonic",
        templates_dir: Path | str | None = None,
        max_concurrency: int = 2,
        compile_timeout_seconds: float = 15.0,
    ) -> None:
        if max_concurrency < 1:
            raise ValueError("max_concurrency must be >= 1")
        if compile_timeout_seconds <= 0:
            raise ValueError("compile_timeout_seconds must be > 0")

        self._tectonic_bin = tectonic_bin.strip() or "tectonic"
        self._templates_dir = (
            Path(templates_dir) if templates_dir is not None else _DEFAULT_TEMPLATES_DIR
        )
        self._max_concurrency = max_concurrency
        self._compile_timeout_seconds = compile_timeout_seconds
        self._jinja_env: jinja2.Environment = create_latex_jinja_env(self._templates_dir)
        self._semaphores: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = (
            WeakKeyDictionary()
        )

    def _get_semaphore(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        sem = self._semaphores.get(loop)
        if sem is None:
            sem = asyncio.Semaphore(self._max_concurrency)
            self._semaphores[loop] = sem
        return sem

    def _is_template_file(self, template: str) -> bool:
        if not template or "\n" in template or "\r" in template:
            return False
        base = self._templates_dir.resolve()
        candidate = (base / template).resolve()
        return candidate.is_relative_to(base) and candidate.is_file()

    def render_tex(self, template: str, ctx: Mapping[str, Any]) -> str:
        """Render a named template in `templates_dir` or an inline Jinja2 `.tex` string."""
        compiled = (
            self._jinja_env.get_template(template)
            if self._is_template_file(template)
            else self._jinja_env.from_string(template)
        )
        return compiled.render(**dict(ctx))

    async def render_pdf(self, tex_source: str) -> bytes:
        """Compile `tex_source` via `tectonic` in an isolated temp directory (ADR-008)."""
        if not tex_source.strip():
            raise PdfRenderError(
                tex_source=tex_source,
                renderer_error="LaTeX source is empty.",
            )

        started = monotonic()
        async with self._get_semaphore():
            with tempfile.TemporaryDirectory(prefix="jobgers-tectonic-") as tmp_dir:
                tmp_path = Path(tmp_dir)
                tex_file = tmp_path / "document.tex"
                pdf_file = tmp_path / "document.pdf"
                tex_file.write_text(tex_source, encoding="utf-8")

                try:
                    proc = await asyncio.create_subprocess_exec(
                        self._tectonic_bin,
                        "--untrusted",
                        "--outdir",
                        str(tmp_path),
                        str(tex_file),
                        cwd=str(tmp_path),
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.PIPE,
                    )
                except OSError as exc:
                    elapsed_ms = round((monotonic() - started) * 1000.0, 2)
                    reason = f"Failed to start Tectonic ({type(exc).__name__})."
                    _logger.warning(
                        "tectonic_compile_failed",
                        duration_ms=elapsed_ms,
                        error_tail=reason,
                    )
                    raise PdfRenderError(tex_source=tex_source, renderer_error=reason) from exc

                try:
                    stdout_bytes, stderr_bytes = await asyncio.wait_for(
                        proc.communicate(),
                        timeout=self._compile_timeout_seconds,
                    )
                except TimeoutError as exc:
                    proc.kill()
                    await proc.wait()
                    elapsed_ms = round((monotonic() - started) * 1000.0, 2)
                    reason = (
                        f"Tectonic compilation timed out after "
                        f"{self._compile_timeout_seconds:.1f}s."
                    )
                    _logger.warning(
                        "tectonic_compile_timeout",
                        duration_ms=elapsed_ms,
                        error_tail=reason,
                    )
                    raise PdfRenderError(tex_source=tex_source, renderer_error=reason) from exc

                elapsed_ms = round((monotonic() - started) * 1000.0, 2)
                if proc.returncode != 0:
                    error_tail = _redact_error_tail(stderr_bytes, stdout_bytes, str(tmp_path))
                    _logger.warning(
                        "tectonic_compile_failed",
                        duration_ms=elapsed_ms,
                        returncode=proc.returncode,
                        error_tail=error_tail,
                    )
                    raise PdfRenderError(tex_source=tex_source, renderer_error=error_tail)

                if not pdf_file.is_file():
                    reason = "Tectonic completed without producing a PDF file."
                    _logger.warning(
                        "tectonic_compile_failed",
                        duration_ms=elapsed_ms,
                        error_tail=reason,
                    )
                    raise PdfRenderError(tex_source=tex_source, renderer_error=reason)

                pdf_bytes = pdf_file.read_bytes()
                if not pdf_bytes.startswith(b"%PDF-"):
                    reason = "Tectonic output is missing the %PDF- magic header."
                    _logger.warning(
                        "tectonic_compile_failed",
                        duration_ms=elapsed_ms,
                        error_tail=reason,
                    )
                    raise PdfRenderError(tex_source=tex_source, renderer_error=reason)

                _logger.info(
                    "tectonic_pdf_compiled",
                    duration_ms=elapsed_ms,
                    pdf_bytes=len(pdf_bytes),
                )
                return pdf_bytes


__all__ = ["PdfRenderError", "TectonicLatexAdapter"]
