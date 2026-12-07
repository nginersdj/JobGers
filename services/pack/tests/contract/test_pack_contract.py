"""Contract tests for SVC-003 API-007..008 OpenAPI, /metrics, and PackFake."""

from __future__ import annotations

import re
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
import yaml
from fastapi import FastAPI
from jobgers_shared.core_ports import FrozenClock, LocalFsStorage
from jobgers_shared.errors import DomainError
from jobgers_shared.ids import new_uuid7

from contracts.fakes.pack_fake import InMemoryPackClient, PackFake
from contracts.fakes.profile_fake import (
    create_seeded_master_profile,
    create_seeded_resume_bullets,
)
from services.pack.adapters.db.models import Base
from services.pack.adapters.db.repository import (
    SqlAlchemyPackRepository,
    create_sqlite_engine,
)
from services.pack.adapters.llm.fake_llm import DeterministicFakeLLM
from services.pack.api.main import create_app
from services.pack.application.config import PackSettings
from services.pack.domain.entities import (
    ApplicationPack,
    JobListingSnapshot,
    MasterBullet,
    MasterProfileSnapshot,
)
from services.pack.ports.document_renderer import DocumentRenderer, FakePdfRenderer
from services.pack.ports.llm_provider import (
    LLMProvider,
    ProviderCapabilities,
    StructuredResult,
)

REPO_ROOT = Path(__file__).resolve().parents[4]
OPENAPI_PATH = REPO_ROOT / "contracts" / "openapi" / "svc-003-pack.yaml"
SESSION_SECRET = "contract-test-session-secret-ph07"
FROZEN_NOW = datetime(2026, 4, 3, 12, 0, 0, tzinfo=UTC)


def _load_openapi_spec() -> dict[str, Any]:
    with OPENAPI_PATH.open("r", encoding="utf-8") as fh:
        loaded = yaml.safe_load(fh)
    assert isinstance(loaded, dict)
    return cast(dict[str, Any], loaded)


def _normalize_path_params(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "{param}", path)


def _assert_uuid(value: Any) -> None:
    assert isinstance(value, str)
    uuid.UUID(value)


def _assert_iso_datetime(value: Any) -> None:
    assert isinstance(value, str)
    datetime.fromisoformat(value.replace("Z", "+00:00"))


def _assert_matches_schema(
    instance: Any,
    schema: dict[str, Any],
    components: dict[str, Any] | None = None,
) -> None:
    if "$ref" in schema:
        assert components is not None
        ref = str(schema["$ref"])
        name = ref.rsplit("/", 1)[-1]
        schemas = cast(dict[str, Any], components["schemas"])
        _assert_matches_schema(instance, cast(dict[str, Any], schemas[name]), components)
        return

    raw_type: Any = schema.get("type")
    if isinstance(raw_type, list):
        raw_types = [str(item) for item in cast(list[Any], raw_type)]
        if instance is None and "null" in raw_types:
            return
        non_null = [t for t in raw_types if t != "null"]
        assert len(non_null) == 1
        schema_type = non_null[0]
    else:
        schema_type = str(raw_type) if raw_type is not None else ""

    if schema_type == "object":
        assert isinstance(instance, dict)
        instance_dict = cast(dict[str, Any], instance)
        for req_key in cast(list[str], schema.get("required", [])):
            assert req_key in instance_dict, f"Missing required key {req_key}"
        props = cast(dict[str, dict[str, Any]], schema.get("properties", {}))
        for key, prop_schema in props.items():
            if key in instance_dict:
                _assert_matches_schema(instance_dict[key], prop_schema, components)
        return

    if schema_type == "array":
        assert isinstance(instance, list)
        item_schema = cast(dict[str, Any], schema.get("items", {}))
        for item in cast(list[Any], instance):
            _assert_matches_schema(item, item_schema, components)
        return

    if schema_type == "string":
        assert isinstance(instance, str)
        if "enum" in schema:
            assert instance in cast(list[str], schema["enum"])
        if schema.get("format") == "uuid":
            _assert_uuid(instance)
        elif schema.get("format") == "date-time":
            _assert_iso_datetime(instance)
        if "maxLength" in schema:
            assert len(instance) <= int(schema["maxLength"])
        return

    if schema_type == "integer":
        assert isinstance(instance, int) and not isinstance(instance, bool)
        if "minimum" in schema:
            assert instance >= int(schema["minimum"])
        return

    if schema_type == "number":
        assert isinstance(instance, (int, float)) and not isinstance(instance, bool)
        if "minimum" in schema:
            assert instance >= float(schema["minimum"])


def _assert_problem_details(
    response: httpx.Response,
    expected_code: str,
    spec: dict[str, Any],
) -> None:
    assert "application/problem+json" in response.headers.get("content-type", "")
    body = response.json()
    _assert_matches_schema(
        body,
        cast(dict[str, Any], spec["components"]["schemas"]["ProblemDetails"]),
        cast(dict[str, Any], spec["components"]),
    )
    assert body["status"] == response.status_code
    assert body["error_code"] == expected_code


class _StubProfileClient:
    def __init__(self) -> None:
        prof = create_seeded_master_profile()
        self._snapshot = MasterProfileSnapshot(
            id=prof.id,
            full_name=prof.full_name,
            email=prof.email,
            phone=prof.phone,
            target_titles=tuple(prof.target_titles),
            experience_level=prof.experience_level,
            bullets=tuple(
                MasterBullet(
                    id=b.id,
                    profile_id=b.profile_id,
                    section_type=b.section_type,
                    org_or_title=b.org_or_title,
                    date_range=b.date_range,
                    content_text=b.content_text,
                    skills_tags=tuple(b.skills_tags),
                    sort_order=b.sort_order,
                )
                for b in create_seeded_resume_bullets()
            ),
        )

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


class _ConfigurableLLMProvider(LLMProvider):
    def __init__(
        self,
        *,
        provider: str = "fake",
        model: str = "fake-deterministic-v1",
        always_fabricate: bool = False,
        raise_exc: Exception | None = None,
    ) -> None:
        self.provider_name = provider
        self._provider = provider
        self._model = model
        self._always_fabricate = always_fabricate
        self._raise_exc = raise_exc
        self._delegate = DeterministicFakeLLM(model=model)
        self._caps = ProviderCapabilities(
            max_context_tokens=128_000,
            supports_json_schema=True,
            cost_per_1k_input_usd=0.0 if provider in {"fake", "ollama"} else 0.001,
            cost_per_1k_output_usd=0.0 if provider in {"fake", "ollama"} else 0.002,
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
        if self._raise_exc is not None:
            raise self._raise_exc
        if self._always_fabricate:
            if task == "tailor_resume":
                return StructuredResult(
                    provider=self._provider,
                    model=model_override or self._model,
                    data={
                        "tailored_bullets": [
                            {
                                "source_bullet_id": "01950000-0000-7000-8000-999999999999",
                                "tailored_text": "Fabricated keynote public speaking claim.",
                            }
                        ],
                        "recommended_skills": ["public speaking"],
                    },
                    cost_usd=0.0,
                )
            if task == "draft_cover_letter":
                return StructuredResult(
                    provider=self._provider,
                    model=model_override or self._model,
                    data={
                        "cover_letter_text": "Fabricated public speaking cover letter.",
                        "cited_bullet_ids": ["01950000-0000-7000-8000-999999999999"],
                    },
                    cost_usd=0.0,
                )
        return await self._delegate.generate_structured(
            task=task,
            schema=schema,
            input_data=input_data,
            model_override=model_override,
        )


def _build_contract_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    jobs: dict[str, JobListingSnapshot],
    llm_provider: LLMProvider | None = None,
    document_renderer: DocumentRenderer | None = None,
    repository: SqlAlchemyPackRepository | None = None,
    ai_provider: str = "fake",
    ai_monthly_budget_usd: float = 10.0,
) -> FastAPI:
    db_path = tmp_path / "contract_pack.db"
    blob_dir = tmp_path / "blobs"
    monkeypatch.setenv("PACK_DB_PATH", str(db_path))
    monkeypatch.setenv("PACK_BLOB_DIR", str(blob_dir))
    monkeypatch.setenv("AI_PROVIDER", ai_provider)
    monkeypatch.setenv("AI_MODEL", "fake-deterministic-v1")
    monkeypatch.setenv("AI_MONTHLY_BUDGET_USD", str(ai_monthly_budget_usd))
    monkeypatch.setenv("JOBGERS_SESSION_SECRET", SESSION_SECRET)

    settings = PackSettings()
    return create_app(
        settings,
        clock=FrozenClock(FROZEN_NOW),
        repository=repository,
        profile_client=_StubProfileClient(),
        discovery_client=_StubDiscoveryClient(jobs),
        llm_provider=llm_provider or DeterministicFakeLLM(model="fake-deterministic-v1"),
        document_renderer=document_renderer or FakePdfRenderer(),
        storage=LocalFsStorage(blob_dir),
        auto_create_tables=True,
    )


def _headers(
    *,
    session: str | None = SESSION_SECRET,
    idempotency_key: str | None = None,
) -> dict[str, str]:
    result: dict[str, str] = {"X-Correlation-ID": str(uuid.uuid4())}
    if session is not None:
        result["X-Jobgers-Session"] = session
    if idempotency_key is not None:
        result["Idempotency-Key"] = idempotency_key
    return result


# ---------------------------------------------------------------------------
# OpenAPI Alignment, Health, Metrics, Session Auth & Idempotency
# ---------------------------------------------------------------------------


def test_API007_API008_openapi_paths_and_methods_match_spec(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec = _load_openapi_spec()
    app = _build_contract_app(tmp_path, monkeypatch, jobs={})
    app_schema = app.openapi()

    spec_routes = {
        (_normalize_path_params(path), method.upper())
        for path, ops in cast(dict[str, dict[str, Any]], spec["paths"]).items()
        for method in ops
        if method.lower() in {"get", "post", "put", "patch", "delete"}
    }
    app_routes = {
        (_normalize_path_params(path), method.upper())
        for path, ops in cast(dict[str, dict[str, Any]], app_schema["paths"]).items()
        for method in ops
        if method.lower() in {"get", "post", "put", "patch", "delete"}
    }
    missing = spec_routes - app_routes
    assert not missing, f"Missing OpenAPI routes in FastAPI app: {missing}"


async def test_SEC001_health_metrics_and_session_enforcement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec = _load_openapi_spec()
    components = cast(dict[str, Any], spec["components"])
    health_schema = cast(dict[str, Any], components["schemas"]["HealthResponse"])

    job_id = new_uuid7()
    jobs = {
        job_id: JobListingSnapshot(
            id=job_id,
            company="Razorpay",
            title="Senior Backend Engineer",
            location_india="Bengaluru",
            job_url=f"https://boards.greenhouse.io/razorpay/jobs/{job_id}",
            description_text="Design scalable Python payment APIs.",
        )
    }
    app = _build_contract_app(tmp_path, monkeypatch, jobs=jobs)

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8003",
        ) as client,
    ):
        # /healthz & /readyz exempt from X-Jobgers-Session
        for probe in ("/healthz", "/readyz"):
            resp = await client.get(probe)
            assert resp.status_code == 200
            _assert_matches_schema(resp.json(), health_schema, components)

        # Missing or invalid X-Jobgers-Session -> 403 FORBIDDEN_SESSION
        dummy_id = new_uuid7()
        protected_calls: list[tuple[str, str, dict[str, Any] | None]] = [
            ("POST", "/v1/packs/generate", {"job_listing_id": job_id}),
            ("POST", f"/v1/packs/{dummy_id}/regenerate", {"guidance": "Focus on Python"}),
            ("GET", f"/v1/packs/{dummy_id}", None),
            (
                "PATCH",
                f"/v1/packs/{dummy_id}",
                {
                    "resume_tex_source": "tex",
                    "cover_letter_text": "cl",
                    "recommended_skills": ["python"],
                },
            ),
            ("POST", f"/v1/packs/{dummy_id}/revert", None),
            ("POST", f"/v1/packs/{dummy_id}/export/pdf", None),
        ]
        for method, path, json_body in protected_calls:
            no_hdr = await client.request(method, path, json=json_body)
            _assert_problem_details(no_hdr, "FORBIDDEN_SESSION", spec)

            bad_hdr = await client.request(
                method,
                path,
                headers=_headers(session="wrong-secret"),
                json=json_body,
            )
            _assert_problem_details(bad_hdr, "FORBIDDEN_SESSION", spec)

        # Idempotency-Key across generate & regenerate
        gen_1 = await client.post(
            "/v1/packs/generate",
            headers=_headers(idempotency_key="gen-idem-1"),
            json={"job_listing_id": job_id},
        )
        gen_2 = await client.post(
            "/v1/packs/generate",
            headers=_headers(idempotency_key="gen-idem-1"),
            json={"job_listing_id": job_id},
        )
        assert gen_1.status_code == 201
        assert gen_2.status_code == 201
        pack_schema = cast(dict[str, Any], components["schemas"]["ApplicationPack"])
        _assert_matches_schema(gen_1.json(), pack_schema, components)
        assert gen_1.json()["id"] == gen_2.json()["id"]
        assert gen_1.json()["version_num"] == gen_2.json()["version_num"] == 1
        pack_id = gen_1.json()["id"]

        reg_1 = await client.post(
            f"/v1/packs/{pack_id}/regenerate",
            headers=_headers(idempotency_key="regen-idem-1"),
            json={"guidance": "Highlight UPI reliability"},
        )
        reg_2 = await client.post(
            f"/v1/packs/{pack_id}/regenerate",
            headers=_headers(idempotency_key="regen-idem-1"),
            json={"guidance": "Highlight UPI reliability"},
        )
        assert reg_1.status_code == 201
        assert reg_2.status_code == 201
        _assert_matches_schema(reg_1.json(), pack_schema, components)
        assert reg_1.json()["version_num"] == reg_2.json()["version_num"] == 2

        # /metrics exposes MET-002 / MET-003 / token cost
        metrics_resp = await client.get("/metrics", headers=_headers())
        assert metrics_resp.status_code == 200
        metrics_text = metrics_resp.text
        assert "jobgers_pack_generation_duration_seconds" in metrics_text
        assert "jobgers_pack_truthfulness_checks_total" in metrics_text
        assert "jobgers_pack_llm_cost_usd_total" in metrics_text


async def test_API007_API008_error_codes_and_problem_details_shapes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec = _load_openapi_spec()
    empty_job_id = new_uuid7()
    valid_job_id = new_uuid7()
    jobs = {
        empty_job_id: JobListingSnapshot(
            id=empty_job_id,
            company="Razorpay",
            title="Engineer",
            location_india="Bengaluru",
            job_url=f"https://boards.greenhouse.io/razorpay/jobs/{empty_job_id}",
            description_text="",
        ),
        valid_job_id: JobListingSnapshot(
            id=valid_job_id,
            company="Razorpay",
            title="Senior Backend Engineer",
            location_india="Bengaluru",
            job_url=f"https://boards.greenhouse.io/razorpay/jobs/{valid_job_id}",
            description_text="Build Python APIs.",
        ),
    }

    # 1. 422 JD_UNREADABLE, 404 PACK_NOT_FOUND, 409 NO_PRIOR_VERSION, 409 INVALID_PACK_TRANSITION
    draft_engine = create_sqlite_engine(tmp_path / "ok" / "contract_pack.db")
    async with draft_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    draft_repo = SqlAlchemyPackRepository(draft_engine)
    draft_pack_id = new_uuid7()
    await draft_repo.save_pack(
        ApplicationPack(
            id=draft_pack_id,
            job_listing_id=new_uuid7(),
            version_num=1,
            status="Drafting",
            selected_bullet_ids=(),
            resume_tex_source="",
            cover_letter_text="",
            recommended_skills=(),
            guidance_prompt=None,
            pdf_blob_path=None,
            llm_provider_used="fake:deterministic",
            token_cost_usd=0.0,
            created_at=FROZEN_NOW,
        )
    )

    app_ok = _build_contract_app(
        tmp_path / "ok",
        monkeypatch,
        jobs=jobs,
        repository=draft_repo,
    )
    async with (
        app_ok.router.lifespan_context(app_ok),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app_ok),
            base_url="http://127.0.0.1:8003",
        ) as client,
    ):
        jd_err = await client.post(
            "/v1/packs/generate",
            headers=_headers(),
            json={"job_listing_id": empty_job_id},
        )
        assert jd_err.status_code == 422
        _assert_problem_details(jd_err, "JD_UNREADABLE", spec)

        missing_id = new_uuid7()
        not_found = await client.get(f"/v1/packs/{missing_id}", headers=_headers())
        assert not_found.status_code == 404
        _assert_problem_details(not_found, "PACK_NOT_FOUND", spec)

        invalid_trans = await client.patch(
            f"/v1/packs/{draft_pack_id}",
            headers=_headers(),
            json={
                "resume_tex_source": "tex",
                "cover_letter_text": "cl",
                "recommended_skills": ["python"],
            },
        )
        assert invalid_trans.status_code == 409
        _assert_problem_details(invalid_trans, "INVALID_PACK_TRANSITION", spec)

        v1 = (
            await client.post(
                "/v1/packs/generate",
                headers=_headers(),
                json={"job_listing_id": valid_job_id},
            )
        ).json()
        no_prior = await client.post(f"/v1/packs/{v1['id']}/revert", headers=_headers())
        assert no_prior.status_code == 409
        _assert_problem_details(no_prior, "NO_PRIOR_VERSION", spec)
    await draft_engine.dispose()

    # 2. 422 TRUTHFULNESS_CHECK_FAILED
    app_truth = _build_contract_app(
        tmp_path / "truth",
        monkeypatch,
        jobs=jobs,
        llm_provider=_ConfigurableLLMProvider(always_fabricate=True),
    )
    async with (
        app_truth.router.lifespan_context(app_truth),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app_truth),
            base_url="http://127.0.0.1:8003",
        ) as client,
    ):
        truth_err = await client.post(
            "/v1/packs/generate",
            headers=_headers(),
            json={"job_listing_id": valid_job_id},
        )
        assert truth_err.status_code == 422
        _assert_problem_details(truth_err, "TRUTHFULNESS_CHECK_FAILED", spec)

    # 3. 429 BUDGET_CAP_REACHED (cloud provider with $0.00 monthly budget)
    app_cap = _build_contract_app(
        tmp_path / "cap",
        monkeypatch,
        jobs=jobs,
        llm_provider=_ConfigurableLLMProvider(provider="gemini"),
        ai_provider="gemini",
        ai_monthly_budget_usd=0.0,
    )
    async with (
        app_cap.router.lifespan_context(app_cap),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app_cap),
            base_url="http://127.0.0.1:8003",
        ) as client,
    ):
        cap_err = await client.post(
            "/v1/packs/generate",
            headers=_headers(),
            json={"job_listing_id": valid_job_id},
        )
        assert cap_err.status_code == 429
        _assert_problem_details(cap_err, "BUDGET_CAP_REACHED", spec)

    # 4. 503 LLM_UNAVAILABLE
    app_unavail = _build_contract_app(
        tmp_path / "unavail",
        monkeypatch,
        jobs=jobs,
        llm_provider=_ConfigurableLLMProvider(
            raise_exc=DomainError("LLM_UNAVAILABLE", "LLM timeout", status_code=503)
        ),
    )
    async with (
        app_unavail.router.lifespan_context(app_unavail),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app_unavail),
            base_url="http://127.0.0.1:8003",
        ) as client,
    ):
        unavail_err = await client.post(
            "/v1/packs/generate",
            headers=_headers(),
            json={"job_listing_id": valid_job_id},
        )
        assert unavail_err.status_code == 503
        _assert_problem_details(unavail_err, "LLM_UNAVAILABLE", spec)

    # 5. 500 PDF_RENDER_FAILED
    app_pdf_err = _build_contract_app(
        tmp_path / "pdf_err",
        monkeypatch,
        jobs=jobs,
        document_renderer=FakePdfRenderer(fail_pdf=True),
    )
    async with (
        app_pdf_err.router.lifespan_context(app_pdf_err),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app_pdf_err),
            base_url="http://127.0.0.1:8003",
        ) as client,
    ):
        v1 = (
            await client.post(
                "/v1/packs/generate",
                headers=_headers(),
                json={"job_listing_id": valid_job_id},
            )
        ).json()
        pdf_err = await client.post(f"/v1/packs/{v1['id']}/export/pdf", headers=_headers())
        assert pdf_err.status_code == 500
        _assert_problem_details(pdf_err, "PDF_RENDER_FAILED", spec)


# ---------------------------------------------------------------------------
# PackFake / InMemoryPackClient Contract Parity
# ---------------------------------------------------------------------------


def test_API007_API008_pack_fake_matches_openapi_and_br001() -> None:
    assert InMemoryPackClient is PackFake

    spec = _load_openapi_spec()
    components = cast(dict[str, Any], spec["components"])
    pack_schema = cast(dict[str, Any], components["schemas"]["ApplicationPack"])

    fake = InMemoryPackClient()
    bullets = create_seeded_resume_bullets()
    valid_ids = [b.id for b in bullets]
    valid_skills = {tag for b in bullets for tag in b.skills_tags}
    job_id = new_uuid7()

    with pytest.raises(DomainError) as jd_exc:
        fake.generate_pack(job_listing_id=job_id, manual_jd_text="   ")
    assert jd_exc.value.code == "JD_UNREADABLE"
    assert jd_exc.value.status_code == 422

    with pytest.raises(DomainError) as truth_exc:
        fake.generate_pack(
            job_listing_id=job_id,
            manual_jd_text="Seeking leader with public speaking.",
            selected_bullet_ids=["01950000-0000-7000-8000-999999999999"],
            valid_bullet_ids=valid_ids,
        )
    assert truth_exc.value.code == "TRUTHFULNESS_CHECK_FAILED"
    assert truth_exc.value.status_code == 422

    with pytest.raises(DomainError) as skill_exc:
        fake.generate_pack(
            job_listing_id=job_id,
            manual_jd_text="Seeking leader with public speaking.",
            selected_bullet_ids=[bullets[0].id],
            valid_bullet_ids=valid_ids,
            recommended_skills=["public speaking"],
            valid_skills=valid_skills,
        )
    assert skill_exc.value.code == "TRUTHFULNESS_CHECK_FAILED"
    assert skill_exc.value.status_code == 422

    v1 = fake.generate_pack(
        job_listing_id=job_id,
        manual_jd_text="Lead Python engineering teams.",
        selected_bullet_ids=[bullets[0].id],
        valid_bullet_ids=valid_ids,
        recommended_skills=["python", "leadership"],
        valid_skills=valid_skills,
        idempotency_key="fake-gen-1",
    )
    _assert_matches_schema(v1.model_dump(mode="json"), pack_schema, components)
    assert v1.version_num == 1
    assert v1.status == "Ready"

    v1_dup = fake.generate_pack(
        job_listing_id=job_id,
        manual_jd_text="Lead Python engineering teams.",
        idempotency_key="fake-gen-1",
    )
    assert v1_dup.id == v1.id

    with pytest.raises(DomainError) as no_prior_exc:
        fake.revert_pack(v1.id)
    assert no_prior_exc.value.code == "NO_PRIOR_VERSION"
    assert no_prior_exc.value.status_code == 409

    v2 = fake.regenerate_pack(v1.id, guidance="Focus on distributed systems")
    _assert_matches_schema(v2.model_dump(mode="json"), pack_schema, components)
    assert v2.version_num == 2
    assert v2.status == "Edited"

    v3 = fake.update_pack(v1.id, cover_letter_text="Edited v3 cover letter.")
    _assert_matches_schema(v3.model_dump(mode="json"), pack_schema, components)
    assert v3.version_num == 3

    reverted = fake.revert_pack(v1.id)
    assert reverted.version_num == 2

    pdf_bytes = fake.export_pdf(v1.id)
    assert pdf_bytes.startswith(b"%PDF-")
    assert fake.get_pack(v1.id).status == "Exported"

    with pytest.raises(DomainError) as pdf_fail_exc:
        fake.export_pdf(v1.id, simulate_render_failure=True)
    assert pdf_fail_exc.value.code == "PDF_RENDER_FAILED"
    assert pdf_fail_exc.value.status_code == 500

    fake.clear_data()
    with pytest.raises(DomainError) as cleared_exc:
        fake.get_pack(v1.id)
    assert cleared_exc.value.code == "PACK_NOT_FOUND"
    assert cleared_exc.value.status_code == 404
