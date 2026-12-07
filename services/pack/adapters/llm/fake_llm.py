"""Deterministic offline PORT-001 LLMProvider test double (`DeterministicFakeLLM`)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, cast

from jobgers_shared.errors import DomainError

from services.pack.adapters.llm import validate_output_against_schema
from services.pack.ports.llm_provider import ProviderCapabilities, StructuredResult


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"[A-Za-z0-9+#.]{2,}", text.lower()))


def _rank_bullets(
    bullets: list[dict[str, Any]],
    job_description: str,
    guidance: str | None = None,
) -> list[dict[str, Any]]:
    query_tokens = _tokenize(f"{job_description} {guidance or ''}")

    def _score(item: tuple[int, dict[str, Any]]) -> tuple[int, int]:
        idx, bullet = item
        raw_tags = bullet.get("skills_tags")
        tags = cast(list[Any], raw_tags) if isinstance(raw_tags, list) else []
        bullet_text = " ".join(
            [
                str(bullet.get("content_text") or ""),
                str(bullet.get("org_or_title") or ""),
                " ".join(str(t) for t in tags),
            ]
        )
        overlap = len(query_tokens & _tokenize(bullet_text))
        return (-overlap, idx)

    ranked = [b for _, b in sorted(enumerate(bullets), key=_score)]
    return ranked[:8]


def _fake_tailor_resume(input_data: Mapping[str, Any]) -> dict[str, Any]:
    raw_bullets = input_data.get("master_bullets")
    bullets = (
        [cast(dict[str, Any], b) for b in cast(list[Any], raw_bullets) if isinstance(b, Mapping)]
        if isinstance(raw_bullets, list)
        else []
    )
    jd = str(input_data.get("job_description") or "")
    guidance = str(input_data.get("guidance") or "") or None
    chosen = _rank_bullets(bullets, jd, guidance)

    tailored: list[dict[str, Any]] = []
    skills: list[str] = []
    seen_skills: set[str] = set()

    for b in chosen:
        bid = str(b.get("id") or "")
        text = str(b.get("content_text") or "").strip()
        if not bid or not text:
            continue
        tailored.append(
            {
                "source_bullet_id": bid,
                "tailored_text": text,
                "section_type": str(b.get("section_type") or "experience"),
                "org_or_title": str(b.get("org_or_title") or ""),
                "date_range": b.get("date_range"),
            }
        )
        raw_tags = b.get("skills_tags")
        tags = cast(list[Any], raw_tags) if isinstance(raw_tags, list) else []
        for tag in tags:
            tag_s = str(tag).strip()
            if tag_s and tag_s.lower() not in seen_skills:
                seen_skills.add(tag_s.lower())
                skills.append(tag_s)

    return {
        "tailored_bullets": tailored,
        "recommended_skills": skills[:12],
    }


def _fake_draft_cover_letter(input_data: Mapping[str, Any]) -> dict[str, Any]:
    raw_bullets = input_data.get("master_bullets")
    bullets = (
        [cast(dict[str, Any], b) for b in cast(list[Any], raw_bullets) if isinstance(b, Mapping)]
        if isinstance(raw_bullets, list)
        else []
    )
    jd = str(input_data.get("job_description") or "")
    guidance = str(input_data.get("guidance") or "").strip()
    job_title = str(input_data.get("job_title") or "Engineering Role")
    company = str(input_data.get("company") or "your team")
    chosen = _rank_bullets(bullets, jd, guidance)[:3]

    cited_ids = [str(b.get("id")) for b in chosen if b.get("id")]
    highlights = " ".join(str(b.get("content_text") or "").strip() for b in chosen)
    guidance_line = f"\n\nEmphasis: {guidance}." if guidance else ""
    body = (
        f"Dear {company} Hiring Team,\n\n"
        f"I am excited to apply for the {job_title} position at {company}. "
        f"My relevant experience includes: {highlights}{guidance_line}\n\n"
        "Thank you for your consideration."
    )
    return {
        "cover_letter_text": body,
        "cited_bullet_ids": cited_ids,
    }


def _fake_extract_skills(input_data: Mapping[str, Any]) -> dict[str, Any]:
    jd = str(input_data.get("job_description") or "")
    jd_lower = jd.lower()
    raw_skills = input_data.get("master_skills")
    master_skills = (
        [str(s).strip() for s in cast(list[Any], raw_skills) if str(s).strip()]
        if isinstance(raw_skills, list)
        else []
    )
    matched = [s for s in master_skills if s.lower() in jd_lower]
    selected = matched if matched else master_skills[:8]
    return {
        "recommended_skills": selected,
        "matched_jd_keywords": matched,
    }


def _fake_classify_email(input_data: Mapping[str, Any]) -> dict[str, Any]:
    subject = str(input_data.get("subject") or "").lower()
    snippet = str(input_data.get("snippet") or "").lower()
    combined = f"{subject} {snippet}"

    status: str | None = None
    confidence = 0.2
    if "offer" in combined:
        status, confidence = "Offer", 0.92
    elif "interview" in combined or "schedule" in combined:
        status, confidence = "Interview", 0.90
    elif "unfortunately" in combined or "not moving forward" in combined:
        status, confidence = "Rejected", 0.90
    elif "application received" in combined or "under review" in combined:
        status, confidence = "UnderReview", 0.88

    apps = input_data.get("tracked_applications")
    matched_id: str | None = None
    if isinstance(apps, list):
        candidates: list[dict[str, Any]] = []
        for raw_app in cast(list[Any], apps):
            if isinstance(raw_app, Mapping):
                app_map: dict[str, Any] = dict(cast(Mapping[str, Any], raw_app))
                if str(app_map.get("company") or "").lower() in combined:
                    candidates.append(app_map)
        if len(candidates) == 1:
            matched_id = str(candidates[0].get("id"))
        elif len(candidates) > 1:
            role_matches = [
                c for c in candidates if str(c.get("role_title") or "").lower() in combined
            ]
            if len(role_matches) == 1:
                matched_id = str(role_matches[0].get("id"))
            else:
                confidence = min(confidence, 0.5)

    return {
        "detected_status": status,
        "confidence_score": confidence,
        "matched_application_id": matched_id,
        "reasoning": "Deterministic keyword and single-role match classification.",
    }


def _fake_draft_outreach(input_data: Mapping[str, Any]) -> dict[str, Any]:
    company = str(input_data.get("company") or "your team")
    role_title = str(input_data.get("role_title") or "the role")
    contact_name = str(input_data.get("contact_name") or "Hiring Team")
    raw_bullets = input_data.get("master_bullets")
    bullets = (
        [cast(dict[str, Any], b) for b in cast(list[Any], raw_bullets) if isinstance(b, Mapping)]
        if isinstance(raw_bullets, list)
        else []
    )[:2]
    cited_ids = [str(b.get("id")) for b in bullets if b.get("id")]
    highlight = str(bullets[0].get("content_text") or "") if bullets else "my engineering work"
    msg = (
        f"Hi {contact_name}, I recently applied for {role_title} at {company}. "
        f"In my previous work ({highlight}), I delivered directly relevant results "
        "and would welcome a brief conversation."
    )
    return {
        "draft_message": msg[:2000],
        "cited_bullet_ids": cited_ids,
    }


class DeterministicFakeLLM:
    """Offline deterministic `PORT-001` implementation for unit/integration/contract tests."""

    provider_name: str = "fake"

    def __init__(self, *, model: str = "deterministic-v1") -> None:
        self._model = model
        self._capabilities = ProviderCapabilities(
            max_context_tokens=128_000,
            supports_json_schema=True,
            cost_per_1k_input_usd=0.0,
            cost_per_1k_output_usd=0.0,
            requests_per_minute=10_000,
        )

    @property
    def capabilities(self) -> ProviderCapabilities:
        """Declare deterministic fake capabilities ($0 cost)."""
        return self._capabilities

    async def generate_structured(
        self,
        task: str,
        schema: Mapping[str, Any],
        input_data: Mapping[str, Any],
        model_override: str | None = None,
    ) -> StructuredResult:
        """Deterministically synthesize schema-valid structured output for `task`."""
        effective_model = (model_override or self._model).strip() or "deterministic-v1"
        handlers = {
            "tailor_resume": _fake_tailor_resume,
            "draft_cover_letter": _fake_draft_cover_letter,
            "extract_skills": _fake_extract_skills,
            "classify_email": _fake_classify_email,
            "draft_outreach": _fake_draft_outreach,
        }
        handler = handlers.get(task)
        data = handler(input_data) if handler is not None else {}

        errors = validate_output_against_schema(data, schema)
        if errors:
            raise DomainError(
                "LLM_OUTPUT_INVALID",
                f"Fake LLM output failed schema validation: {'; '.join(errors)}",
                status_code=502,
            )

        return StructuredResult(
            provider=self.provider_name,
            model=effective_model,
            data=data,
            prompt_tokens=100,
            completion_tokens=50,
            cost_usd=0.0,
        )
