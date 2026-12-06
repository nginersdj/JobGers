"""Contract tests for SVC-002 API-004..006 OpenAPI, EVT-001/002/006/007, and DiscoveryFake."""

from __future__ import annotations

import json
import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlparse

import httpx
import pytest
import yaml
from fastapi import FastAPI
from jobgers_shared.core_ports import FrozenClock
from jobgers_shared.errors import DomainError
from jobgers_shared.ids import new_uuid7
from jobgers_shared.outbox import InMemoryEventBus

from contracts.fakes.discovery_fake import (
    DiscoveryFake,
    IncomingRawJob,
    InMemoryDiscoveryClient,
)
from contracts.fakes.profile_fake import ProfileFake
from services.discovery.adapters.sources import (
    ApifyLinkedInAdapter,
    ApifyNaukriAdapter,
    AshbyApiAdapter,
    CareerPageHtmlAdapter,
    GreenhouseApiAdapter,
    LeverApiAdapter,
)
from services.discovery.api.main import create_app
from services.discovery.application.config import DiscoverySettings
from services.discovery.application.use_cases import DiscoveryService
from services.discovery.domain.entities import (
    EVENT_FETCH_COMPLETED,
    EVENT_INTEGRATION_ISSUE,
    EVENT_JOB_APPROVED,
    JobSource,
    RawDiscoveredJob,
    SearchPreferences,
    SourceType,
)
from services.discovery.ports.job_source import (
    ALL_SOURCE_TYPES,
    JobSourceRegistry,
    RecordedFixtureJobSource,
    SourceFetchPermanentError,
)
from services.discovery.ports.profile_client import ProfileClient

REPO_ROOT = Path(__file__).resolve().parents[4]
OPENAPI_PATH = REPO_ROOT / "contracts" / "openapi" / "svc-002-discovery.yaml"
EVENTS_DIR = REPO_ROOT / "contracts" / "events"
SESSION_SECRET = "contract-test-session-secret-ph05"
FROZEN_NOW = datetime(2026, 3, 20, 12, 0, 0, tzinfo=UTC)


class _ProfileFakeAdapter(ProfileClient):
    """Contract isolation adapter wrapping SVC-001 ProfileFake."""

    def __init__(self, fake: ProfileFake | None = None) -> None:
        self._fake = fake or ProfileFake(seeded=True)

    async def get_preferences(self, correlation_id: str | None = None) -> SearchPreferences:
        del correlation_id
        prof = self._fake.get_profile().profile
        return SearchPreferences(
            target_titles=tuple(prof.target_titles),
            cities=tuple(prof.preferred_locations.cities),
            remote_india=prof.preferred_locations.remote_india,
            experience_level=prof.experience_level,
            min_salary_inr=prof.min_salary_inr,
            exclusions=tuple(prof.exclusions),
        )


class _PermanentFailCareerSource:
    """PORT-002 adapter raising SourceFetchPermanentError for career_page URLs ending in /404."""

    source_types: frozenset[SourceType] = ALL_SOURCE_TYPES

    def __init__(self) -> None:
        self._fallback = RecordedFixtureJobSource()

    async def search(
        self,
        source: JobSource,
        preferences: SearchPreferences,
    ) -> list[RawDiscoveredJob]:
        if source.source_url.endswith("/broken-404"):
            raise SourceFetchPermanentError("HTTP 404 Not Found")
        return await self._fallback.search(source, preferences)


def _load_openapi_spec() -> dict[str, Any]:
    with OPENAPI_PATH.open("r", encoding="utf-8") as fh:
        loaded = yaml.safe_load(fh)
    assert isinstance(loaded, dict)
    return cast(dict[str, Any], loaded)


def _load_event_schema(filename: str) -> dict[str, Any]:
    with (EVENTS_DIR / filename).open("r", encoding="utf-8") as fh:
        loaded = json.load(fh)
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
        if schema.get("additionalProperties") is False:
            extra_keys = set(instance_dict) - set(props)
            assert not extra_keys, f"Unexpected additionalProperties: {extra_keys}"
        for prop_name, prop_schema in props.items():
            if prop_name in instance_dict:
                _assert_matches_schema(instance_dict[prop_name], prop_schema, components)
    elif schema_type == "array":
        assert isinstance(instance, list)
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            typed_item_schema = cast(dict[str, Any], item_schema)
            for item in cast(list[Any], instance):
                _assert_matches_schema(item, typed_item_schema, components)
    elif schema_type == "string":
        assert isinstance(instance, str)
        if "enum" in schema:
            assert instance in cast(list[str], schema["enum"])
        fmt = schema.get("format")
        if fmt == "uuid":
            _assert_uuid(instance)
        elif fmt == "date-time":
            _assert_iso_datetime(instance)
        elif fmt == "uri":
            parsed = urlparse(instance)
            assert parsed.scheme in {"http", "https"} and bool(parsed.netloc)
        if "minLength" in schema:
            assert len(instance) >= int(schema["minLength"])
        if "maxLength" in schema:
            assert len(instance) <= int(schema["maxLength"])
    elif schema_type == "integer":
        assert isinstance(instance, int) and not isinstance(instance, bool)
        if "minimum" in schema:
            assert instance >= int(schema["minimum"])
    elif schema_type == "boolean":
        assert isinstance(instance, bool)


def _create_contract_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    source_registry: JobSourceRegistry | None = None,
    event_bus: InMemoryEventBus | None = None,
) -> tuple[FastAPI, InMemoryEventBus]:
    monkeypatch.setenv("DISCOVERY_DB_PATH", str(tmp_path / "contract_discovery.db"))
    monkeypatch.setenv("DISCOVERY_SOURCE_MAX_RETRIES", "0")
    monkeypatch.setenv("JOBGERS_SESSION_SECRET", SESSION_SECRET)
    monkeypatch.setenv("JOBGERS_LOG_LEVEL", "INFO")
    settings = DiscoverySettings()
    bus = event_bus or InMemoryEventBus()
    registry = source_registry or JobSourceRegistry()
    if not registry.supported_types():
        registry.register(RecordedFixtureJobSource())
    app = create_app(
        settings,
        clock=FrozenClock(FROZEN_NOW),
        profile_client=_ProfileFakeAdapter(),
        source_registry=registry,
        event_bus=bus,
    )
    return app, bus


def test_openapi_paths_methods_and_query_params_match_contract(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """OpenAPI: FastAPI routes cover every path, method, and query parameter in svc-002."""
    spec = _load_openapi_spec()
    app, _bus = _create_contract_app(tmp_path, monkeypatch)
    live_openapi = app.openapi()

    spec_paths = cast(dict[str, dict[str, Any]], spec["paths"])
    live_paths_normalized = {
        _normalize_path_params(path): methods
        for path, methods in cast(dict[str, dict[str, Any]], live_openapi["paths"]).items()
    }
    for path, methods in spec_paths.items():
        norm_path = _normalize_path_params(path)
        assert norm_path in live_paths_normalized, f"Missing OpenAPI path: {path}"
        for method, op in methods.items():
            assert method in live_paths_normalized[norm_path], (
                f"Missing HTTP method {method.upper()} for {path}"
            )
            spec_query_params = {
                str(p["name"])
                for p in cast(list[dict[str, Any]], op.get("parameters", []))
                if p.get("in") == "query"
            }
            live_op = cast(dict[str, Any], live_paths_normalized[norm_path][method])
            live_query_params = {
                str(p["name"])
                for p in cast(list[dict[str, Any]], live_op.get("parameters", []))
                if p.get("in") == "query"
            }
            assert spec_query_params.issubset(live_query_params), (
                f"Missing query params for {method.upper()} {path}: "
                f"{spec_query_params - live_query_params}"
            )

    assert "/internal/events" in live_paths_normalized
    assert "post" in live_paths_normalized["/internal/events"]
    assert "/metrics" in live_paths_normalized
    assert "get" in live_paths_normalized["/metrics"]


async def test_API004_to_API006_security_schemas_and_outbox_events(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """API-004..006, SEC-001, EVT-001/002/006/007: Live HTTP & outbox schema parity."""
    spec = _load_openapi_spec()
    components = cast(dict[str, Any], spec["components"])
    schemas = cast(dict[str, dict[str, Any]], components["schemas"])

    registry = JobSourceRegistry()
    registry.register(_PermanentFailCareerSource())
    app, bus = _create_contract_app(tmp_path, monkeypatch, source_registry=registry)
    service = cast(DiscoveryService, app.state.discovery_service)

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8002",
        ) as client,
    ):
        # 1. /healthz and /readyz accessible without X-Jobgers-Session
        health = await client.get("/healthz")
        assert health.status_code == 200
        _assert_matches_schema(health.json(), schemas["HealthResponse"], components)
        _assert_uuid(health.headers["X-Correlation-ID"])

        ready = await client.get("/readyz")
        assert ready.status_code == 200
        _assert_matches_schema(ready.json(), schemas["HealthResponse"], components)

        # 2. SEC-001: 403 FORBIDDEN_SESSION on protected endpoints
        cid = new_uuid7()
        protected: list[tuple[str, str, dict[str, Any] | None]] = [
            ("GET", "/v1/sources", None),
            (
                "POST",
                "/v1/sources",
                {
                    "source_type": "greenhouse",
                    "company_name": "Razorpay",
                    "source_url": "https://boards.greenhouse.io/razorpay",
                },
            ),
            ("PATCH", f"/v1/sources/{new_uuid7()}", {"status": "Paused"}),
            ("DELETE", f"/v1/sources/{new_uuid7()}", None),
            ("POST", "/v1/discovery/fetch", {}),
            ("GET", f"/v1/discovery/runs/{new_uuid7()}", None),
            ("GET", "/v1/jobs", None),
            ("PATCH", f"/v1/jobs/{new_uuid7()}/status", {"status": "Approved"}),
            (
                "POST",
                "/internal/events",
                {
                    "event_id": new_uuid7(),
                    "correlation_id": cid,
                    "requested_at": "2026-03-20T12:00:00Z",
                },
            ),
            ("GET", "/metrics", None),
        ]
        for method, path, body in protected:
            missing = await client.request(
                method,
                path,
                headers={"X-Correlation-ID": cid},
                json=body,
            )
            assert missing.status_code == 403, f"Expected 403 for {method} {path}"
            assert missing.headers["content-type"].startswith("application/problem+json")
            assert missing.headers["X-Correlation-ID"] == cid
            assert missing.json()["error_code"] == "FORBIDDEN_SESSION"
            _assert_matches_schema(missing.json(), schemas["ProblemDetails"], components)

            wrong = await client.request(
                method,
                path,
                headers={"X-Jobgers-Session": "wrong-secret", "X-Correlation-ID": cid},
                json=body,
            )
            assert wrong.status_code == 403
            assert wrong.json()["error_code"] == "FORBIDDEN_SESSION"

        auth_headers = {"X-Jobgers-Session": SESSION_SECRET, "X-Correlation-ID": cid}

        # 3. API-004 CRUD & error responses validated against OpenAPI schemas
        bad_url = await client.post(
            "/v1/sources",
            headers=auth_headers,
            json={
                "source_type": "career_page",
                "company_name": "BadScheme",
                "source_url": "ftp://careers.example.in/jobs",
            },
        )
        assert bad_url.status_code == 422
        assert bad_url.json()["error_code"] == "UNREACHABLE_SOURCE_URL"
        _assert_matches_schema(bad_url.json(), schemas["ProblemDetails"], components)

        s_ok = await client.post(
            "/v1/sources",
            headers=auth_headers,
            json={
                "source_type": "greenhouse",
                "company_name": "Razorpay",
                "source_url": "https://boards.greenhouse.io/razorpay",
            },
        )
        assert s_ok.status_code == 201
        _assert_matches_schema(s_ok.json(), schemas["JobSource"], components)
        ok_id = s_ok.json()["id"]

        s_fail = await client.post(
            "/v1/sources",
            headers=auth_headers,
            json={
                "source_type": "career_page",
                "company_name": "BrokenPage",
                "source_url": "https://careers.broken.in/broken-404",
            },
        )
        assert s_fail.status_code == 201
        _assert_matches_schema(s_fail.json(), schemas["JobSource"], components)
        fail_id = s_fail.json()["id"]

        src_list = await client.get("/v1/sources", headers=auth_headers)
        assert src_list.status_code == 200
        _assert_matches_schema(src_list.json(), schemas["JobSourceListResponse"], components)

        src_patch = await client.patch(
            f"/v1/sources/{ok_id}",
            headers=auth_headers,
            json={"company_name": "Razorpay India"},
        )
        assert src_patch.status_code == 200
        _assert_matches_schema(src_patch.json(), schemas["JobSource"], components)

        src_404 = await client.patch(
            f"/v1/sources/{new_uuid7()}",
            headers=auth_headers,
            json={"status": "Paused"},
        )
        assert src_404.status_code == 404
        assert src_404.json()["error_code"] == "SOURCE_NOT_FOUND"
        _assert_matches_schema(src_404.json(), schemas["ProblemDetails"], components)

        # 4. API-005 manual fetch (triggers EVT-001 & permanent-fail EVT-006)
        fetch = await client.post("/v1/discovery/fetch", headers=auth_headers, json={})
        assert fetch.status_code == 202
        _assert_matches_schema(fetch.json(), schemas["FetchAcceptedResponse"], components)
        run_id = fetch.json()["run_id"]
        await service.await_active_run()

        run_status = await client.get(f"/v1/discovery/runs/{run_id}", headers=auth_headers)
        assert run_status.status_code == 200
        _assert_matches_schema(run_status.json(), schemas["DiscoveryRunStatus"], components)

        run_404 = await client.get(f"/v1/discovery/runs/{new_uuid7()}", headers=auth_headers)
        assert run_404.status_code == 404
        assert run_404.json()["error_code"] == "RUN_NOT_FOUND"
        _assert_matches_schema(run_404.json(), schemas["ProblemDetails"], components)

        # 5. API-006 list jobs & status transition (triggers EVT-002)
        jobs_resp = await client.get(
            "/v1/jobs",
            headers=auth_headers,
            params={"source": "greenhouse"},
        )
        assert jobs_resp.status_code == 200
        _assert_matches_schema(jobs_resp.json(), schemas["JobListResponse"], components)
        assert len(jobs_resp.json()["items"]) >= 1
        job_id = jobs_resp.json()["items"][0]["id"]

        approved = await client.patch(
            f"/v1/jobs/{job_id}/status",
            headers=auth_headers,
            json={"status": "Approved"},
        )
        assert approved.status_code == 200
        _assert_matches_schema(approved.json(), schemas["JobListing"], components)

        illegal_job = await client.patch(
            f"/v1/jobs/{job_id}/status",
            headers=auth_headers,
            json={"status": "Archived"},
        )
        assert illegal_job.status_code == 409
        assert illegal_job.json()["error_code"] == "INVALID_LISTING_TRANSITION"
        _assert_matches_schema(illegal_job.json(), schemas["ProblemDetails"], components)

        job_404 = await client.patch(
            f"/v1/jobs/{new_uuid7()}/status",
            headers=auth_headers,
            json={"status": "Approved"},
        )
        assert job_404.status_code == 404
        assert job_404.json()["error_code"] == "JOB_NOT_FOUND"
        _assert_matches_schema(job_404.json(), schemas["ProblemDetails"], components)

        # 6. Delete failing source & verify DeleteResponse schema
        deleted = await client.delete(f"/v1/sources/{fail_id}", headers=auth_headers)
        assert deleted.status_code == 200
        _assert_matches_schema(deleted.json(), schemas["DeleteResponse"], components)

        # 7. Validate emitted EVT-001, EVT-002, EVT-006 payloads against JSON Schema Draft 2020-12
        evt001_schema = _load_event_schema("evt-001-fetch-completed.schema.json")
        evt002_schema = _load_event_schema("evt-002-job-approved.schema.json")
        evt006_schema = _load_event_schema("evt-006-integration-issue.schema.json")
        evt007_schema = _load_event_schema("evt-007-data-clear-requested.schema.json")

        published_by_type = {evt.event_type: evt for evt in bus.published}
        assert EVENT_FETCH_COMPLETED in published_by_type
        assert EVENT_JOB_APPROVED in published_by_type
        assert EVENT_INTEGRATION_ISSUE in published_by_type

        _assert_matches_schema(published_by_type[EVENT_FETCH_COMPLETED].payload, evt001_schema)
        _assert_matches_schema(published_by_type[EVENT_JOB_APPROVED].payload, evt002_schema)
        _assert_matches_schema(published_by_type[EVENT_INTEGRATION_ISSUE].payload, evt006_schema)

        # 8. EVT-007 additive v1 compatibility on /internal/events + /metrics MET-001
        evt007_payload = {
            "event_id": new_uuid7(),
            "correlation_id": cid,
            "requested_at": "2026-03-20T12:05:00Z",
            "extra_future_field": "v1.next-compatible",
        }
        _assert_matches_schema(evt007_payload, evt007_schema)
        wipe_resp = await client.post("/internal/events", headers=auth_headers, json=evt007_payload)
        assert wipe_resp.status_code == 200
        assert wipe_resp.json()["status"] == "wiped"

        metrics_resp = await client.get("/metrics", headers=auth_headers)
        assert metrics_resp.status_code == 200
        assert "jobgers_discovery_unique_jobs_total" in metrics_resp.text


def test_discovery_fake_and_in_memory_client_contract_parity() -> None:
    """DiscoveryFake / InMemoryDiscoveryClient matches API-004..006, BR-002, BR-005, EC-002."""
    assert InMemoryDiscoveryClient is DiscoveryFake

    spec = _load_openapi_spec()
    components = cast(dict[str, Any], spec["components"])
    schemas = cast(dict[str, dict[str, Any]], components["schemas"])

    fake = InMemoryDiscoveryClient()

    # Empty active sources -> 422 NO_ACTIVE_SOURCES
    with pytest.raises(DomainError) as no_src_err:
        fake.trigger_fetch()
    assert no_src_err.value.code == "NO_ACTIVE_SOURCES"
    assert no_src_err.value.status_code == 422

    # API-004 create sources (with Idempotency-Key + 409 DUPLICATE_SOURCE_URL + 422 URL validation)
    li_src = fake.create_source(
        source_type="apify_linkedin",
        company_name="LinkedIn India",
        source_url="https://www.linkedin.com/jobs/search/?location=India",
        idempotency_key="fake-idem-1",
    )
    li_replay = fake.create_source(
        source_type="apify_linkedin",
        company_name="LinkedIn India",
        source_url="https://www.linkedin.com/jobs/search/?location=India",
        idempotency_key="fake-idem-1",
    )
    assert li_replay.id == li_src.id

    gh_src = fake.create_source(
        source_type="greenhouse",
        company_name="Razorpay",
        source_url="https://boards.greenhouse.io/razorpay",
    )
    _assert_matches_schema(gh_src.model_dump(mode="json"), schemas["JobSource"], components)
    _assert_matches_schema(
        fake.list_sources_paginated(limit=10).model_dump(mode="json"),
        schemas["JobSourceListResponse"],
        components,
    )

    # BR-002 & EC-002: Dec 3 Razorpay Senior Engineer Bengaluru (LinkedIn & Greenhouse) -> ATS
    dec_3 = datetime(2025, 12, 3, 10, 0, 0, tzinfo=UTC)
    li_job = IncomingRawJob(
        source_id=li_src.id,
        source_type="apify_linkedin",
        title="Senior Engineer",
        company="Razorpay Pvt. Ltd.",
        location_india="Bangalore",
        job_url="https://www.linkedin.com/jobs/view/777/?utm_source=feed&trk=123",
        description_text="Short LinkedIn snippet",
    )
    gh_job = IncomingRawJob(
        source_id=gh_src.id,
        source_type="greenhouse",
        title="Senior Engineer",
        company="Razorpay India",
        location_india="Bengaluru",
        job_url="https://boards.greenhouse.io/razorpay/jobs/777",
        description_text="Full Greenhouse JD",
    )

    run1 = fake.trigger_fetch(seed_jobs=[li_job, gh_job], now=dec_3)
    assert run1.new_unique_count == 1
    _assert_matches_schema(run1.model_dump(mode="json"), schemas["DiscoveryRunStatus"], components)

    listed_dec3 = fake.list_jobs(source="greenhouse", now=dec_3)
    assert len(listed_dec3.items) == 1
    assert listed_dec3.items[0].source_id == gh_src.id
    _assert_matches_schema(
        listed_dec3.model_dump(mode="json"), schemas["JobListResponse"], components
    )

    # Day 17 (Dec 20): hidden as duplicate
    dec_20 = dec_3 + timedelta(days=17)
    run2 = fake.trigger_fetch(seed_jobs=[li_job], now=dec_20)
    assert run2.new_unique_count == 0

    # Day 64 (Feb 5): re-allowed outside 60-day window
    feb_5 = dec_3 + timedelta(days=64)
    run3 = fake.trigger_fetch(seed_jobs=[gh_job], now=feb_5)
    assert run3.new_unique_count == 1

    # BR-005: 14-day auto-archive & restore
    fresh_fake = InMemoryDiscoveryClient()
    s1 = fresh_fake.create_source(
        source_type="greenhouse",
        company_name="Swiggy",
        source_url="https://boards.greenhouse.io/swiggy",
    )
    dec_1 = datetime(2025, 12, 1, 9, 0, 0, tzinfo=UTC)
    fresh_fake.trigger_fetch(
        seed_jobs=[
            IncomingRawJob(
                source_id=s1.id,
                source_type="greenhouse",
                title="Staff Engineer",
                company="Swiggy",
                location_india="Bengaluru",
                job_url="https://boards.greenhouse.io/swiggy/jobs/1",
            )
        ],
        now=dec_1,
    )
    assert fresh_fake.archive_stale_jobs(now=dec_1 + timedelta(days=13)) == 0
    dec_15 = dec_1 + timedelta(days=14)
    assert fresh_fake.archive_stale_jobs(now=dec_15) == 1
    archived_page = fresh_fake.list_jobs(status="Archived", now=dec_15)
    assert len(archived_page.items) == 1
    assert archived_page.items[0].age_days == 14
    restored = fresh_fake.update_job_status(archived_page.items[0].id, status="New", now=dec_15)
    assert restored.status == "New"
    assert restored.archived_at is None

    # EVT-007 clear_data wipes all state
    fresh_fake.clear_data()
    assert fresh_fake.list_sources_paginated().items == []
    assert fresh_fake.list_jobs().items == []


def test_PORT_002_create_app_wires_fake_and_live_source_registries(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Composition root selects RecordedFixtureJobSource (fake) or real adapters (live)."""
    monkeypatch.setenv("DISCOVERY_DB_PATH", str(tmp_path / "wiring_discovery.db"))
    monkeypatch.setenv("JOBGERS_SESSION_SECRET", SESSION_SECRET)

    monkeypatch.delenv("DISCOVERY_SOURCE_MODE", raising=False)
    fake_app = create_app(DiscoverySettings(), auto_create_tables=False)
    fake_registry = cast(JobSourceRegistry, fake_app.state.source_registry)
    assert fake_registry.supported_types() == ALL_SOURCE_TYPES
    assert isinstance(fake_registry.resolve("greenhouse"), RecordedFixtureJobSource)

    monkeypatch.setenv("DISCOVERY_SOURCE_MODE", "live")
    live_app = create_app(DiscoverySettings(), auto_create_tables=False)
    live_registry = cast(JobSourceRegistry, live_app.state.source_registry)
    assert live_registry.supported_types() == ALL_SOURCE_TYPES
    assert isinstance(live_registry.resolve("apify_linkedin"), ApifyLinkedInAdapter)
    assert isinstance(live_registry.resolve("apify_naukri"), ApifyNaukriAdapter)
    assert isinstance(live_registry.resolve("greenhouse"), GreenhouseApiAdapter)
    assert isinstance(live_registry.resolve("lever"), LeverApiAdapter)
    assert isinstance(live_registry.resolve("ashby"), AshbyApiAdapter)
    assert isinstance(live_registry.resolve("career_page"), CareerPageHtmlAdapter)
