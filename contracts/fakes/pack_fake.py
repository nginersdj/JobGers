"""In-memory fake for SVC-003 (pack-service: API-007..API-008, SM-003)."""

from __future__ import annotations

from collections.abc import Collection
from datetime import UTC, datetime
from typing import Literal

from jobgers_shared.errors import DomainError
from jobgers_shared.ids import new_uuid7
from pydantic import BaseModel, Field

PackStatus = Literal["Drafting", "Ready", "Edited", "Exported", "Failed"]


def _utc_now_iso() -> str:
    return datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class ApplicationPack(BaseModel):
    """Tailored application pack stored in SVC-003 (DB-003)."""

    id: str
    job_listing_id: str
    version_num: int = Field(default=1, ge=1)
    status: PackStatus = "Drafting"
    selected_bullet_ids: list[str] = Field(default_factory=list)
    resume_tex_source: str = ""
    cover_letter_text: str = ""
    recommended_skills: list[str] = Field(default_factory=list)
    guidance_prompt: str | None = Field(default=None, max_length=300)
    pdf_blob_path: str | None = None
    llm_provider_used: str = "fake:deterministic"
    token_cost_usd: float = Field(default=0.0, ge=0.0)
    created_at: str


MAX_JD_TEXT_CHARS = 50_000
MAX_GUIDANCE_CHARS = 300


class PackFake:
    """In-memory fake for SVC-003 (`API-007`..`API-008`, `SM-003`)."""

    service_name: str = "pack-service"

    def __init__(self) -> None:
        self._packs: dict[str, ApplicationPack] = {}
        self._versions: dict[str, list[ApplicationPack]] = {}
        self._idempotency: dict[str, ApplicationPack] = {}

    def generate_pack(
        self,
        *,
        job_listing_id: str,
        manual_jd_text: str | None = None,
        selected_bullet_ids: list[str] | None = None,
        valid_bullet_ids: Collection[str] | None = None,
        recommended_skills: list[str] | None = None,
        valid_skills: Collection[str] | None = None,
        llm_provider_used: str = "fake:deterministic",
        token_cost_usd: float = 0.0,
        idempotency_key: str | None = None,
    ) -> ApplicationPack:
        """Handle API-007 POST /v1/packs/generate enforcing BR-001 claim verification."""
        if idempotency_key:
            cache_key = f"generate:{idempotency_key}"
            if cache_key in self._idempotency:
                return self._idempotency[cache_key].model_copy(deep=True)

        jd_text = (manual_jd_text or "").strip()
        if not jd_text:
            raise DomainError(
                "JD_UNREADABLE",
                "Job description is empty or unreadable; please paste the JD manually",
                422,
            )
        if len(jd_text) > MAX_JD_TEXT_CHARS:
            raise DomainError(
                "VALIDATION_ERROR",
                f"Job description must be {MAX_JD_TEXT_CHARS} characters or fewer",
                422,
            )

        chosen_bullets = list(selected_bullet_ids or [])
        if valid_bullet_ids is not None:
            valid_set = set(valid_bullet_ids)
            unverified = [bid for bid in chosen_bullets if bid not in valid_set]
            if unverified:
                raise DomainError(
                    "TRUTHFULNESS_CHECK_FAILED",
                    f"BR-001 rejected unverified bullet IDs: {unverified}",
                    422,
                )

        chosen_skills = list(recommended_skills or ["python", "distributed-systems"])
        if valid_skills is not None:
            allowed_skills = {s.strip().lower() for s in valid_skills if s.strip()}
            unverified_skills = [
                skill for skill in chosen_skills if skill.strip().lower() not in allowed_skills
            ]
            if unverified_skills:
                raise DomainError(
                    "TRUTHFULNESS_CHECK_FAILED",
                    f"BR-001 rejected unverified skills: {unverified_skills}",
                    422,
                )

        pack_id = new_uuid7()
        tex_lines = "\n".join(f"\\item Bullet {bid}" for bid in chosen_bullets) or "\\item Summary"
        pack = ApplicationPack(
            id=pack_id,
            job_listing_id=job_listing_id,
            version_num=1,
            status="Ready",
            selected_bullet_ids=chosen_bullets,
            resume_tex_source=(
                "\\documentclass{article}\n\\begin{document}\n"
                f"\\begin{{itemize}}\n{tex_lines}\n\\end{{itemize}}\n"
                "\\end{document}\n"
            ),
            cover_letter_text=(
                "Dear Hiring Team,\n\n"
                "Please find my tailored experience aligned to your engineering role.\n"
            ),
            recommended_skills=chosen_skills,
            llm_provider_used=llm_provider_used,
            token_cost_usd=token_cost_usd,
            created_at=_utc_now_iso(),
        )
        self._packs[pack_id] = pack
        self._versions[pack_id] = [pack.model_copy(deep=True)]
        if idempotency_key:
            self._idempotency[f"generate:{idempotency_key}"] = pack.model_copy(deep=True)
        return pack.model_copy(deep=True)

    def regenerate_pack(
        self,
        pack_id: str,
        *,
        guidance: str,
        idempotency_key: str | None = None,
    ) -> ApplicationPack:
        """Handle API-007 POST /v1/packs/{id}/regenerate preserving prior version."""
        if idempotency_key:
            cache_key = f"regenerate:{pack_id}:{idempotency_key}"
            if cache_key in self._idempotency:
                return self._idempotency[cache_key].model_copy(deep=True)

        pack = self._packs.get(pack_id)
        if pack is None:
            raise DomainError("PACK_NOT_FOUND", f"Application pack {pack_id} not found", 404)
        stripped_guidance = guidance.strip()
        if not stripped_guidance or len(guidance) > MAX_GUIDANCE_CHARS:
            raise DomainError(
                "VALIDATION_ERROR",
                f"Regeneration guidance must be between 1 and {MAX_GUIDANCE_CHARS} characters",
                422,
            )
        if pack.status not in {"Ready", "Edited", "Exported"}:
            raise DomainError(
                "INVALID_PACK_TRANSITION",
                f"Cannot regenerate a pack in status {pack.status}",
                409,
            )

        updated = pack.model_copy(deep=True)
        updated.version_num += 1
        updated.status = "Edited"
        updated.guidance_prompt = guidance
        updated.cover_letter_text = f"{pack.cover_letter_text.rstrip()}\n\nFocus: {guidance}\n"
        updated.created_at = _utc_now_iso()
        self._packs[pack_id] = updated
        self._versions[pack_id].append(updated.model_copy(deep=True))
        if idempotency_key:
            self._idempotency[f"regenerate:{pack_id}:{idempotency_key}"] = updated.model_copy(
                deep=True
            )
        return updated.model_copy(deep=True)

    def get_pack(self, pack_id: str) -> ApplicationPack:
        """Handle API-008 GET /v1/packs/{id}."""
        pack = self._packs.get(pack_id)
        if pack is None:
            raise DomainError("PACK_NOT_FOUND", f"Application pack {pack_id} not found", 404)
        return pack.model_copy(deep=True)

    def update_pack(
        self,
        pack_id: str,
        *,
        resume_tex_source: str | None = None,
        cover_letter_text: str | None = None,
        recommended_skills: list[str] | None = None,
        idempotency_key: str | None = None,
    ) -> ApplicationPack:
        """Handle API-008 PATCH /v1/packs/{id} enforcing SM-003."""
        if idempotency_key:
            cache_key = f"update:{pack_id}:{idempotency_key}"
            if cache_key in self._idempotency:
                return self._idempotency[cache_key].model_copy(deep=True)

        pack = self._packs.get(pack_id)
        if pack is None:
            raise DomainError("PACK_NOT_FOUND", f"Application pack {pack_id} not found", 404)
        if pack.status not in {"Ready", "Edited", "Exported"}:
            raise DomainError(
                "INVALID_PACK_TRANSITION",
                f"Cannot edit pack in status {pack.status}",
                409,
            )

        updated = pack.model_copy(deep=True)
        updated.version_num += 1
        updated.status = "Edited"
        if resume_tex_source is not None:
            updated.resume_tex_source = resume_tex_source
        if cover_letter_text is not None:
            updated.cover_letter_text = cover_letter_text
        if recommended_skills is not None:
            updated.recommended_skills = list(recommended_skills)
        updated.created_at = _utc_now_iso()
        self._packs[pack_id] = updated
        self._versions[pack_id].append(updated.model_copy(deep=True))
        if idempotency_key:
            self._idempotency[f"update:{pack_id}:{idempotency_key}"] = updated.model_copy(deep=True)
        return updated.model_copy(deep=True)

    def revert_pack(self, pack_id: str) -> ApplicationPack:
        """Handle API-008 POST /v1/packs/{id}/revert."""
        if pack_id not in self._packs:
            raise DomainError("PACK_NOT_FOUND", f"Application pack {pack_id} not found", 404)
        history = self._versions.get(pack_id, [])
        if len(history) < 2:
            raise DomainError(
                "NO_PRIOR_VERSION",
                "No prior version is available to revert to",
                409,
            )
        history.pop()
        prior = history[-1].model_copy(deep=True)
        self._packs[pack_id] = prior
        return prior.model_copy(deep=True)

    def export_pdf(
        self,
        pack_id: str,
        *,
        simulate_render_failure: bool = False,
    ) -> bytes:
        """Handle API-008 POST /v1/packs/{id}/export/pdf enforcing SM-003."""
        pack = self._packs.get(pack_id)
        if pack is None:
            raise DomainError("PACK_NOT_FOUND", f"Application pack {pack_id} not found", 404)
        if pack.status not in {"Ready", "Edited", "Exported"}:
            raise DomainError(
                "INVALID_PACK_TRANSITION",
                f"Cannot export PDF from status {pack.status}",
                409,
            )
        if simulate_render_failure:
            raise DomainError(
                "PDF_RENDER_FAILED",
                "PDF compilation failed; download the raw .tex source as a fallback.",
                500,
                details={
                    "pack_id": pack_id,
                    "tex_fallback_source": pack.resume_tex_source,
                },
            )
        pack.status = "Exported"
        pack.pdf_blob_path = f"blobs/pack/{pack_id}-v{pack.version_num}.pdf"
        self._versions[pack_id][-1] = pack.model_copy(deep=True)
        return b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"

    def clear_data(self) -> None:
        """Clear all packs and version history (EVT-007)."""
        self._packs.clear()
        self._versions.clear()
        self._idempotency.clear()


InMemoryPackClient = PackFake
