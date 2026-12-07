"""Application layer use cases UC-007 and UC-008 for SVC-003 pack-service."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from time import monotonic
from typing import Any, cast

from jobgers_shared.core_ports import Clock, Storage
from jobgers_shared.errors import DomainError
from jobgers_shared.ids import new_uuid7
from jobgers_shared.logging import get_logger

from services.pack.domain.entities import (
    EVENT_DATA_CLEAR_REQUESTED,
    EVENT_JOB_APPROVED,
    MAX_GUIDANCE_LENGTH,
    AiUsageRecord,
    ApplicationPack,
    JobListingSnapshot,
    MasterBullet,
    MasterProfileSnapshot,
    PdfExportResult,
    TailoredBullet,
    TruthfulnessAudit,
    render_plain_tex_resume,
)
from services.pack.domain.state_machines import validate_pack_transition
from services.pack.domain.truthfulness import verify_tailored_pack
from services.pack.ports.document_renderer import DocumentRenderer
from services.pack.ports.llm_provider import LLMProvider, StructuredResult, load_prompt_bundle
from services.pack.ports.repository import PackRepository
from services.pack.ports.upstream_clients import DiscoveryClient, ProfileClient

_logger = get_logger("services.pack.use_cases")

LOCAL_LLM_PROVIDERS: frozenset[str] = frozenset({"ollama", "fake"})


def _sanitize_filename_segment(value: str, fallback: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "-", value.strip()).strip("-")
    return cleaned[:40] if cleaned else fallback


def _bullets_to_prompt_dicts(bullets: Sequence[MasterBullet]) -> list[dict[str, Any]]:
    return [
        {
            "id": b.id,
            "section_type": b.section_type,
            "org_or_title": b.org_or_title,
            "date_range": b.date_range,
            "content_text": b.content_text,
            "skills_tags": list(b.skills_tags),
        }
        for b in bullets
    ]


def _parse_tailored_bullets(raw: Any) -> list[TailoredBullet]:
    if not isinstance(raw, list):
        return []
    parsed: list[TailoredBullet] = []
    for item in cast(list[Any], raw):
        if not isinstance(item, Mapping):
            continue
        m = cast(Mapping[str, Any], item)
        source_id = str(m.get("source_bullet_id") or "").strip()
        text = str(m.get("tailored_text") or "").strip()
        if not source_id and not text:
            continue
        parsed.append(
            TailoredBullet(
                source_bullet_id=source_id,
                tailored_text=text,
                section_type=str(m.get("section_type") or "experience"),
                org_or_title=str(m.get("org_or_title") or ""),
                date_range=(str(m["date_range"]) if m.get("date_range") is not None else None),
            )
        )
    return parsed


def _parse_str_list(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    return [str(item).strip() for item in cast(list[Any], raw) if str(item).strip()]


def _enrich_tailored_bullets(
    tailored: Sequence[TailoredBullet],
    master_bullets: Sequence[MasterBullet],
) -> list[TailoredBullet]:
    bullet_map = {b.id: b for b in master_bullets}
    enriched: list[TailoredBullet] = []
    for tb in tailored:
        src = bullet_map.get(tb.source_bullet_id)
        if src is None:
            enriched.append(tb)
            continue
        enriched.append(
            TailoredBullet(
                source_bullet_id=tb.source_bullet_id,
                tailored_text=tb.tailored_text,
                section_type=tb.section_type or src.section_type,
                org_or_title=tb.org_or_title or src.org_or_title,
                date_range=tb.date_range if tb.date_range is not None else src.date_range,
            )
        )
    return enriched


class PackService:
    """Orchestrates UC-007 (generate/regenerate) and UC-008 (edit/revert/export) for SVC-003."""

    def __init__(
        self,
        *,
        repo: PackRepository,
        clock: Clock,
        storage: Storage,
        profile_client: ProfileClient,
        discovery_client: DiscoveryClient,
        llm_provider: LLMProvider,
        document_renderer: DocumentRenderer,
        monthly_budget_usd: float = 10.0,
        provider_name: str = "fake",
        task_providers: Mapping[str, LLMProvider] | None = None,
        task_provider_names: Mapping[str, str] | None = None,
        prompts_dir: Path | str | None = None,
        on_truthfulness_result: Callable[[bool], None] | None = None,
        on_generation_duration: Callable[[float], None] | None = None,
        on_token_cost: Callable[[str, float], None] | None = None,
    ) -> None:
        self._repo = repo
        self._clock = clock
        self._storage = storage
        self._profile_client = profile_client
        self._discovery_client = discovery_client
        self._llm_provider = llm_provider
        self._document_renderer = document_renderer
        self._monthly_budget_usd = monthly_budget_usd
        self._provider_name = provider_name.strip().lower()
        self._task_providers = dict(task_providers) if task_providers is not None else {}
        self._task_provider_names = (
            {k: v.strip().lower() for k, v in task_provider_names.items()}
            if task_provider_names is not None
            else {}
        )
        self._prompts_dir = Path(prompts_dir) if prompts_dir is not None else None
        self._on_truthfulness_result = on_truthfulness_result
        self._on_generation_duration = on_generation_duration
        self._on_token_cost = on_token_cost

    async def check_ready(self) -> bool:
        """Return True when DB-003 is reachable."""
        return await self._repo.check_ready()

    def _provider_for_task(self, task: str) -> tuple[LLMProvider, str]:
        provider = self._task_providers.get(task, self._llm_provider)
        name = self._task_provider_names.get(task, self._provider_name)
        return provider, name

    async def _enforce_budget(self, provider_name: str) -> None:
        """Enforce DEC-027 monthly AI budget cap (80% warn, 100% block cloud, allow local)."""
        if provider_name in LOCAL_LLM_PROVIDERS:
            return

        now = self._clock.now_utc()
        spent = await self._repo.get_monthly_spend_usd(now.year, now.month)
        budget = self._monthly_budget_usd

        if spent >= budget:
            raise DomainError(
                "BUDGET_CAP_REACHED",
                (
                    f"Monthly AI budget cap (${budget:.2f}) reached "
                    f"(spent ${spent:.2f}). Switch AI_PROVIDER=ollama "
                    "or raise AI_MONTHLY_BUDGET_USD."
                ),
                status_code=429,
                details={"spent_usd": spent, "budget_usd": budget},
            )

        if budget > 0 and (spent / budget) >= 0.80:
            _logger.warning(
                "ai_budget_warning_threshold",
                spent_usd=round(spent, 4),
                budget_usd=budget,
                utilization_pct=round((spent / budget) * 100.0, 1),
            )

    async def _record_usage(
        self,
        *,
        pack_id: str | None,
        task: str,
        result: StructuredResult,
    ) -> None:
        record = AiUsageRecord(
            id=new_uuid7(),
            pack_id=pack_id,
            task=task,
            provider=result.provider,
            model=result.model,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            cost_usd=result.cost_usd,
            recorded_at=self._clock.now_utc(),
        )
        await self._repo.record_ai_usage(record)
        if self._on_token_cost is not None:
            self._on_token_cost(result.provider, result.cost_usd)

    def _read_cached_manual_jd(self, job_listing_id: str) -> str:
        """Read previously pasted `manual_jd_text` for `job_listing_id` from PORT-007 Storage."""
        try:
            raw = self._storage.read_blob(f"jd/{job_listing_id}.txt")
        except DomainError:
            return ""
        return raw.decode("utf-8", errors="replace").strip()

    async def _resolve_job_and_jd(
        self,
        job_listing_id: str,
        manual_jd_text: str | None,
        correlation_id: str | None,
    ) -> tuple[JobListingSnapshot, str]:
        job = await self._discovery_client.get_job_listing(
            job_listing_id,
            correlation_id=correlation_id,
        )
        manual_cleaned = manual_jd_text.strip() if manual_jd_text is not None else ""
        if manual_cleaned:
            self._storage.save_blob(
                f"jd/{job_listing_id}.txt",
                manual_cleaned.encode("utf-8"),
            )

        if job is None:
            fallback_jd = manual_cleaned or self._read_cached_manual_jd(job_listing_id)
            if not fallback_jd:
                raise DomainError(
                    "JD_UNREADABLE",
                    "Job description is empty or unreadable; please paste the JD manually.",
                    status_code=422,
                )
            return (
                JobListingSnapshot(
                    id=job_listing_id,
                    title="Target Role",
                    company="Target Company",
                    location_india="India",
                    job_url="",
                    description_text=fallback_jd,
                    status="Approved",
                ),
                fallback_jd,
            )

        effective_jd = (
            manual_cleaned
            or (job.description_text or "").strip()
            or self._read_cached_manual_jd(job_listing_id)
        )
        if not effective_jd:
            raise DomainError(
                "JD_UNREADABLE",
                "Job description is empty or unreadable; please paste the JD manually.",
                status_code=422,
            )
        return job, effective_jd

    async def _run_generation_pipeline(
        self,
        *,
        pack_id: str,
        profile: MasterProfileSnapshot,
        job: JobListingSnapshot,
        jd_text: str,
        guidance: str | None,
        correlation_id: str | None,
    ) -> tuple[
        list[TailoredBullet],
        str,
        list[str],
        TruthfulnessAudit,
        str,
        float,
    ]:
        if not profile.bullets:
            raise DomainError(
                "TRUTHFULNESS_CHECK_FAILED",
                "Cannot generate pack without parsed MasterProfile resume bullets.",
                status_code=422,
            )

        tailor_provider, tailor_provider_name = self._provider_for_task("tailor_resume")
        cover_provider, cover_provider_name = self._provider_for_task("draft_cover_letter")

        await self._enforce_budget(tailor_provider_name)
        if cover_provider_name != tailor_provider_name:
            await self._enforce_budget(cover_provider_name)

        tailor_bundle = load_prompt_bundle("tailor_resume", self._prompts_dir)
        cover_bundle = load_prompt_bundle("draft_cover_letter", self._prompts_dir)
        skills_bundle = load_prompt_bundle("extract_skills", self._prompts_dir)

        bullet_dicts = _bullets_to_prompt_dicts(profile.bullets)
        master_skills = sorted(
            {tag for bullet in profile.bullets for tag in bullet.skills_tags if tag.strip()}
        )

        total_cost = 0.0
        provider_label = ""
        feedback: str | None = None

        for attempt in range(2):
            tailor_input: dict[str, Any] = {
                "job_title": job.title,
                "company": job.company,
                "job_description": jd_text,
                "master_bullets": bullet_dicts,
                "candidate_name": profile.full_name,
                "target_titles": list(profile.target_titles),
                "guidance": guidance,
                "truthfulness_feedback": feedback,
            }
            cover_input: dict[str, Any] = {
                "job_title": job.title,
                "company": job.company,
                "job_description": jd_text,
                "master_bullets": bullet_dicts,
                "candidate_name": profile.full_name,
                "guidance": guidance,
                "truthfulness_feedback": feedback,
            }

            tailor_res = await tailor_provider.generate_structured(
                "tailor_resume",
                tailor_bundle.output_schema,
                tailor_input,
            )
            await self._record_usage(pack_id=pack_id, task="tailor_resume", result=tailor_res)
            total_cost += tailor_res.cost_usd
            provider_label = f"{tailor_res.provider}:{tailor_res.model}"

            cover_res = await cover_provider.generate_structured(
                "draft_cover_letter",
                cover_bundle.output_schema,
                cover_input,
            )
            await self._record_usage(pack_id=pack_id, task="draft_cover_letter", result=cover_res)
            total_cost += cover_res.cost_usd

            tailored_bullets = _parse_tailored_bullets(tailor_res.data.get("tailored_bullets"))
            recommended_skills = _parse_str_list(tailor_res.data.get("recommended_skills"))

            if not recommended_skills and master_skills:
                skills_provider, skills_provider_name = self._provider_for_task("extract_skills")
                await self._enforce_budget(skills_provider_name)
                skills_res = await skills_provider.generate_structured(
                    "extract_skills",
                    skills_bundle.output_schema,
                    {
                        "job_title": job.title,
                        "job_description": jd_text,
                        "master_skills": master_skills,
                        "master_bullets": bullet_dicts,
                    },
                )
                await self._record_usage(pack_id=pack_id, task="extract_skills", result=skills_res)
                total_cost += skills_res.cost_usd
                recommended_skills = _parse_str_list(skills_res.data.get("recommended_skills"))

            cover_letter_text = str(cover_res.data.get("cover_letter_text") or "").strip()
            cited_ids = _parse_str_list(cover_res.data.get("cited_bullet_ids"))

            audit = verify_tailored_pack(
                profile.bullets,
                tailored_bullets,
                recommended_skills,
                cited_cover_letter_bullet_ids=cited_ids,
            )
            if self._on_truthfulness_result is not None:
                self._on_truthfulness_result(audit.passed)

            if audit.passed:
                enriched = _enrich_tailored_bullets(tailored_bullets, profile.bullets)
                return (
                    enriched,
                    cover_letter_text,
                    recommended_skills,
                    audit,
                    provider_label,
                    total_cost,
                )

            violation_msgs = "; ".join(v.detail for v in audit.violations)
            _logger.warning(
                "br001_truthfulness_retry",
                pack_id=pack_id,
                job_listing_id=job.id,
                attempt=attempt + 1,
                violation_count=len(audit.violations),
                correlation_id=correlation_id,
            )
            if attempt == 0:
                valid_ids = ", ".join(b.id for b in profile.bullets)
                feedback = (
                    f"BR-001 violations detected: {violation_msgs}. "
                    f"Use ONLY valid source_bullet_id values ({valid_ids}) and verbatim metrics."
                )
                continue

            raise DomainError(
                "TRUTHFULNESS_CHECK_FAILED",
                f"BR-001 truthfulness verification failed: {violation_msgs}",
                status_code=422,
                details={
                    "violations": [
                        {
                            "rule": v.rule,
                            "detail": v.detail,
                            "source_bullet_id": v.source_bullet_id,
                            "token": v.token,
                        }
                        for v in audit.violations
                    ]
                },
            )

        raise AssertionError("unreachable")  # pragma: no cover

    async def generate_pack(
        self,
        *,
        job_listing_id: str,
        manual_jd_text: str | None = None,
        idempotency_key: str | None = None,
        correlation_id: str | None = None,
    ) -> ApplicationPack:
        """UC-007: Generate a BR-001-verified ApplicationPack for an approved job listing."""
        started = monotonic()
        scoped_idem_key = f"generate:{idempotency_key}" if idempotency_key else None
        if scoped_idem_key:
            existing_id = await self._repo.get_idempotent_pack_id(scoped_idem_key)
            if existing_id is not None:
                existing_pack = await self._repo.get_latest_pack(existing_id)
                if existing_pack is not None:
                    return existing_pack

        profile = await self._profile_client.get_master_profile(correlation_id=correlation_id)
        job, jd_text = await self._resolve_job_and_jd(
            job_listing_id,
            manual_jd_text,
            correlation_id,
        )

        prior_for_job = await self._repo.get_latest_by_job(job_listing_id)
        next_version = (prior_for_job.version_num + 1) if prior_for_job is not None else 1
        pack_id = new_uuid7()

        (
            tailored_bullets,
            cover_letter_text,
            recommended_skills,
            audit,
            provider_label,
            total_cost,
        ) = await self._run_generation_pipeline(
            pack_id=pack_id,
            profile=profile,
            job=job,
            jd_text=jd_text,
            guidance=None,
            correlation_id=correlation_id,
        )

        resume_tex = render_plain_tex_resume(profile, job, tailored_bullets, recommended_skills)
        pack = ApplicationPack(
            id=pack_id,
            job_listing_id=job_listing_id,
            version_num=next_version,
            status="Ready",
            selected_bullet_ids=audit.verified_bullet_ids,
            resume_tex_source=resume_tex,
            cover_letter_text=cover_letter_text,
            recommended_skills=tuple(recommended_skills),
            guidance_prompt=None,
            pdf_blob_path=None,
            llm_provider_used=provider_label,
            token_cost_usd=total_cost,
            created_at=self._clock.now_utc(),
        )
        saved = await self._repo.save_pack(pack)
        if scoped_idem_key:
            await self._repo.save_idempotent_pack_id(
                scoped_idem_key,
                saved.id,
                self._clock.now_utc(),
            )

        if self._on_generation_duration is not None:
            self._on_generation_duration(monotonic() - started)

        _logger.info(
            "pack_generated",
            pack_id=saved.id,
            job_listing_id=saved.job_listing_id,
            version_num=saved.version_num,
            provider=saved.llm_provider_used,
            cost_usd=saved.token_cost_usd,
            correlation_id=correlation_id,
        )
        return saved

    async def regenerate_pack(
        self,
        pack_id: str,
        *,
        guidance: str,
        idempotency_key: str | None = None,
        correlation_id: str | None = None,
    ) -> ApplicationPack:
        """UC-007 / FR-006.AC1: Regenerate pack with guidance (<=300 chars) preserving prior."""
        started = monotonic()
        cleaned_guidance = guidance.strip()
        if not cleaned_guidance or len(cleaned_guidance) > MAX_GUIDANCE_LENGTH:
            raise DomainError(
                "VALIDATION_ERROR",
                f"Regeneration guidance must be 1..{MAX_GUIDANCE_LENGTH} characters.",
                status_code=422,
            )

        scoped_regen_key = f"regenerate:{pack_id}:{idempotency_key}" if idempotency_key else None
        if scoped_regen_key:
            existing_id = await self._repo.get_idempotent_pack_id(scoped_regen_key)
            if existing_id is not None:
                existing_pack = await self._repo.get_latest_pack(existing_id)
                if existing_pack is not None:
                    return existing_pack

        current = await self._repo.get_latest_pack(pack_id)
        if current is None:
            raise DomainError("PACK_NOT_FOUND", f"Application pack {pack_id} not found.", 404)

        validate_pack_transition(current.status, "Edited")

        profile = await self._profile_client.get_master_profile(correlation_id=correlation_id)
        job, jd_text = await self._resolve_job_and_jd(
            current.job_listing_id,
            None,
            correlation_id,
        )

        new_id = new_uuid7()
        (
            tailored_bullets,
            cover_letter_text,
            recommended_skills,
            audit,
            provider_label,
            total_cost,
        ) = await self._run_generation_pipeline(
            pack_id=new_id,
            profile=profile,
            job=job,
            jd_text=jd_text,
            guidance=cleaned_guidance,
            correlation_id=correlation_id,
        )

        resume_tex = render_plain_tex_resume(profile, job, tailored_bullets, recommended_skills)
        updated = ApplicationPack(
            id=new_id,
            job_listing_id=current.job_listing_id,
            version_num=current.version_num + 1,
            status="Edited",
            selected_bullet_ids=audit.verified_bullet_ids,
            resume_tex_source=resume_tex,
            cover_letter_text=cover_letter_text,
            recommended_skills=tuple(recommended_skills),
            guidance_prompt=cleaned_guidance,
            pdf_blob_path=None,
            llm_provider_used=provider_label,
            token_cost_usd=total_cost,
            created_at=self._clock.now_utc(),
        )
        saved = await self._repo.append_version(updated)
        if scoped_regen_key:
            await self._repo.save_idempotent_pack_id(
                scoped_regen_key,
                saved.id,
                self._clock.now_utc(),
            )

        if self._on_generation_duration is not None:
            self._on_generation_duration(monotonic() - started)

        return saved

    async def get_pack(self, pack_id: str) -> ApplicationPack:
        """UC-008: Fetch the latest saved version of an ApplicationPack."""
        pack = await self._repo.get_latest_pack(pack_id)
        if pack is None:
            raise DomainError("PACK_NOT_FOUND", f"Application pack {pack_id} not found.", 404)
        return pack

    async def edit_pack(
        self,
        pack_id: str,
        *,
        resume_tex_source: str,
        cover_letter_text: str,
        recommended_skills: Sequence[str],
    ) -> ApplicationPack:
        """UC-008: Save user edits as a new version preserving prior version for revert."""
        current = await self._repo.get_latest_pack(pack_id)
        if current is None:
            raise DomainError("PACK_NOT_FOUND", f"Application pack {pack_id} not found.", 404)

        validate_pack_transition(current.status, "Edited")
        updated = ApplicationPack(
            id=new_uuid7(),
            job_listing_id=current.job_listing_id,
            version_num=current.version_num + 1,
            status="Edited",
            selected_bullet_ids=current.selected_bullet_ids,
            resume_tex_source=resume_tex_source,
            cover_letter_text=cover_letter_text,
            recommended_skills=tuple(s.strip() for s in recommended_skills if s.strip()),
            guidance_prompt=current.guidance_prompt,
            pdf_blob_path=None,
            llm_provider_used=current.llm_provider_used,
            token_cost_usd=0.0,
            created_at=self._clock.now_utc(),
        )
        return await self._repo.append_version(updated)

    async def revert_pack(self, pack_id: str) -> ApplicationPack:
        """UC-008: Revert ApplicationPack to `version_num - 1` or raise 409 NO_PRIOR_VERSION."""
        return await self._repo.revert_to_prior_version(pack_id)

    async def export_pdf(
        self,
        pack_id: str,
        *,
        correlation_id: str | None = None,
    ) -> PdfExportResult:
        """UC-008 / FR-006.AC2..AC3: Render PDF via PORT-004 or return 500 with .tex fallback."""
        current = await self._repo.get_latest_pack(pack_id)
        if current is None:
            raise DomainError("PACK_NOT_FOUND", f"Application pack {pack_id} not found.", 404)

        validate_pack_transition(current.status, "Exported")

        company_slug = "Company"
        role_slug = "Role"
        try:
            job = await self._discovery_client.get_job_listing(
                current.job_listing_id,
                correlation_id=correlation_id,
            )
            if job is not None:
                company_slug = _sanitize_filename_segment(job.company, "Company")
                role_slug = _sanitize_filename_segment(job.title, "Role")
        except DomainError:
            pass

        pdf_filename = f"Resume-{company_slug}-{role_slug}-v{current.version_num}.pdf"
        tex_filename = f"Resume-{company_slug}-{role_slug}-v{current.version_num}.tex"
        tex_blob_path = self._storage.save_blob(
            tex_filename,
            current.resume_tex_source.encode("utf-8"),
        )

        try:
            pdf_bytes = await self._document_renderer.render_pdf(current.resume_tex_source)
        except DomainError as exc:
            raise DomainError(
                "PDF_RENDER_FAILED",
                "LaTeX PDF rendering failed. Download the .tex source as fallback.",
                status_code=500,
                details={
                    "tex_fallback_url": f"/v1/packs/{current.id}",
                    "tex_fallback_path": tex_blob_path,
                    "tex_source": current.resume_tex_source,
                    "renderer_error": exc.message,
                },
            ) from exc
        except Exception as exc:
            raise DomainError(
                "PDF_RENDER_FAILED",
                "LaTeX PDF rendering failed. Download the .tex source as fallback.",
                status_code=500,
                details={
                    "tex_fallback_url": f"/v1/packs/{current.id}",
                    "tex_fallback_path": tex_blob_path,
                    "tex_source": current.resume_tex_source,
                    "renderer_error": type(exc).__name__,
                },
            ) from exc

        pdf_blob_path = self._storage.save_blob(pdf_filename, pdf_bytes)
        exported = ApplicationPack(
            id=current.id,
            job_listing_id=current.job_listing_id,
            version_num=current.version_num,
            status="Exported",
            selected_bullet_ids=current.selected_bullet_ids,
            resume_tex_source=current.resume_tex_source,
            cover_letter_text=current.cover_letter_text,
            recommended_skills=current.recommended_skills,
            guidance_prompt=current.guidance_prompt,
            pdf_blob_path=pdf_blob_path,
            llm_provider_used=current.llm_provider_used,
            token_cost_usd=current.token_cost_usd,
            created_at=current.created_at,
        )
        saved = await self._repo.save_pack(exported)
        return PdfExportResult(
            pack=saved,
            pdf_bytes=pdf_bytes,
            filename=pdf_filename,
            blob_path=pdf_blob_path,
        )

    async def handle_event(
        self,
        *,
        event_id: str,
        event_type: str,
        correlation_id: str,
        payload: Mapping[str, Any],
    ) -> dict[str, str]:
        """Consume EVT-002 (job approved) and EVT-007 (data clear) idempotently."""
        if event_type == EVENT_DATA_CLEAR_REQUESTED:
            await self._repo.clear_all_data()
            self._storage.delete_all()
            _logger.info(
                "pack_workspace_wiped",
                event_id=event_id,
                correlation_id=correlation_id,
            )
            return {"status": "wiped", "event_id": event_id}

        if await self._repo.has_processed_event(event_id):
            return {"status": "duplicate", "event_id": event_id}

        await self._repo.mark_event_processed(event_id, event_type, self._clock.now_utc())
        if event_type == EVENT_JOB_APPROVED:
            _logger.info(
                "pack_job_approved_event_recorded",
                event_id=event_id,
                job_listing_id=str(payload.get("job_listing_id") or ""),
                correlation_id=correlation_id,
            )
            return {"status": "processed", "event_id": event_id}

        return {"status": "ignored", "event_id": event_id}
