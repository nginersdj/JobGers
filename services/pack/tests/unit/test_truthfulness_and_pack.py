"""Unit tests for SVC-003 domain rules (BR-001, SM-003, DEC-027, EC-001, SEC-002/006/007)."""

from __future__ import annotations

import io
import json
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from jobgers_shared.core_ports import FrozenClock, TempStorage
from jobgers_shared.errors import DomainError
from jobgers_shared.ids import new_uuid7
from jobgers_shared.logging import configure_logging, get_logger
from sqlalchemy.ext.asyncio import AsyncEngine

from contracts.fakes.profile_fake import (
    create_seeded_master_profile,
    create_seeded_resume_bullets,
)
from services.pack.adapters.db.models import Base
from services.pack.adapters.db.repository import (
    SqlAlchemyPackRepository,
    create_sqlite_engine,
)
from services.pack.adapters.llm import (
    FallbackLLMProvider,
    minimize_input_for_cloud,
)
from services.pack.adapters.llm.fake_llm import DeterministicFakeLLM
from services.pack.application.use_cases import PackService
from services.pack.domain.entities import (
    AiUsageRecord,
    ApplicationPack,
    JobListingSnapshot,
    MasterBullet,
    MasterProfileSnapshot,
    TailoredBullet,
    TruthfulnessAudit,
    escape_latex,
)
from services.pack.domain.state_machines import validate_pack_transition
from services.pack.domain.truthfulness import verify_tailored_pack
from services.pack.ports.document_renderer import FakePdfRenderer
from services.pack.ports.llm_provider import (
    LLMProvider,
    ProviderCapabilities,
    StructuredResult,
)

FROZEN_NOW = datetime(2026, 4, 1, 10, 0, 0, tzinfo=UTC)


def _master_bullets_from_18_fixture() -> list[MasterBullet]:
    return [
        MasterBullet(
            id=bullet.id,
            profile_id=bullet.profile_id,
            section_type=bullet.section_type,
            org_or_title=bullet.org_or_title,
            date_range=bullet.date_range,
            content_text=bullet.content_text,
            skills_tags=tuple(bullet.skills_tags),
            sort_order=bullet.sort_order,
        )
        for bullet in create_seeded_resume_bullets()
    ]


def _profile_snapshot() -> MasterProfileSnapshot:
    prof = create_seeded_master_profile()
    return MasterProfileSnapshot(
        id=prof.id,
        full_name=prof.full_name,
        email=prof.email,
        phone=prof.phone,
        target_titles=tuple(prof.target_titles),
        experience_level=prof.experience_level,
        bullets=tuple(_master_bullets_from_18_fixture()),
    )


def _job_snapshot(job_id: str | None = None, description: str | None = None) -> JobListingSnapshot:
    resolved_id = job_id or new_uuid7()
    return JobListingSnapshot(
        id=resolved_id,
        company="Razorpay",
        title="Staff Backend Engineer",
        location_india="Bengaluru",
        job_url=f"https://boards.greenhouse.io/razorpay/jobs/{resolved_id}",
        description_text=(
            description
            if description is not None
            else (
                "Seeking Staff Backend Engineer with strong engineering team leadership "
                "and public speaking at tech conferences. Must lead Python/Kafka teams."
            )
        ),
        status="Approved",
    )


class _StubProfileClient:
    def __init__(self, snapshot: MasterProfileSnapshot) -> None:
        self._snapshot = snapshot

    async def get_master_profile(self, correlation_id: str | None = None) -> MasterProfileSnapshot:
        del correlation_id
        return self._snapshot


class _StubDiscoveryClient:
    def __init__(self, jobs: dict[str, JobListingSnapshot]) -> None:
        self._jobs = jobs

    async def get_job_listing(
        self, job_listing_id: str, correlation_id: str | None = None
    ) -> JobListingSnapshot | None:
        del correlation_id
        return self._jobs.get(job_listing_id)


class _ScriptedLLMProvider(LLMProvider):
    """Deterministic test LLM returning pre-scripted responses or raising scripted errors."""

    def __init__(
        self,
        *,
        provider: str = "gemini",
        model: str = "test-model-v1",
        outcomes: list[StructuredResult | Exception],
        cost_per_1k_input_usd: float = 0.001,
        cost_per_1k_output_usd: float = 0.002,
    ) -> None:
        self._provider = provider
        self._model = model
        self._outcomes = list(outcomes)
        self.calls: list[dict[str, Any]] = []
        self._caps = ProviderCapabilities(
            max_context_tokens=128_000,
            supports_json_schema=True,
            cost_per_1k_input_usd=cost_per_1k_input_usd,
            cost_per_1k_output_usd=cost_per_1k_output_usd,
            requests_per_minute=60,
        )

    @property
    def capabilities(self) -> ProviderCapabilities:
        return self._caps

    async def generate_structured(
        self,
        task: str,
        schema: Mapping[str, Any],
        input_data: Mapping[str, Any],
        model_override: str | None = None,
    ) -> StructuredResult:
        del schema
        self.calls.append(
            {
                "task": task,
                "input_data": dict(input_data),
                "model_override": model_override,
            }
        )
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


async def _make_pack_service(
    tmp_path: Path,
    *,
    llm_provider: LLMProvider,
    jobs: dict[str, JobListingSnapshot],
    monthly_budget_usd: float = 10.0,
    provider_name: str = "gemini",
) -> tuple[PackService, SqlAlchemyPackRepository, AsyncEngine, TempStorage]:
    engine = create_sqlite_engine(tmp_path / "pack_unit.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    repo = SqlAlchemyPackRepository(engine)
    storage = TempStorage()
    service = PackService(
        repo=repo,
        clock=FrozenClock(FROZEN_NOW),
        storage=storage,
        profile_client=_StubProfileClient(_profile_snapshot()),
        discovery_client=_StubDiscoveryClient(jobs),
        llm_provider=llm_provider,
        document_renderer=FakePdfRenderer(),
        monthly_budget_usd=monthly_budget_usd,
        provider_name=provider_name,
    )
    return service, repo, engine, storage


# ---------------------------------------------------------------------------
# BR-001: 18-Bullet Worked Example & Deterministic Truthfulness Guard
# ---------------------------------------------------------------------------


async def test_BR001_18_bullet_worked_example_rejects_fabricated_claim(tmp_path: Path) -> None:
    master_bullets = _master_bullets_from_18_fixture()
    assert len(master_bullets) == 18

    # 8 real leadership bullets from the 18-bullet fixture (0 mention public speaking)
    leadership_bullets = [b for b in master_bullets if "leadership" in b.skills_tags][:8]
    assert len(leadership_bullets) == 8
    assert all("public speaking" not in b.content_text.lower() for b in master_bullets)

    valid_tailored = [
        TailoredBullet(
            source_bullet_id=b.id,
            tailored_text=b.content_text,
            section_type=b.section_type,
            org_or_title=b.org_or_title,
            date_range=b.date_range,
        )
        for b in leadership_bullets
    ]
    valid_audit = verify_tailored_pack(
        master_bullets=master_bullets,
        tailored_bullets=valid_tailored,
        recommended_skills=["leadership", "python", "mentoring"],
        cited_cover_letter_bullet_ids=[b.id for b in leadership_bullets[:2]],
    )
    assert isinstance(valid_audit, TruthfulnessAudit)
    assert valid_audit.passed is True
    assert valid_audit.violations == ()
    assert len(valid_audit.verified_bullet_ids) == 8

    # 1. Fabricated "public speaking" skill rejected deterministically
    fabricated_skill_audit = verify_tailored_pack(
        master_bullets=master_bullets,
        tailored_bullets=valid_tailored,
        recommended_skills=["leadership", "public speaking"],
    )
    assert fabricated_skill_audit.passed is False
    assert any(
        v.rule == "UNMAPPED_SKILL" and "public speaking" in v.detail.lower()
        for v in fabricated_skill_audit.violations
    )

    # 2. Non-existent source_bullet_id rejected deterministically
    unknown_id_audit = verify_tailored_pack(
        master_bullets=master_bullets,
        tailored_bullets=[
            TailoredBullet(
                source_bullet_id="01950000-0000-7000-8000-999999999999",
                tailored_text="Delivered keynote speeches to 500 engineers.",
            )
        ],
        recommended_skills=["leadership"],
    )
    assert unknown_id_audit.passed is False
    assert any(v.rule == "UNMAPPED_BULLET_ID" for v in unknown_id_audit.violations)

    # 3. Fabricated numeric metric rejected deterministically (14M -> 99M)
    fabricated_metric_audit = verify_tailored_pack(
        master_bullets=master_bullets,
        tailored_bullets=[
            TailoredBullet(
                source_bullet_id=leadership_bullets[0].id,
                tailored_text=(
                    "Led a 6-engineer checkout reliability squad delivering UPI intent flows "
                    "for 99M daily orders."
                ),
            )
        ],
        recommended_skills=["leadership"],
    )
    assert fabricated_metric_audit.passed is False
    assert any(
        v.rule == "UNMAPPED_METRIC" and (v.token or "").lower() == "99m"
        for v in fabricated_metric_audit.violations
    )

    # 4. PackService: 1x corrective retry succeeds when LLM fixes violation on retry
    job = _job_snapshot()
    tailor_bad = StructuredResult(
        provider="gemini",
        model="test-model-v1",
        data={
            "tailored_bullets": [
                {"source_bullet_id": b.id, "tailored_text": b.content_text}
                for b in leadership_bullets
            ],
            "recommended_skills": ["leadership", "public speaking"],
        },
        prompt_tokens=100,
        completion_tokens=50,
        cost_usd=0.01,
    )
    cover_ok = StructuredResult(
        provider="gemini",
        model="test-model-v1",
        data={
            "cover_letter_text": "Led a 6-engineer squad delivering UPI intent flows.",
            "cited_bullet_ids": [leadership_bullets[0].id],
        },
        prompt_tokens=80,
        completion_tokens=40,
        cost_usd=0.01,
    )
    tailor_ok = StructuredResult(
        provider="gemini",
        model="test-model-v1",
        data={
            "tailored_bullets": [
                {"source_bullet_id": b.id, "tailored_text": b.content_text}
                for b in leadership_bullets
            ],
            "recommended_skills": ["leadership", "python"],
        },
        prompt_tokens=120,
        completion_tokens=55,
        cost_usd=0.01,
    )
    retry_llm = _ScriptedLLMProvider(outcomes=[tailor_bad, cover_ok, tailor_ok, cover_ok])
    service, _repo, engine, storage = await _make_pack_service(
        tmp_path / "retry_ok",
        llm_provider=retry_llm,
        jobs={job.id: job},
    )
    try:
        pack = await service.generate_pack(job_listing_id=job.id)
        assert pack.status == "Ready"
        assert len(pack.selected_bullet_ids) == 8
        assert "public speaking" not in [s.lower() for s in pack.recommended_skills]
        assert len(retry_llm.calls) == 4
        assert retry_llm.calls[2]["input_data"]["truthfulness_feedback"] is not None
    finally:
        storage.cleanup()
        await engine.dispose()

    # 5. Persistent violation after 1x retry -> 422 TRUTHFULNESS_CHECK_FAILED
    job2 = _job_snapshot()
    always_bad_llm = _ScriptedLLMProvider(outcomes=[tailor_bad, cover_ok, tailor_bad, cover_ok])
    fail_service, _fail_repo, fail_engine, fail_storage = await _make_pack_service(
        tmp_path / "retry_fail",
        llm_provider=always_bad_llm,
        jobs={job2.id: job2},
    )
    try:
        with pytest.raises(DomainError) as exc_info:
            await fail_service.generate_pack(job_listing_id=job2.id)
        assert exc_info.value.status_code == 422
        assert exc_info.value.code == "TRUTHFULNESS_CHECK_FAILED"
    finally:
        fail_storage.cleanup()
        await fail_engine.dispose()


# ---------------------------------------------------------------------------
# DEC-027 & SEC-006: Monthly Budget Cap & Cloud Data Minimization
# ---------------------------------------------------------------------------


async def test_DEC027_budget_cap_blocks_cloud_allows_ollama(tmp_path: Path) -> None:
    log_stream = io.StringIO()
    configure_logging("pack-budget-test", stream=log_stream)

    # 1. SEC-006: minimize_input_for_cloud strips phone and street address
    minimized = minimize_input_for_cloud(
        {
            "full_name": "Aarav Sharma",
            "phone": "+91-9876543210",
            "street_address": "42 MG Road, Bengaluru 560038",
            "address": "Indiranagar",
            "job_description": "Lead Python backend services.",
            "master_bullets": [
                {
                    "id": "01950000-0000-7000-8000-000000000101",
                    "content_text": "Led a 6-engineer checkout squad.",
                    "skills_tags": ["python", "leadership"],
                }
            ],
        }
    )
    wire_json = json.dumps(minimized)
    assert "+91-9876543210" not in wire_json
    assert "42 MG Road" not in wire_json
    assert "Indiranagar" not in wire_json

    bullets = _master_bullets_from_18_fixture()
    tailor_ok = StructuredResult(
        provider="gemini",
        model="test-model-v1",
        data={
            "tailored_bullets": [
                {"source_bullet_id": bullets[0].id, "tailored_text": bullets[0].content_text}
            ],
            "recommended_skills": ["python", "leadership"],
        },
        cost_usd=0.05,
    )
    cover_ok = StructuredResult(
        provider="gemini",
        model="test-model-v1",
        data={
            "cover_letter_text": "Led a 6-engineer checkout squad.",
            "cited_bullet_ids": [bullets[0].id],
        },
        cost_usd=0.05,
    )

    # 2. 80% spend logs warning and allows cloud call
    job1 = _job_snapshot()
    warn_llm = _ScriptedLLMProvider(provider="gemini", outcomes=[tailor_ok, cover_ok])
    warn_service, warn_repo, warn_engine, warn_storage = await _make_pack_service(
        tmp_path / "budget_warn",
        llm_provider=warn_llm,
        jobs={job1.id: job1},
        monthly_budget_usd=10.0,
        provider_name="gemini",
    )
    try:
        await warn_repo.record_ai_usage(
            AiUsageRecord(
                id=new_uuid7(),
                pack_id=None,
                task="tailor_resume",
                provider="gemini",
                model="test-model-v1",
                prompt_tokens=1000,
                completion_tokens=500,
                cost_usd=8.25,
                recorded_at=FROZEN_NOW,
            )
        )
        pack = await warn_service.generate_pack(job_listing_id=job1.id)
        assert pack.status == "Ready"
        assert "ai_budget_warning_threshold" in log_stream.getvalue()
        sent = json.dumps(warn_llm.calls[0]["input_data"])
        assert "+91-9876543210" not in sent
    finally:
        warn_storage.cleanup()
        await warn_engine.dispose()

    # 3. 100% spend blocks cloud provider with 429 BUDGET_CAP_REACHED
    job2 = _job_snapshot()
    blocked_llm = _ScriptedLLMProvider(provider="gemini", outcomes=[tailor_ok, cover_ok])
    cap_service, cap_repo, cap_engine, cap_storage = await _make_pack_service(
        tmp_path / "budget_cap",
        llm_provider=blocked_llm,
        jobs={job2.id: job2},
        monthly_budget_usd=10.0,
        provider_name="gemini",
    )
    try:
        await cap_repo.record_ai_usage(
            AiUsageRecord(
                id=new_uuid7(),
                pack_id=None,
                task="tailor_resume",
                provider="gemini",
                model="test-model-v1",
                prompt_tokens=2000,
                completion_tokens=1000,
                cost_usd=10.00,
                recorded_at=FROZEN_NOW,
            )
        )
        with pytest.raises(DomainError) as exc_info:
            await cap_service.generate_pack(job_listing_id=job2.id)
        assert exc_info.value.status_code == 429
        assert exc_info.value.code == "BUDGET_CAP_REACHED"
        assert blocked_llm.calls == []
    finally:
        cap_storage.cleanup()
        await cap_engine.dispose()

    # 4. Local Ollama ($0.00) remains unaffected even at 100%+ monthly budget
    job3 = _job_snapshot()
    ollama_tailor = StructuredResult(
        provider="ollama",
        model="llama3.2:3b",
        data=tailor_ok.data,
        cost_usd=0.0,
    )
    ollama_cover = StructuredResult(
        provider="ollama",
        model="llama3.2:3b",
        data=cover_ok.data,
        cost_usd=0.0,
    )
    ollama_llm = _ScriptedLLMProvider(
        provider="ollama",
        model="llama3.2:3b",
        outcomes=[ollama_tailor, ollama_cover],
        cost_per_1k_input_usd=0.0,
        cost_per_1k_output_usd=0.0,
    )
    ollama_service, ollama_repo, ollama_engine, ollama_storage = await _make_pack_service(
        tmp_path / "budget_ollama",
        llm_provider=ollama_llm,
        jobs={job3.id: job3},
        monthly_budget_usd=10.0,
        provider_name="ollama",
    )
    try:
        await ollama_repo.record_ai_usage(
            AiUsageRecord(
                id=new_uuid7(),
                pack_id=None,
                task="tailor_resume",
                provider="gemini",
                model="test-model-v1",
                prompt_tokens=2000,
                completion_tokens=1000,
                cost_usd=12.00,
                recorded_at=FROZEN_NOW,
            )
        )
        local_pack = await ollama_service.generate_pack(job_listing_id=job3.id)
        assert local_pack.status == "Ready"
        assert local_pack.token_cost_usd == 0.0
    finally:
        ollama_storage.cleanup()
        await ollama_engine.dispose()


# ---------------------------------------------------------------------------
# EC-001: LLM Timeout Triggers Fallback or 503 Preserving Prior Draft
# ---------------------------------------------------------------------------


async def test_EC001_llm_timeout_triggers_fallback_or_503(tmp_path: Path) -> None:
    bullets = _master_bullets_from_18_fixture()
    tailor_data = {
        "tailored_bullets": [
            {"source_bullet_id": bullets[0].id, "tailored_text": bullets[0].content_text}
        ],
        "recommended_skills": ["python", "leadership"],
    }
    cover_data = {
        "cover_letter_text": "Led a 6-engineer checkout squad.",
        "cited_bullet_ids": [bullets[0].id],
    }

    # 1. Primary times out -> FallbackLLMProvider delegates to fallback provider and succeeds
    primary_timeout = _ScriptedLLMProvider(
        provider="gemini",
        outcomes=[
            DomainError("LLM_UNAVAILABLE", "Request timed out", status_code=503),
            DomainError("LLM_UNAVAILABLE", "Request timed out", status_code=503),
        ],
    )
    fallback_ok = _ScriptedLLMProvider(
        provider="ollama",
        model="local-fallback-v1",
        outcomes=[
            StructuredResult(
                provider="ollama",
                model="local-fallback-v1",
                data=tailor_data,
                cost_usd=0.0,
            ),
            StructuredResult(
                provider="ollama",
                model="local-fallback-v1",
                data=cover_data,
                cost_usd=0.0,
            ),
        ],
        cost_per_1k_input_usd=0.0,
        cost_per_1k_output_usd=0.0,
    )
    fallback_chain = FallbackLLMProvider(primary=primary_timeout, fallback=fallback_ok)
    job = _job_snapshot()
    service, _repo, engine, storage = await _make_pack_service(
        tmp_path / "fallback_ok",
        llm_provider=fallback_chain,
        jobs={job.id: job},
        provider_name="gemini",
    )
    try:
        v1 = await service.generate_pack(job_listing_id=job.id)
        assert v1.status == "Ready"
        assert v1.version_num == 1
        assert "ollama" in v1.llm_provider_used
    finally:
        storage.cleanup()
        await engine.dispose()

    # 2. Primary AND fallback fail -> 503 LLM_UNAVAILABLE preserving prior v1 draft
    prior_ok = _ScriptedLLMProvider(
        provider="gemini",
        outcomes=[
            StructuredResult(
                provider="gemini",
                model="test-model-v1",
                data=tailor_data,
                cost_usd=0.01,
            ),
            StructuredResult(
                provider="gemini",
                model="test-model-v1",
                data=cover_data,
                cost_usd=0.01,
            ),
            DomainError("LLM_UNAVAILABLE", "Primary timed out on regenerate", status_code=503),
        ],
    )
    fallback_fail = _ScriptedLLMProvider(
        provider="ollama",
        outcomes=[
            DomainError("LLM_UNAVAILABLE", "Fallback also timed out", status_code=503),
        ],
        cost_per_1k_input_usd=0.0,
        cost_per_1k_output_usd=0.0,
    )
    failing_chain = FallbackLLMProvider(primary=prior_ok, fallback=fallback_fail)
    job2 = _job_snapshot()
    fail_service, _fail_repo, fail_engine, fail_storage = await _make_pack_service(
        tmp_path / "fallback_503",
        llm_provider=failing_chain,
        jobs={job2.id: job2},
        provider_name="gemini",
    )
    try:
        saved_v1 = await fail_service.generate_pack(job_listing_id=job2.id)
        with pytest.raises(DomainError) as exc_info:
            await fail_service.regenerate_pack(
                saved_v1.id,
                guidance="Emphasize distributed systems experience",
            )
        assert exc_info.value.status_code == 503
        assert exc_info.value.code == "LLM_UNAVAILABLE"

        preserved = await fail_service.get_pack(saved_v1.id)
        assert preserved.version_num == 1
        assert preserved.status == "Ready"
        assert preserved.cover_letter_text == saved_v1.cover_letter_text
    finally:
        fail_storage.cleanup()
        await fail_engine.dispose()


# ---------------------------------------------------------------------------
# SM-003 & SEC-007: Pack State Machine & LaTeX Special-Character Escaping
# ---------------------------------------------------------------------------


def test_SM003_pack_state_transitions_and_latex_escaping() -> None:
    valid_transitions: list[tuple[Any, Any]] = [
        ("Drafting", "Ready"),
        ("Drafting", "Failed"),
        ("Failed", "Drafting"),
        ("Ready", "Edited"),
        ("Ready", "Exported"),
        ("Edited", "Edited"),
        ("Edited", "Exported"),
        ("Exported", "Edited"),
        ("Exported", "Exported"),
    ]
    for current, target in valid_transitions:
        validate_pack_transition(current, target)

    invalid_transitions: list[tuple[Any, Any]] = [
        ("Drafting", "Edited"),
        ("Drafting", "Exported"),
        ("Failed", "Ready"),
        ("Failed", "Edited"),
        ("Failed", "Exported"),
        ("Ready", "Drafting"),
        ("Edited", "Drafting"),
        ("Exported", "Drafting"),
    ]
    for current, target in invalid_transitions:
        with pytest.raises(DomainError) as exc_info:
            validate_pack_transition(current, target)
        assert exc_info.value.code == "INVALID_PACK_TRANSITION"
        assert exc_info.value.status_code == 409

    # SEC-007: All 10 LaTeX special characters must be escaped to prevent TeX injection
    dangerous = r"100% & $50 #1 _tag {braces} ~home ^pow \input{/etc/passwd}"
    escaped = escape_latex(dangerous)
    assert r"\%" in escaped
    assert r"\&" in escaped
    assert r"\$" in escaped
    assert r"\#" in escaped
    assert r"\_" in escaped
    assert r"\{" in escaped
    assert r"\}" in escaped
    assert r"\textasciitilde{}" in escaped
    assert r"\textasciicircum{}" in escaped
    assert r"\textbackslash{}" in escaped


# ---------------------------------------------------------------------------
# SEC-002: Structured Logs Never Contain Resume Text or API Keys
# ---------------------------------------------------------------------------


async def test_SEC002_no_resume_text_or_api_keys_in_logs(tmp_path: Path) -> None:
    log_stream = io.StringIO()
    configure_logging("pack-service-test", stream=log_stream)
    logger = get_logger("services.pack.test")

    secret_key = "sk-live-secret-api-key-do-not-log"
    secret_resume = "Confidential Master Resume: Led 6-engineer UPI squad at Flipkart."
    secret_cover = "Dear Hiring Manager, confidential cover letter body here."

    logger.info(
        "pack_generation_started",
        api_key=secret_key,
        token="bearer-secret-token",
        resume_text=secret_resume,
        cover_letter_text=secret_cover,
        job_listing_id="01950000-0000-7000-8000-000000000501",
    )

    fake_llm = DeterministicFakeLLM(model="fake-model")
    job = _job_snapshot()
    service, _repo, engine, storage = await _make_pack_service(
        tmp_path / "sec_logs",
        llm_provider=fake_llm,
        jobs={job.id: job},
        provider_name="fake",
    )
    try:
        pack = await service.generate_pack(
            job_listing_id=job.id,
            idempotency_key="shared-idem-key",
        )
        assert isinstance(pack, ApplicationPack)

        regen = await service.regenerate_pack(
            pack.id,
            guidance="Emphasize Python systems work",
            idempotency_key="shared-idem-key",
        )
        assert regen.version_num == 2
        assert regen.id != pack.id
    finally:
        storage.cleanup()
        await engine.dispose()

    logged_output = log_stream.getvalue()
    assert secret_key not in logged_output
    assert "bearer-secret-token" not in logged_output
    assert secret_resume not in logged_output
    assert secret_cover not in logged_output
    assert "Led a 6-engineer checkout reliability squad" not in logged_output
    assert "[REDACTED]" in logged_output
