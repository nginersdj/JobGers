"""Contract tests for SVC-004 API-009..010, EVT-003/005/007, isolation, and TrackerFake."""

from __future__ import annotations

import io
import json
import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import httpx
import openpyxl  # type: ignore[import-untyped]
import pytest
import yaml
from fastapi import FastAPI, Header, HTTPException, Request
from jobgers_shared.core_ports import FrozenClock
from jobgers_shared.errors import DomainError
from jobgers_shared.ids import new_uuid7
from jobgers_shared.outbox import InMemoryEventBus

from contracts.fakes.discovery_fake import DiscoveryFake, IncomingRawJob
from contracts.fakes.pack_fake import PackFake
from contracts.fakes.profile_fake import create_seeded_resume_bullets
from contracts.fakes.tracker_fake import InMemoryTrackerClient, TrackerFake
from services.tracker.adapters.http_clients import HttpDiscoveryClient, HttpPackClient
from services.tracker.application.config import TrackerSettings
from services.tracker.domain.entities import (
    EVENT_EMAIL_STATUS_DETECTED,
    EVENT_SILENT_FOLLOWUP_DUE,
    PackMetadataSnapshot,
)
from services.tracker.ports.external_clients import DiscoveryClient, PackClient

REPO_ROOT = Path(__file__).resolve().parents[4]
OPENAPI_PATH = REPO_ROOT / "contracts" / "openapi" / "svc-004-tracker.yaml"
EVENTS_DIR = REPO_ROOT / "contracts" / "events"
SESSION_SECRET = "contract-test-session-secret-ph09"
FROZEN_NOW = datetime(2026, 4, 20, 12, 0, 0, tzinfo=UTC)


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
        if "maximum" in schema:
            assert instance <= float(schema["maximum"])
        return

    if schema_type == "boolean":
        assert isinstance(instance, bool)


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


class _StubDiscoveryClient:
    def __init__(self) -> None:
        self.marked_job_ids: list[str] = []

    async def mark_job_applied(
        self,
        job_listing_id: str,
        correlation_id: str | None = None,
    ) -> None:
        del correlation_id
        self.marked_job_ids.append(job_listing_id)


class _StubPackClient:
    def __init__(self, packs: dict[str, PackMetadataSnapshot] | None = None) -> None:
        self.packs: dict[str, PackMetadataSnapshot] = dict(packs or {})

    async def get_pack_metadata(
        self,
        pack_id: str,
        correlation_id: str | None = None,
    ) -> PackMetadataSnapshot | None:
        del correlation_id
        return self.packs.get(pack_id)


def _headers(
    *, correlation_id: str | None = None, idempotency_key: str | None = None
) -> dict[str, str]:
    hdrs = {"X-Jobgers-Session": SESSION_SECRET}
    if correlation_id is not None:
        hdrs["X-Correlation-ID"] = correlation_id
    if idempotency_key is not None:
        hdrs["Idempotency-Key"] = idempotency_key
    return hdrs


def _build_contract_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    clock: FrozenClock | None = None,
    discovery_client: DiscoveryClient | None = None,
    pack_client: PackClient | None = None,
    event_bus: InMemoryEventBus | None = None,
) -> tuple[FastAPI, FrozenClock, InMemoryEventBus]:
    db_path = tmp_path / "contract_tracker.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("TRACKER_DB_PATH", str(db_path))
    monkeypatch.setenv("TRACKER_SILENT_DAYS", "14")
    monkeypatch.setenv("JOBGERS_SESSION_SECRET", SESSION_SECRET)
    monkeypatch.setenv("LOG_LEVEL", "INFO")

    from services.tracker.api.main import create_app

    resolved_clock = clock or FrozenClock(FROZEN_NOW)
    resolved_bus = event_bus or InMemoryEventBus()
    app = create_app(
        TrackerSettings(),
        clock=resolved_clock,
        discovery_client=discovery_client or _StubDiscoveryClient(),
        pack_client=pack_client or _StubPackClient(),
        event_bus=resolved_bus,
        auto_create_tables=True,
    )
    return app, resolved_clock, resolved_bus


# ---------------------------------------------------------------------------
# OpenAPI Parity & Query Parameter Contract
# ---------------------------------------------------------------------------


def test_API009_API010_openapi_paths_and_methods_match_spec(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """API-009, API-010: Live FastAPI OpenAPI matches contracts/openapi/svc-004-tracker.yaml."""
    spec = _load_openapi_spec()
    app, _clock, _bus = _build_contract_app(tmp_path, monkeypatch)
    live_openapi = app.openapi()

    spec_paths = cast(dict[str, dict[str, Any]], spec["paths"])
    live_paths_normalized: dict[str, dict[str, Any]] = {
        _normalize_path_params(path): methods
        for path, methods in cast(dict[str, dict[str, Any]], live_openapi["paths"]).items()
    }

    http_methods = {"get", "post", "put", "patch", "delete"}
    for path, path_item in spec_paths.items():
        norm = _normalize_path_params(path)
        assert norm in live_paths_normalized, f"Missing OpenAPI path {path}"
        for method in path_item:
            if method.lower() in http_methods:
                assert method.lower() in live_paths_normalized[norm], (
                    f"Missing method {method.upper()} on {path}"
                )

    # Verify query parameters on /v1/applications and /v1/applications/export
    list_params = {
        p["name"] for p in live_paths_normalized["/v1/applications"]["get"].get("parameters", [])
    }
    assert {"status", "q", "limit", "cursor"}.issubset(list_params)

    export_params = {
        p["name"]
        for p in live_paths_normalized["/v1/applications/export"]["get"].get("parameters", [])
    }
    assert {"format", "from_date", "to_date"}.issubset(export_params)

    assert "/metrics" in live_paths_normalized
    assert "get" in live_paths_normalized["/metrics"]
    assert "/internal/events" in live_paths_normalized
    assert "post" in live_paths_normalized["/internal/events"]


# ---------------------------------------------------------------------------
# SEC-001 Session Enforcement, /healthz, /readyz, /metrics (MET-004)
# ---------------------------------------------------------------------------


async def test_SEC001_health_metrics_and_session_enforcement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SEC-001, MET-004: Public health probes, 403 FORBIDDEN_SESSION, and Prometheus metrics."""
    spec = _load_openapi_spec()
    components = cast(dict[str, Any], spec["components"])
    schemas = cast(dict[str, dict[str, Any]], components["schemas"])
    app, _clock, _bus = _build_contract_app(tmp_path, monkeypatch)

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8004",
        ) as client,
    ):
        health = await client.get("/healthz")
        assert health.status_code == 200
        _assert_matches_schema(health.json(), schemas["HealthResponse"], components)
        _assert_uuid(health.headers["X-Correlation-ID"])

        ready = await client.get("/readyz")
        assert ready.status_code == 200
        _assert_matches_schema(ready.json(), schemas["HealthResponse"], components)

        cid = new_uuid7()
        protected: list[tuple[str, str, dict[str, Any] | None]] = [
            ("GET", "/v1/applications", None),
            ("POST", "/v1/applications", {"company": "Swiggy", "role_title": "Data Engineer"}),
            ("PATCH", f"/v1/applications/{new_uuid7()}", {"status": "Interview"}),
            ("DELETE", f"/v1/applications/{new_uuid7()}", None),
            ("GET", "/v1/applications/export?format=csv", None),
            ("GET", "/v1/insights", None),
            (
                "POST",
                "/internal/events",
                {
                    "event_id": new_uuid7(),
                    "correlation_id": cid,
                    "requested_at": "2026-04-20T12:00:00Z",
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
            assert missing.headers["X-Correlation-ID"] == cid
            _assert_problem_details(missing, "FORBIDDEN_SESSION", spec)

            wrong = await client.request(
                method,
                path,
                headers={"X-Jobgers-Session": "wrong-secret", "X-Correlation-ID": cid},
                json=body,
            )
            assert wrong.status_code == 403
            _assert_problem_details(wrong, "FORBIDDEN_SESSION", spec)

        metrics = await client.get("/metrics", headers=_headers(correlation_id=cid))
        assert metrics.status_code == 200
        metrics_text = metrics.text
        assert "jobgers_tracker_requests_total" in metrics_text
        assert "jobgers_tracker_applications_created_total" in metrics_text
        assert "jobgers_tracker_status_changes_total" in metrics_text
        assert "jobgers_tracker_exports_total" in metrics_text


# ---------------------------------------------------------------------------
# HTTP Schemas, Error Codes (200/201/400/404/409/422) & EVT-003/005/007
# ---------------------------------------------------------------------------


async def test_API009_API010_schemas_errors_and_events_match_contracts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """API-009..010, EVT-003/005/007: Status codes, OpenAPI DTOs, and JSON Schema Event parity."""
    spec = _load_openapi_spec()
    components = cast(dict[str, Any], spec["components"])
    schemas = cast(dict[str, dict[str, Any]], components["schemas"])
    evt003_schema = _load_event_schema("evt-003-email-status-detected.schema.json")
    evt005_schema = _load_event_schema("evt-005-silent-followup-due.schema.json")
    evt007_schema = _load_event_schema("evt-007-data-clear-requested.schema.json")

    clock = FrozenClock(FROZEN_NOW - timedelta(days=16))
    bus = InMemoryEventBus()
    app, _clock, _bus = _build_contract_app(
        tmp_path,
        monkeypatch,
        clock=clock,
        event_bus=bus,
    )
    cid = new_uuid7()
    hdrs = _headers(correlation_id=cid, idempotency_key="contract-create-1")

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8004",
        ) as client,
    ):
        # 422 VALIDATION_ERROR
        invalid_create = await client.post(
            "/v1/applications",
            headers=_headers(correlation_id=cid),
            json={"company": "", "role_title": "Engineer"},
        )
        assert invalid_create.status_code == 422
        _assert_problem_details(invalid_create, "VALIDATION_ERROR", spec)

        # 201 Created + schema check
        created_resp = await client.post(
            "/v1/applications",
            headers=hdrs,
            json={
                "company": "Swiggy",
                "role_title": "Data Engineer",
                "job_url": "https://careers.swiggy.com/de",
            },
        )
        assert created_resp.status_code == 201
        created = created_resp.json()
        _assert_matches_schema(created, schemas["TrackedApplication"], components)
        assert created["days_since_update"] == 0

        # Idempotent replay returns same id
        replay_resp = await client.post(
            "/v1/applications",
            headers=hdrs,
            json={"company": "Swiggy", "role_title": "Data Engineer"},
        )
        assert replay_resp.status_code == 201
        assert replay_resp.json()["id"] == created["id"]

        # Advance clock by 16 days so application is >=14 days silent
        clock.set(FROZEN_NOW)

        # GET /v1/applications -> 200 ApplicationListResponse
        list_resp = await client.get("/v1/applications", headers=_headers(correlation_id=cid))
        assert list_resp.status_code == 200
        _assert_matches_schema(list_resp.json(), schemas["ApplicationListResponse"], components)
        assert list_resp.json()["items"][0]["days_since_update"] == 16

        # GET /v1/insights -> 200 InsightsResponse + EVT-005 validated against JSON Schema
        insights_resp = await client.get("/v1/insights", headers=_headers(correlation_id=cid))
        assert insights_resp.status_code == 200
        _assert_matches_schema(insights_resp.json(), schemas["InsightsResponse"], components)
        assert len(insights_resp.json()["silent_applications"]) == 1

        evt005_events = [e for e in bus.published if e.event_type == EVENT_SILENT_FOLLOWUP_DUE]
        assert len(evt005_events) == 1
        _assert_matches_schema(evt005_events[0].payload, evt005_schema)

        # PATCH /v1/applications/{id} -> 200 forward, 409 regression, 404 unknown
        fwd_resp = await client.patch(
            f"/v1/applications/{created['id']}",
            headers=_headers(correlation_id=cid),
            json={"status": "Interview"},
        )
        assert fwd_resp.status_code == 200
        _assert_matches_schema(fwd_resp.json(), schemas["TrackedApplication"], components)

        regress_resp = await client.patch(
            f"/v1/applications/{created['id']}",
            headers=_headers(correlation_id=cid),
            json={"status": "UnderReview"},
        )
        assert regress_resp.status_code == 409
        _assert_problem_details(regress_resp, "INVALID_STATUS_TRANSITION", spec)

        missing_patch = await client.patch(
            f"/v1/applications/{new_uuid7()}",
            headers=_headers(correlation_id=cid),
            json={"status": "Interview"},
        )
        assert missing_patch.status_code == 404
        _assert_problem_details(missing_patch, "APPLICATION_NOT_FOUND", spec)

        # GET /v1/applications/export -> 200 xlsx/csv, 400 UNSUPPORTED_FORMAT
        bad_export = await client.get(
            "/v1/applications/export",
            headers=_headers(correlation_id=cid),
            params={"format": "json"},
        )
        assert bad_export.status_code == 400
        _assert_problem_details(bad_export, "UNSUPPORTED_FORMAT", spec)

        # EVT-003 additive v1 compatibility validated against evt-003 schema
        evt003_payload = {
            "event_id": new_uuid7(),
            "correlation_id": cid,
            "tracked_application_id": created["id"],
            "new_status": "Offer",
            "email_date": (FROZEN_NOW + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "subject": "Offer letter",
            "snippet": "Welcome aboard!",
            "manual": False,
            "future_additive_field": "v1.next",
        }
        _assert_matches_schema(evt003_payload, evt003_schema)
        evt003_resp = await client.post(
            "/internal/events",
            headers=_headers(correlation_id=cid),
            json={
                "event_id": evt003_payload["event_id"],
                "event_type": EVENT_EMAIL_STATUS_DETECTED,
                "correlation_id": cid,
                "occurred_at": FROZEN_NOW.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "payload": evt003_payload,
            },
        )
        assert evt003_resp.status_code == 200
        assert evt003_resp.json()["status"] == "processed"

        # DELETE /v1/applications/{id} -> 200 DeleteResponse, 404 on repeat
        del_resp = await client.delete(
            f"/v1/applications/{created['id']}",
            headers=_headers(correlation_id=cid),
        )
        assert del_resp.status_code == 200
        _assert_matches_schema(del_resp.json(), schemas["DeleteResponse"], components)

        del_404 = await client.delete(
            f"/v1/applications/{created['id']}",
            headers=_headers(correlation_id=cid),
        )
        assert del_404.status_code == 404
        _assert_problem_details(del_404, "APPLICATION_NOT_FOUND", spec)

        # EVT-007 additive v1 compatibility validated against evt-007 schema
        evt007_payload = {
            "event_id": new_uuid7(),
            "correlation_id": cid,
            "requested_at": FROZEN_NOW.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "extra_future_field": "v1.next-compatible",
        }
        _assert_matches_schema(evt007_payload, evt007_schema)
        wipe_resp = await client.post(
            "/internal/events",
            headers=_headers(correlation_id=cid),
            json=evt007_payload,
        )
        assert wipe_resp.status_code == 200
        assert wipe_resp.json()["status"] == "wiped"


# ---------------------------------------------------------------------------
# Isolation Proof via DiscoveryFake (API-006) & PackFake (API-008)
# ---------------------------------------------------------------------------


async def test_SVC004_isolation_with_discovery_pack_fakes_and_http_clients(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Tech PRD §17.3 Isolation Proof: SVC-004 runs with DiscoveryFake & PackFake over HTTP."""
    discovery_fake = DiscoveryFake()
    pack_fake = PackFake()

    src = discovery_fake.create_source(
        source_type="greenhouse",
        company_name="Swiggy",
        source_url="https://boards.greenhouse.io/swiggy",
    )
    discovery_fake.trigger_fetch(
        seed_jobs=[
            IncomingRawJob(
                source_id=src.id,
                source_type="greenhouse",
                company="Swiggy",
                title="Data Engineer",
                location_india="Bengaluru",
                job_url="https://boards.greenhouse.io/swiggy/jobs/de-101",
                description_text="Seeking Data Engineer with Python and SQL.",
            ),
            IncomingRawJob(
                source_id=src.id,
                source_type="greenhouse",
                company="Swiggy",
                title="ML Engineer",
                location_india="Bengaluru",
                job_url="https://boards.greenhouse.io/swiggy/jobs/ml-102",
                description_text="Unapproved ML role.",
            ),
        ]
    )
    listed_jobs = discovery_fake.list_jobs().items
    job = next(j for j in listed_jobs if j.title == "Data Engineer")
    unapproved_job = next(j for j in listed_jobs if j.title == "ML Engineer")
    discovery_fake.update_job_status(job.id, status="Approved")

    bullets = create_seeded_resume_bullets()
    pack = pack_fake.generate_pack(
        job_listing_id=job.id,
        manual_jd_text="Seeking Data Engineer with Python and SQL.",
        selected_bullet_ids=[bullets[0].id],
        valid_bullet_ids=[b.id for b in bullets],
        recommended_skills=["python", "sql"],
        valid_skills={tag for b in bullets for tag in b.skills_tags},
    )

    discovery_asgi = FastAPI()

    @discovery_asgi.patch("/v1/jobs/{job_id}/status")
    async def _fake_patch_job_status(
        job_id: str,
        request: Request,
        x_jobgers_session: str | None = Header(default=None),
    ) -> dict[str, Any]:
        if x_jobgers_session != SESSION_SECRET:
            raise HTTPException(status_code=403, detail="FORBIDDEN_SESSION")
        body = cast(dict[str, Any], await request.json())
        try:
            updated = discovery_fake.update_job_status(
                job_id,
                status=body["status"],
            )
        except DomainError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.code) from exc
        return updated.model_dump(mode="json")

    pack_asgi = FastAPI()

    @pack_asgi.get("/v1/packs/{pack_id}")
    async def _fake_get_pack(
        pack_id: str,
        x_jobgers_session: str | None = Header(default=None),
    ) -> dict[str, Any]:
        if x_jobgers_session != SESSION_SECRET:
            raise HTTPException(status_code=403, detail="FORBIDDEN_SESSION")
        try:
            found = pack_fake.get_pack(pack_id)
        except DomainError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.code) from exc
        return found.model_dump(mode="json")

    async with (
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=discovery_asgi),
            base_url="http://127.0.0.1:8002",
        ) as disc_http,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=pack_asgi),
            base_url="http://127.0.0.1:8003",
        ) as pack_http,
    ):
        disc_client = HttpDiscoveryClient(
            base_url="http://127.0.0.1:8002",
            session_secret=SESSION_SECRET,
            client=disc_http,
        )
        pack_client = HttpPackClient(
            base_url="http://127.0.0.1:8003",
            session_secret=SESSION_SECRET,
            client=pack_http,
        )

        app, _clock, _bus = _build_contract_app(
            tmp_path,
            monkeypatch,
            discovery_client=disc_client,
            pack_client=pack_client,
        )

        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://127.0.0.1:8004",
            ) as tracker_client,
        ):
            resp = await tracker_client.post(
                "/v1/applications",
                headers=_headers(correlation_id=new_uuid7()),
                json={
                    "job_listing_id": job.id,
                    "application_pack_id": pack.id,
                    "company": job.company,
                    "role_title": job.title,
                    "job_url": job.job_url,
                },
            )
            assert resp.status_code == 201
            created = resp.json()
            assert created["job_listing_id"] == job.id
            assert created["application_pack_id"] == pack.id
            assert "pack v1" in created["timeline"][0]["detail"]

            # Verify DiscoveryFake job listing transitioned Approved -> Applied
            applied_jobs = discovery_fake.list_jobs(status="Applied").items
            assert [j.id for j in applied_jobs] == [job.id]

            # Verify HttpDiscoveryClient error mapping (409 on New -> Applied, 404 on missing)
            with pytest.raises(DomainError) as exc_409:
                await disc_client.mark_job_applied(unapproved_job.id)
            assert exc_409.value.code == "INVALID_LISTING_TRANSITION"
            assert exc_409.value.status_code == 409

            with pytest.raises(DomainError) as exc_404:
                await disc_client.mark_job_applied(new_uuid7())
            assert exc_404.value.code == "JOB_NOT_FOUND"
            assert exc_404.value.status_code == 404

            # Verify HttpPackClient returns None on 404
            assert await pack_client.get_pack_metadata(new_uuid7()) is None


# ---------------------------------------------------------------------------
# TrackerFake / InMemoryTrackerClient Contract Parity
# ---------------------------------------------------------------------------


def test_API009_API010_tracker_fake_matches_openapi_and_sm004() -> None:
    """API-009, API-010, BR-004, SM-004: TrackerFake / InMemoryTrackerClient parity."""
    assert InMemoryTrackerClient is TrackerFake

    spec = _load_openapi_spec()
    components = cast(dict[str, Any], spec["components"])
    schemas = cast(dict[str, dict[str, Any]], components["schemas"])

    fake = InMemoryTrackerClient()
    t0 = FROZEN_NOW - timedelta(days=15)

    # BR-004: Swiggy two roles stored independently + Idempotency-Key
    de = fake.create_application(
        company="Swiggy",
        role_title="Data Engineer",
        applied_at=t0.strftime("%Y-%m-%dT%H:%M:%SZ"),
        notes="SQL + Spark",
        idempotency_key="fake-swiggy-de",
        now=t0,
    )
    de_dup = fake.create_application(
        company="Swiggy",
        role_title="Data Engineer",
        idempotency_key="fake-swiggy-de",
        now=FROZEN_NOW,
    )
    assert de_dup.id == de.id

    ae = fake.create_application(
        company="Swiggy",
        role_title="Analytics Engineer",
        applied_at=(FROZEN_NOW - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        now=FROZEN_NOW,
    )
    assert ae.id != de.id
    _assert_matches_schema(de.model_dump(mode="json"), schemas["TrackedApplication"], components)
    _assert_matches_schema(ae.model_dump(mode="json"), schemas["TrackedApplication"], components)

    # Search q + cursor pagination
    listed = fake.list_applications(q="Spark", now=FROZEN_NOW)
    _assert_matches_schema(
        listed.model_dump(mode="json"),
        schemas["ApplicationListResponse"],
        components,
    )
    assert [item.id for item in listed.items] == [de.id]

    # Insights <5 apps still includes 14-day silent Swiggy DE
    insights_under = fake.get_insights(now=FROZEN_NOW, silent_days=14)
    _assert_matches_schema(
        insights_under.model_dump(mode="json"),
        schemas["InsightsResponse"],
        components,
    )
    assert insights_under.min_threshold_met is False
    assert [s.id for s in insights_under.silent_applications] == [de.id]
    assert insights_under.silent_applications[0].days_since_update == 15

    # SM-004: forward update + out-of-order email protection + manual_override + 409
    ae_interview = fake.update_application(ae.id, status="Interview", now=FROZEN_NOW)
    assert ae_interview.status == "Interview"

    # Older email does not regress Interview -> UnderReview
    after_old_email = fake.apply_email_status_event(
        tracked_application_id=ae.id,
        new_status="UnderReview",
        email_date=(FROZEN_NOW - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        subject="Application received",
        snippet="Under review",
        event_id="evt-old-1",
        now=FROZEN_NOW,
    )
    assert after_old_email.status == "Interview"
    assert after_old_email.timeline[-1].event == "EmailNote"

    with pytest.raises(DomainError) as exc_409:
        fake.update_application(ae.id, status="UnderReview", now=FROZEN_NOW)
    assert exc_409.value.code == "INVALID_STATUS_TRANSITION"
    assert exc_409.value.status_code == 409

    ae_overridden = fake.update_application(
        ae.id,
        status="UnderReview",
        manual_override=True,
        now=FROZEN_NOW,
    )
    assert ae_overridden.status == "UnderReview"

    # Export XLSX + CSV + date filtering + 400 UNSUPPORTED_FORMAT
    xlsx_bytes = fake.export_applications(fmt="xlsx")
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    ws = wb.active
    assert ws is not None
    assert len(list(ws.iter_rows(values_only=True))) == 3

    filtered_csv = fake.export_applications(
        fmt="csv",
        from_date=(FROZEN_NOW - timedelta(days=5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
    assert "Analytics Engineer" in filtered_csv.decode("utf-8")
    assert "Data Engineer" not in filtered_csv.decode("utf-8")

    with pytest.raises(DomainError) as exc_400:
        fake.export_applications(fmt="pdf")
    assert exc_400.value.code == "UNSUPPORTED_FORMAT"
    assert exc_400.value.status_code == 400

    # Delete + 404 + clear_data
    fake.delete_application(de.id)
    with pytest.raises(DomainError) as exc_404:
        fake.get_application(de.id)
    assert exc_404.value.code == "APPLICATION_NOT_FOUND"
    assert exc_404.value.status_code == 404

    fake.clear_data()
    assert fake.list_applications().items == []
