"""PORT-004 DocumentRenderer protocol and deterministic FakePdfRenderer test double."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import jinja2
from jobgers_shared.errors import DomainError

from contracts.ports.protocols import DocumentRenderer


class FakePdfRenderer:
    """In-memory PORT-004 DocumentRenderer test double (supports fail_pdf for FR-006.AC3)."""

    def __init__(self, *, fail_pdf: bool = False) -> None:
        self.fail_pdf = fail_pdf
        self.rendered_tex_sources: list[str] = []

    async def render_pdf(self, tex_source: str) -> bytes:
        """Return deterministic PDF bytes or raise 500 PDF_RENDER_FAILED when `fail_pdf=True`."""
        self.rendered_tex_sources.append(tex_source)
        if self.fail_pdf:
            raise DomainError(
                "PDF_RENDER_FAILED",
                "LaTeX PDF rendering failed; download the .tex source as fallback.",
                status_code=500,
            )
        return b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"

    def render_tex(self, template: str, ctx: Mapping[str, Any]) -> str:
        """Render a Jinja2 `.tex` template string with the supplied context."""
        env = jinja2.Environment(autoescape=False)
        return env.from_string(template).render(**dict(ctx))


__all__ = ["DocumentRenderer", "FakePdfRenderer"]
