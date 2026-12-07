"""Reusable PORT-004 (`DocumentRenderer`) contract & Tectonic PDF adapter suite (PH-08)."""

from __future__ import annotations

import json
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from jobgers_shared.errors import DomainError
from services.pack.adapters.renderer import (
    PdfRenderError,
    TectonicLatexAdapter,
    escape_latex,
)

from services.pack.ports.document_renderer import DocumentRenderer, FakePdfRenderer

_FIXTURES_DIR = Path(__file__).resolve().parents[3] / "services" / "pack" / "tests" / "fixtures"
_SPECIAL_CHARS_FIXTURE = _FIXTURES_DIR / "latex" / "special_chars_resume.json"


def _build_template_context(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Provide both nested (`profile`, `target`) and flat template keys for `.tex.j2` files."""
    profile = dict(payload.get("profile", {}))
    target = dict(payload.get("target", {}))
    return {
        "profile": profile,
        "target": target,
        "full_name": profile.get("full_name", payload.get("full_name", "")),
        "email": profile.get("email", payload.get("email", "")),
        "phone": profile.get("phone", payload.get("phone", "")),
        "company": target.get("company", payload.get("company", "")),
        "role_title": target.get("role_title", payload.get("role_title", "")),
        "tailored_bullets": list(payload.get("tailored_bullets", [])),
        "cover_letter_text": str(payload.get("cover_letter_text", "")),
        "recommended_skills": list(payload.get("recommended_skills", [])),
    }


def _sample_clean_context() -> dict[str, Any]:
    return _build_template_context(
        {
            "profile": {
                "full_name": "Aarav Sharma",
                "email": "aarav.sharma@example.in",
                "phone": "+91-9876543210",
            },
            "target": {
                "company": "Razorpay",
                "role_title": "Staff Backend Engineer",
            },
            "tailored_bullets": [
                {
                    "section_type": "experience",
                    "org_or_title": "Senior Software Engineer, Flipkart",
                    "date_range": "2021 - 2025",
                    "tailored_text": (
                        "Led a 6-engineer checkout reliability squad delivering UPI intent flows "
                        "for 14M daily orders."
                    ),
                },
                {
                    "section_type": "experience",
                    "org_or_title": "Software Engineer II, Swiggy",
                    "date_range": "2019 - 2021",
                    "tailored_text": (
                        "Reduced payment gateway p99 latency by 42% using Python and Kafka."
                    ),
                },
            ],
            "cover_letter_text": (
                "Dear Razorpay Hiring Team,\n\n"
                "With 6+ years building high-throughput Indian payments infrastructure at "
                "Flipkart and Swiggy, I am excited to contribute as Staff Backend Engineer."
            ),
            "recommended_skills": ["Python", "Kafka", "UPI Payments", "Distributed Systems"],
        }
    )


@pytest.fixture(params=["fake", "tectonic"])
def document_renderer_impl(request: pytest.FixtureRequest) -> DocumentRenderer:
    if request.param == "fake":
        return FakePdfRenderer()
    return TectonicLatexAdapter()


def test_PORT004_render_tex_inline_jinja2_template_across_implementations(
    document_renderer_impl: DocumentRenderer,
) -> None:
    inline_template = "\n".join(
        [
            r"\documentclass[11pt,a4paper]{article}",
            r"\begin{document}",
            r"\section*{ {{ full_name }} }",
            r"Target: {{ role_title }} at {{ company }}",
            r"\end{document}",
        ]
    )
    rendered = document_renderer_impl.render_tex(
        inline_template,
        {
            "full_name": "Aarav Sharma",
            "role_title": "Staff Backend Engineer",
            "company": "Razorpay",
        },
    )
    assert "Aarav Sharma" in rendered
    assert "Staff Backend Engineer" in rendered
    assert "Razorpay" in rendered
    assert r"\begin{document}" in rendered


async def test_PORT004_render_pdf_produces_valid_pdf_bytes(
    document_renderer_impl: DocumentRenderer,
) -> None:
    minimal_tex = "\n".join(
        [
            r"\documentclass[11pt,a4paper]{article}",
            r"\begin{document}",
            r"Hello Jobgers PORT-004.",
            r"\end{document}",
        ]
    )
    pdf_bytes = await document_renderer_impl.render_pdf(minimal_tex)
    assert isinstance(pdf_bytes, bytes)
    assert pdf_bytes.startswith(b"%PDF-")


async def test_FR006_AC2_tectonic_compiles_valid_pdf_under_3s() -> None:
    adapter = TectonicLatexAdapter()
    fake = FakePdfRenderer()
    ctx = _sample_clean_context()

    resume_tex = adapter.render_tex("resume.tex.j2", ctx)
    assert r"\documentclass" in resume_tex
    assert "Aarav Sharma" in resume_tex
    assert "Razorpay" in resume_tex

    resume_start = time.perf_counter()
    resume_pdf = await adapter.render_pdf(resume_tex)
    resume_elapsed = time.perf_counter() - resume_start
    assert resume_pdf.startswith(b"%PDF-")
    assert len(resume_pdf) > 500
    assert resume_elapsed < 3.0

    cover_tex = adapter.render_tex("cover_letter.tex.j2", ctx)
    assert r"\documentclass" in cover_tex
    assert "Aarav Sharma" in cover_tex

    cover_start = time.perf_counter()
    cover_pdf = await adapter.render_pdf(cover_tex)
    cover_elapsed = time.perf_counter() - cover_start
    assert cover_pdf.startswith(b"%PDF-")
    assert len(cover_pdf) > 500
    assert cover_elapsed < 3.0

    fake_pdf = await fake.render_pdf(resume_tex)
    assert fake_pdf.startswith(b"%PDF-")


async def test_FR006_AC3_pdf_error_returns_tex_fallback() -> None:
    adapter = TectonicLatexAdapter()
    broken_tex = "\n".join(
        [
            r"\documentclass[11pt,a4paper]{article}",
            r"\begin{document}",
            r"\nonexistentcommandcausingfailure{broken}",
            r"\textbf{unclosed",
        ]
    )

    with pytest.raises(PdfRenderError) as exc_info:
        await adapter.render_pdf(broken_tex)

    err = exc_info.value
    assert isinstance(err, DomainError)
    assert err.code == "PDF_RENDER_FAILED"
    assert err.status_code == 500
    assert err.tex_source == broken_tex
    assert err.details is not None
    assert err.details.get("tex_source") == broken_tex

    failing_fake = FakePdfRenderer(fail_pdf=True)
    with pytest.raises(DomainError) as fake_exc_info:
        await failing_fake.render_pdf(broken_tex)
    assert fake_exc_info.value.code == "PDF_RENDER_FAILED"
    assert fake_exc_info.value.status_code == 500


async def test_SEC007_latex_special_chars_and_injection_fuzz() -> None:
    fuzz_payload = json.loads(_SPECIAL_CHARS_FIXTURE.read_text(encoding="utf-8"))
    ctx = _build_template_context(fuzz_payload)

    raw_sample = (
        r"C++ C# ₹25L 99.9% R&D ~tilde ^caret {braces} _underscore_ "
        r"$100 \input{/etc/passwd} \write18{id}"
    )
    escaped_sample = escape_latex(raw_sample)
    assert r"\textbackslash{}" in escaped_sample
    assert r"\write18" not in escaped_sample
    assert r"\input" not in escaped_sample
    assert r"\%" in escaped_sample
    assert r"\$" in escaped_sample
    assert r"\&" in escaped_sample
    assert r"\#" in escaped_sample
    assert r"\_" in escaped_sample
    assert r"\{" in escaped_sample
    assert r"\}" in escaped_sample
    assert r"\textasciitilde{}" in escaped_sample
    assert r"\textasciicircum{}" in escaped_sample
    assert "INR" in escaped_sample
    assert "₹" not in escaped_sample

    adapter = TectonicLatexAdapter()
    resume_tex = adapter.render_tex("resume.tex.j2", ctx)
    cover_tex = adapter.render_tex("cover_letter.tex.j2", ctx)

    for rendered in (resume_tex, cover_tex):
        assert r"\write18" not in rendered
        assert r"\input{" not in rendered
        assert "₹" not in rendered
        assert "INR" in rendered

    resume_pdf = await adapter.render_pdf(resume_tex)
    cover_pdf = await adapter.render_pdf(cover_tex)
    assert resume_pdf.startswith(b"%PDF-")
    assert cover_pdf.startswith(b"%PDF-")
