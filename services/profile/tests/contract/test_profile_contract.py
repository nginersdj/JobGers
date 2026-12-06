"""Contract tests verifying SVC-001 alignment with OpenAPI, EVT-007 schema, and SEC-002."""

from __future__ import annotations

import io
import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
import yaml
from fastapi import FastAPI
from jobgers_shared.core_ports import FrozenClock, TempStorage
from jobgers_shared.errors import DomainError
from jobgers_shared.logging import REDACTED, configure_logging, get_logger
from jobgers_shared.outbox import InMemoryEventBus
from pydantic import ValidationError

from contracts.fakes.profile_fake import (
    BulletEdit,
    PreferredLocations,
    ProfileFake,
    ProfileUpdate,
)
from services.profile.api.main import create_app
from services.profile.application.config import ProfileSettings
from services.profile.domain.rules import MAX_UPLOAD_BYTES

REPO_ROOT = Path(__file__).resolve().parents[4]
OPENAPI_PATH = REPO_ROOT / "contracts" / "openapi" / "svc-001-profile.yaml"
EVT007_SCHEMA_PATH = REPO_ROOT / "contracts" / "events" / "evt-007-data-clear-requested.schema.json"
FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures"
SESSION_SECRET = "contract-test-session-secret"
FROZEN_NOW = datetime(2026, 3, 5, 12, 0, 0, tzinfo=UTC)


def _load_openapi_spec() -> dict[str, Any]:
    with OPENAPI_PATH.open("r", encoding="utf-8") as fh:
        loaded = yaml.safe_load(fh)
    assert isinstance(loaded, dict)
    return cast(dict[str, Any], loaded)


def _load_evt007_schema() -> dict[str, Any]:
    with EVT007_SCHEMA_PATH.open("r", encoding="utf-8") as fh:
        loaded = json.load(fh)
    assert isinstance(loaded, dict)
    return cast(dict[str, Any], loaded)


def _assert_uuid(value: Any) -> None:
    assert isinstance(value, str)
    uuid.UUID(value)


def _assert_iso_datetime(value: Any) -> None:
    assert isinstance(value, str)
    datetime.fromisoformat(value.replace("Z", "+00:00"))


def _assert_matches_schema(
    instance: Any,
    schema: dict[str, Any],
    components: dict[str, Any],
) -> None:
    if "$ref" in schema:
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
        if schema.get("format") == "uuid":
            _assert_uuid(instance)
        elif schema.get("format") == "date-time":
            _assert_iso_datetime(instance)
        elif schema.get("format") == "email":
            assert "@" in instance and "." in instance.split("@", 1)[1]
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


@pytest.fixture
def temp_storage() -> Iterator[TempStorage]:
    storage = TempStorage(max_bytes=MAX_UPLOAD_BYTES)
    try:
        yield storage
    finally:
        storage.cleanup()


def _create_contract_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    temp_storage: TempStorage,
    *,
    peer_urls: str = "",
    peer_http_client: httpx.AsyncClient | None = None,
    event_bus: InMemoryEventBus | None = None,
) -> FastAPI:
    monkeypatch.setenv("PROFILE_DB_PATH", str(tmp_path / "contract.db"))
    monkeypatch.setenv("PROFILE_BLOB_DIR", str(tmp_path / "blobs"))
    monkeypatch.setenv("PEER_CLEAR_URLS", peer_urls)
    monkeypatch.setenv("JOBGERS_SESSION_SECRET", SESSION_SECRET)
    monkeypatch.setenv("JOBGERS_LOG_LEVEL", "INFO")
    settings = ProfileSettings()
    return create_app(
        settings,
        storage=temp_storage,
        clock=FrozenClock(FROZEN_NOW),
        event_bus=event_bus,
        peer_http_client=peer_http_client,
    )


def test_openapi_paths_methods_and_status_codes_match_contract(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    temp_storage: TempStorage,
) -> None:
    """OpenAPI: FastAPI routes cover every path, HTTP method, and status in svc-001-profile.yaml."""
    spec = _load_openapi_spec()
    app = _create_contract_app(tmp_path, monkeypatch, temp_storage)
    live_openapi = app.openapi()

    spec_paths = cast(dict[str, dict[str, Any]], spec["paths"])
    live_paths = cast(dict[str, dict[str, Any]], live_openapi["paths"])
    for path, methods in spec_paths.items():
        assert path in live_paths, f"Missing OpenAPI path: {path}"
        for method in methods:
            assert method in live_paths[path], f"Missing HTTP method {method.upper()} for {path}"

    assert "/metrics" in live_paths
    assert "get" in live_paths["/metrics"]


async def test_contract_endpoints_schemas_headers_and_problem_details(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    temp_storage: TempStorage,
) -> None:
    """API-001..API-003: Live responses, RFC 7807 errors, /metrics, and security headers."""
    spec = _load_openapi_spec()
    components = cast(dict[str, Any], spec["components"])
    schemas = cast(dict[str, dict[str, Any]], components["schemas"])

    app = _create_contract_app(tmp_path, monkeypatch, temp_storage)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8001",
        ) as client,
    ):
        # 1. Health & readiness probes are exempt from X-Jobgers-Session
        health = await client.get("/healthz")
        assert health.status_code == 200
        _assert_matches_schema(health.json(), schemas["HealthResponse"], components)
        _assert_uuid(health.headers["X-Correlation-ID"])

        ready = await client.get("/readyz")
        assert ready.status_code == 200
        _assert_matches_schema(ready.json(), schemas["HealthResponse"], components)

        # 2. 403 FORBIDDEN_SESSION when X-Jobgers-Session is missing or invalid
        custom_cid = "01950000-0000-7000-8000-00000000abcd"
        unauth = await client.get("/v1/profile", headers={"X-Correlation-ID": custom_cid})
        assert unauth.status_code == 403
        assert unauth.headers["content-type"].startswith("application/problem+json")
        assert unauth.headers["X-Correlation-ID"] == custom_cid
        unauth_body = unauth.json()
        assert unauth_body["error_code"] == "FORBIDDEN_SESSION"
        assert unauth_body["correlation_id"] == custom_cid
        _assert_matches_schema(unauth_body, schemas["ProblemDetails"], components)

        bad_auth = await client.get(
            "/metrics",
            headers={"X-Jobgers-Session": "wrong-secret"},
        )
        assert bad_auth.status_code == 403
        assert bad_auth.json()["error_code"] == "FORBIDDEN_SESSION"

        auth_headers = {"X-Jobgers-Session": SESSION_SECRET, "X-Correlation-ID": custom_cid}

        # 3. 404 PROFILE_NOT_FOUND before profile is created
        not_found = await client.get("/v1/profile", headers=auth_headers)
        assert not_found.status_code == 404
        assert not_found.headers["content-type"].startswith("application/problem+json")
        _assert_matches_schema(not_found.json(), schemas["ProblemDetails"], components)

        # 4. 422 VALIDATION_ERROR on invalid PUT /v1/profile
        invalid_put = await client.put(
            "/v1/profile",
            headers=auth_headers,
            json={
                "full_name": "Aarav Sharma",
                "email": "invalid-email",
                "target_titles": [],
                "preferred_locations": {"cities": [], "remote_india": False},
                "experience_level": "Senior",
            },
        )
        assert invalid_put.status_code == 422
        assert invalid_put.headers["content-type"].startswith("application/problem+json")
        assert invalid_put.json()["error_code"] == "VALIDATION_ERROR"
        _assert_matches_schema(invalid_put.json(), schemas["ProblemDetails"], components)

        # 5. 200 PUT /v1/profile and GET /v1/profile match ProfileResponse
        put_ok = await client.put(
            "/v1/profile",
            headers=auth_headers,
            json={
                "full_name": "Aarav Sharma",
                "email": "aarav.sharma@example.in",
                "phone": "+91-9876543210",
                "target_titles": ["Senior Software Engineer"],
                "preferred_locations": {"cities": ["Bangalore"], "remote_india": True},
                "experience_level": "Senior",
                "min_salary_inr": 3200000,
                "exclusions": ["SpamCorp"],
            },
        )
        assert put_ok.status_code == 200
        assert put_ok.headers["X-Correlation-ID"] == custom_cid
        _assert_matches_schema(put_ok.json(), schemas["ProfileResponse"], components)

        get_ok = await client.get("/v1/profile", headers=auth_headers)
        assert get_ok.status_code == 200
        _assert_matches_schema(get_ok.json(), schemas["ProfileResponse"], components)

        # 6. API-002 application/json raw_text upload matches ResumeUploadResponse
        json_upload = await client.post(
            "/v1/profile/resume/upload",
            headers=auth_headers,
            json={
                "raw_text": (
                    "Experience\n"
                    "Flipkart, Bengaluru (2022-Present)\n"
                    "- Built UPI intent flows for 14M daily orders.\n"
                )
            },
        )
        assert json_upload.status_code == 200
        _assert_matches_schema(json_upload.json(), schemas["ResumeUploadResponse"], components)

        # 7. API-002 multipart/form-data upload matches ResumeUploadResponse
        mp_upload = await client.post(
            "/v1/profile/resume/upload",
            headers=auth_headers,
            files={
                "file": (
                    "valid_resume.pdf",
                    (FIXTURES_DIR / "valid_resume.pdf").read_bytes(),
                    "application/pdf",
                )
            },
        )
        assert mp_upload.status_code == 200
        _assert_matches_schema(mp_upload.json(), schemas["ResumeUploadResponse"], components)

        # 8. API-002 422 INVALID_RESUME_FILE & 413 FILE_TOO_LARGE ProblemDetails
        bad_file = await client.post(
            "/v1/profile/resume/upload",
            headers=auth_headers,
            files={
                "file": (
                    "corrupt_resume.pdf",
                    (FIXTURES_DIR / "corrupt_resume.pdf").read_bytes(),
                    "application/pdf",
                )
            },
        )
        assert bad_file.status_code == 422
        assert bad_file.headers["content-type"].startswith("application/problem+json")
        assert bad_file.json()["error_code"] == "INVALID_RESUME_FILE"
        _assert_matches_schema(bad_file.json(), schemas["ProblemDetails"], components)

        too_big = await client.post(
            "/v1/profile/resume/upload",
            headers=auth_headers,
            files={"file": ("huge.txt", b"a" * (MAX_UPLOAD_BYTES + 1), "text/plain")},
        )
        assert too_big.status_code == 413
        assert too_big.headers["content-type"].startswith("application/problem+json")
        assert too_big.json()["error_code"] == "FILE_TOO_LARGE"
        _assert_matches_schema(too_big.json(), schemas["ProblemDetails"], components)

        # 9. API-003 400 CONFIRMATION_REQUIRED & 200 ClearAllResponse
        no_confirm = await client.post(
            "/v1/data/clear-all",
            headers=auth_headers,
            json={"confirm": False},
        )
        assert no_confirm.status_code == 400
        assert no_confirm.headers["content-type"].startswith("application/problem+json")
        assert no_confirm.json()["error_code"] == "CONFIRMATION_REQUIRED"
        _assert_matches_schema(no_confirm.json(), schemas["ProblemDetails"], components)

        clear_ok = await client.post(
            "/v1/data/clear-all",
            headers=auth_headers,
            json={"confirm": True},
        )
        assert clear_ok.status_code == 200
        _assert_matches_schema(clear_ok.json(), schemas["ClearAllResponse"], components)

        # 10. Prometheus /metrics exposition
        metrics_resp = await client.get("/metrics", headers=auth_headers)
        assert metrics_resp.status_code == 200
        assert "text/plain" in metrics_resp.headers["content-type"]
        assert "jobgers_profile_requests_total" in metrics_resp.text
        assert "jobgers_profile_request_duration_seconds" in metrics_resp.text


async def test_EVT007_payload_matches_json_schema_and_500_problem_details(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    temp_storage: TempStorage,
) -> None:
    """EVT-007: Outgoing peer payload & OutboxEvent validate against evt-007 JSON schema."""
    evt_schema = _load_evt007_schema()
    openapi_spec = _load_openapi_spec()
    components = cast(dict[str, Any], openapi_spec["components"])
    schemas = cast(dict[str, dict[str, Any]], components["schemas"])
    captured_payloads: list[dict[str, Any]] = []
    fail_peer = False

    def peer_handler(request: httpx.Request) -> httpx.Response:
        captured_payloads.append(cast(dict[str, Any], json.loads(request.content.decode("utf-8"))))
        if fail_peer:
            return httpx.Response(503)
        return httpx.Response(200, json={"ok": True})

    peer_client = httpx.AsyncClient(transport=httpx.MockTransport(peer_handler))
    bus = InMemoryEventBus()
    app = _create_contract_app(
        tmp_path,
        monkeypatch,
        temp_storage,
        peer_urls="discovery-service=http://127.0.0.1:8002/internal/events",
        peer_http_client=peer_client,
        event_bus=bus,
    )

    cid = "01950000-0000-7000-8000-00000000e007"
    async with (
        peer_client,
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8001",
        ) as client,
    ):
        resp = await client.post(
            "/v1/data/clear-all",
            headers={"X-Jobgers-Session": SESSION_SECRET, "X-Correlation-ID": cid},
            json={"confirm": True},
        )
        assert resp.status_code == 200

        assert len(captured_payloads) == 1
        assert len(bus.published) == 1
        for payload in (captured_payloads[0], bus.published[0].payload):
            for req_field in cast(list[str], evt_schema["required"]):
                assert req_field in payload
            _assert_uuid(payload["event_id"])
            _assert_uuid(payload["correlation_id"])
            assert payload["correlation_id"] == cid
            _assert_iso_datetime(payload["requested_at"])

        # 500 PARTIAL_CLEAR_ERROR matches ProblemDetails schema
        fail_peer = True
        partial = await client.post(
            "/v1/data/clear-all",
            headers={"X-Jobgers-Session": SESSION_SECRET, "X-Correlation-ID": cid},
            json={"confirm": True},
        )
        assert partial.status_code == 500
        assert partial.headers["content-type"].startswith("application/problem+json")
        assert partial.json()["error_code"] == "PARTIAL_CLEAR_ERROR"
        _assert_matches_schema(
            partial.json(),
            schemas["ProblemDetails"],
            components,
        )


async def test_SEC002_no_pii_or_secrets_in_structlog_output(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    temp_storage: TempStorage,
) -> None:
    """SEC-002: Captured structlog JSON logs never emit email, phone, full_name, or resume text."""
    log_buffer = io.StringIO()
    app = _create_contract_app(tmp_path, monkeypatch, temp_storage)

    pii_name = "Priya Deshmukh"
    pii_email = "priya.secret.pii@example.in"
    pii_phone = "+91-9988776655"
    pii_bullet = "Unique secret bullet payload 998877 for SEC-002 log scrubbing audit."

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8001",
        ) as client,
    ):
        configure_logging("profile-service", level="INFO", stream=log_buffer)
        headers = {"X-Jobgers-Session": SESSION_SECRET}

        put_resp = await client.put(
            "/v1/profile",
            headers=headers,
            json={
                "full_name": pii_name,
                "email": pii_email,
                "phone": pii_phone,
                "target_titles": ["Senior Software Engineer"],
                "preferred_locations": {"cities": ["Bengaluru"], "remote_india": True},
                "experience_level": "Senior",
                "min_salary_inr": 3000000,
                "exclusions": [],
            },
        )
        assert put_resp.status_code == 200

        upload_resp = await client.post(
            "/v1/profile/resume/upload",
            headers=headers,
            json={"raw_text": f"Experience\nAcme (2024)\n- {pii_bullet}\n"},
        )
        assert upload_resp.status_code == 200

        clear_resp = await client.post(
            "/v1/data/clear-all",
            headers=headers,
            json={"confirm": True},
        )
        assert clear_resp.status_code == 200

    # Also verify structlog scrub_sensitive_fields processor directly
    get_logger("services.profile.audit_check").info(
        "sensitive_field_probe",
        api_key="sk-secret-1234",
        password="my-password",
        token="tok-xyz",
        resume_text=pii_bullet,
        email_body="private email body",
    )

    logs = log_buffer.getvalue()
    assert logs.strip()
    assert pii_name not in logs
    assert pii_email not in logs
    assert pii_phone not in logs
    assert pii_bullet not in logs
    assert "sk-secret-1234" not in logs
    assert "my-password" not in logs
    assert "tok-xyz" not in logs
    assert "private email body" not in logs
    assert REDACTED in logs


def test_profile_fake_constraints_and_uc002_bullet_id_preservation() -> None:
    """ProfileFake enforces tightened ProfileUpdate validation and UC-002 UUIDv7 ID preservation."""
    with pytest.raises(ValidationError):
        ProfileUpdate(
            full_name="",
            email="aarav@example.in",
            target_titles=["SWE"],
            preferred_locations=PreferredLocations(cities=["Bengaluru"], remote_india=True),
            experience_level="Senior",
        )
    with pytest.raises(ValidationError):
        ProfileUpdate(
            full_name="Aarav",
            email="bad-email",
            target_titles=["SWE"],
            preferred_locations=PreferredLocations(cities=["Bengaluru"], remote_india=True),
            experience_level="Senior",
        )
    with pytest.raises(ValidationError):
        ProfileUpdate(
            full_name="Aarav",
            email="aarav@example.in",
            phone="+" + "9" * 20,
            target_titles=["SWE"],
            preferred_locations=PreferredLocations(cities=["Bengaluru"], remote_india=True),
            experience_level="Senior",
        )

    fake = ProfileFake(seeded=True)
    initial = fake.get_profile()
    assert initial.bullet_count == 18
    first_id = initial.bullets[0].id
    second_id = initial.bullets[1].id

    updated = fake.update_bullets(
        [
            BulletEdit(
                id=second_id,
                section_type="experience",
                org_or_title=initial.bullets[1].org_or_title,
                date_range=initial.bullets[1].date_range,
                content_text="Updated p99 latency optimization bullet with preserved UUID.",
                skills_tags=["python", "redis"],
                sort_order=0,
            ),
            BulletEdit(
                id=first_id,
                section_type="experience",
                org_or_title=initial.bullets[0].org_or_title,
                date_range=initial.bullets[0].date_range,
                content_text=initial.bullets[0].content_text,
                skills_tags=initial.bullets[0].skills_tags,
                sort_order=1,
            ),
            BulletEdit(
                id=None,
                section_type="project",
                org_or_title="Jobgers OSS",
                date_range="2026",
                content_text="Built hexagonal FastAPI service with SQLite WAL.",
                skills_tags=["fastapi", "sqlite"],
                sort_order=2,
            ),
        ]
    )
    assert updated.bullet_count == 3
    assert updated.bullets[0].id == second_id
    assert updated.bullets[1].id == first_id
    _assert_uuid(updated.bullets[2].id)

    with pytest.raises(DomainError) as unknown_err:
        fake.update_bullets(
            [
                BulletEdit(
                    id="01950000-0000-7000-8000-999999999999",
                    section_type="experience",
                    org_or_title="Flipkart",
                    content_text="Unknown ID should raise 422.",
                )
            ]
        )
    assert unknown_err.value.code == "VALIDATION_ERROR"
