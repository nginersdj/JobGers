"""Contract tests for SVC-007 API-014 OpenAPI, EVT-007, isolation, and OutreachFake."""

from __future__ import annotations

import json
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
import yaml
from fastapi import FastAPI, Header, HTTPException, Request
from jobgers_shared.core_ports import FrozenClock
from jobgers_shared.errors import DomainError
from jobgers_shared.ids import new_uuid7

from contracts.fakes.outreach_fake import (
    InMemoryOutreachClient,
    OutreachFake,
)
from contracts.fakes.outreach_fake import (
    PublicContact as FakePublicContact,
)
from contracts.fakes.profile_fake import ProfileFake
from contracts.fakes.tracker_fake import TrackerFake
from services.outreach.adapters.contacts.fake_contact_finder import FakeContactFinder
from services.outreach.adapters.http_clients import HttpProfileClient, HttpTrackerClient
from services.outreach.adapters.llm_provider import FakeOutreachLLM
from services.outreach.api.main import create_app
from services.outreach.application.config import OutreachSettings
from services.outreach.ports.clients import ProfileClient, TrackerClient

REPO_ROOT = Path(__file__).resolve().parents[4]
OPENAPI_PATH = REPO_ROOT / "contracts" / "openapi" / "svc-007-outreach.yaml"
EVENTS_DIR = REPO_ROOT / "contracts" / "events"
SESSION_SECRET = "contract-test-session-secret-ph16"
FROZEN_NOW = datetime(2026, 5, 15, 11, 0, 0, tzinfo=UTC)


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
        items_list = cast(list[Any], instance)
        if "maxItems" in schema:
            assert len(items_list) <= int(schema["maxItems"])
        item_schema = cast(dict[str, Any], schema.get("items", {}))
        for item in items_list:
            _assert_matches_schema(item, item_schema, components)
        return

    if schema_type == "string":
        assert isinstance(instance, str)
        if "enum" in schema:
            assert instance in cast(list[str], schema["enum"])
        fmt = schema.get("format")
        if fmt == "uuid":
            _assert_uuid(instance)
        elif fmt == "date-time":
            _assert_iso_datetime(instance)
        elif fmt == "uri":
            assert instance.startswith(("http://", "https://"))
        if "minLength" in schema:
            assert len(instance) >= int(schema["minLength"])
        if "maxLength" in schema:
            assert len(instance) <= int(schema["maxLength"])
        return

    if schema_type == "integer":
        assert isinstance(instance, int) and not isinstance(instance, bool)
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


def _headers(
    *,
    correlation_id: str | None = None,
    idempotency_key: str | None = None,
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
    feature_enabled: bool = True,
    contact_finder: Any = None,
    profile_client: ProfileClient | None = None,
    tracker_client: TrackerClient | None = None,
) -> FastAPI:
    db_path = tmp_path / "contract_outreach.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("OUTREACH_DB_PATH", str(db_path))
    monkeypatch.setenv("FEATURE_OUTREACH_ENABLED", "true" if feature_enabled else "false")
    monkeypatch.setenv("OUTREACH_CONTACT_PROVIDER", "fake")
    monkeypatch.setenv("AI_PROVIDER", "fake")
    monkeypatch.setenv("JOBGERS_SESSION_SECRET", SESSION_SECRET)
    monkeypatch.setenv("LOG_LEVEL", "INFO")

    return create_app(
        OutreachSettings(),
        clock=FrozenClock(FROZEN_NOW),
        contact_finder=contact_finder or FakeContactFinder(),
        llm_provider=FakeOutreachLLM(),
        profile_client=profile_client,
        tracker_client=tracker_client,
        auto_create_tables=True,
    )


# ---------------------------------------------------------------------------
# OpenAPI Parity & BR-007 No Auto-Send Endpoint Guarantee
# ---------------------------------------------------------------------------


def test_API014_openapi_paths_and_methods_match_spec(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """API-014, BR-007: Live FastAPI OpenAPI matches svc-007-outreach.yaml with zero send routes."""
    spec = _load_openapi_spec()
    app = _build_contract_app(tmp_path, monkeypatch)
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

    assert "/metrics" in live_paths_normalized
    assert "get" in live_paths_normalized["/metrics"]
    assert "/internal/events" in live_paths_normalized
    assert "post" in live_paths_normalized["/internal/events"]

    # BR-007: Zero message-sending, SMTP, or LinkedIn automation endpoints exist
    for path in live_paths_normalized:
        lowered = path.lower()
        for forbidden in ("/send", "auto-send", "smtp", "linkedin", "email"):
            assert forbidden not in lowered, f"Forbidden auto-send path exposed: {path}"


# ---------------------------------------------------------------------------
# SEC-001 Session Enforcement, /healthz, /readyz, /metrics (MET-005)
# ---------------------------------------------------------------------------


async def test_SEC001_health_metrics_and_session_enforcement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SEC-001, MET-005: Public health probes, 403 FORBIDDEN_SESSION, and Prometheus metrics."""
    spec = _load_openapi_spec()
    components = cast(dict[str, Any], spec["components"])
    schemas = cast(dict[str, dict[str, Any]], components["schemas"])

    profile_fake = ProfileFake(seeded=True)
    tracker_fake = TrackerFake()
    phonepe = tracker_fake.create_application(company="PhonePe", role_title="Backend Engineer")

    class _InlineProfileClient:
        async def get_master_bullets(self, correlation_id: str | None = None) -> list[Any]:
            del correlation_id
            from services.outreach.domain.entities import MasterBulletSnapshot

            return [
                MasterBulletSnapshot(
                    id=b.id,
                    org_or_title=b.org_or_title,
                    content_text=b.content_text,
                    skills_tags=tuple(b.skills_tags),
                )
                for b in profile_fake.get_profile().bullets
            ]

    class _InlineTrackerClient:
        async def get_application(
            self,
            tracked_application_id: str,
            correlation_id: str | None = None,
        ) -> Any:
            del correlation_id
            from services.outreach.domain.entities import TrackedApplicationSnapshot

            try:
                app = tracker_fake.get_application(tracked_application_id)
            except DomainError:
                return None
            return TrackedApplicationSnapshot(
                id=app.id,
                company=app.company,
                role_title=app.role_title,
                notes=app.notes,
            )

        async def log_manual_outreach_sent(
            self,
            tracked_application_id: str,
            sent_at: datetime,
            contacts: Any,
            existing_notes: str | None = None,
            correlation_id: str | None = None,
        ) -> None:
            del tracked_application_id, sent_at, contacts, existing_notes, correlation_id

    app = _build_contract_app(
        tmp_path,
        monkeypatch,
        profile_client=_InlineProfileClient(),
        tracker_client=_InlineTrackerClient(),
    )

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8007",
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
            ("POST", "/v1/outreach/discover", {"tracked_application_id": phonepe.id}),
            ("GET", f"/v1/outreach/{new_uuid7()}", None),
            ("PATCH", f"/v1/outreach/{new_uuid7()}", {"draft_message": "Updated message text."}),
            ("DELETE", f"/v1/outreach/{new_uuid7()}", None),
            (
                "POST",
                "/internal/events",
                {
                    "event_id": new_uuid7(),
                    "correlation_id": cid,
                    "requested_at": "2026-05-15T11:00:00Z",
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

        # Trigger one discover so MET-005 counter emits labeled sample
        disc = await client.post(
            "/v1/outreach/discover",
            headers=_headers(correlation_id=cid),
            json={"tracked_application_id": phonepe.id},
        )
        assert disc.status_code == 201

        metrics = await client.get("/metrics", headers=_headers(correlation_id=cid))
        assert metrics.status_code == 200
        metrics_text = metrics.text
        assert "jobgers_outreach_requests_total" in metrics_text
        assert "jobgers_outreach_discover_total" in metrics_text
        assert 'contact_found="true"' in metrics_text


# ---------------------------------------------------------------------------
# Full Isolation Proof via ProfileFake (API-001) & TrackerFake (API-009) over ASGI HTTP
# ---------------------------------------------------------------------------


async def test_SVC007_isolation_with_profile_and_tracker_fakes_over_http(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Tech PRD §17.3 Isolation Proof & API-014/EVT-007 schemas over ASGI HTTP."""
    spec = _load_openapi_spec()
    components = cast(dict[str, Any], spec["components"])
    schemas = cast(dict[str, dict[str, Any]], components["schemas"])
    evt007_schema = _load_event_schema("evt-007-data-clear-requested.schema.json")

    profile_fake = ProfileFake(seeded=True)
    tracker_fake = TrackerFake()
    phonepe = tracker_fake.create_application(
        company="PhonePe",
        role_title="Senior Backend Engineer",
        notes="Initial note",
    )

    profile_asgi = FastAPI()

    @profile_asgi.get("/v1/profile")
    async def _fake_get_profile(
        x_jobgers_session: str | None = Header(default=None),
    ) -> dict[str, Any]:
        if x_jobgers_session != SESSION_SECRET:
            raise HTTPException(status_code=403, detail="FORBIDDEN_SESSION")
        return profile_fake.get_profile().model_dump(mode="json")

    tracker_asgi = FastAPI()

    @tracker_asgi.get("/v1/applications")
    async def _fake_list_applications(
        limit: int = 50,
        cursor: str | None = None,
        x_jobgers_session: str | None = Header(default=None),
    ) -> dict[str, Any]:
        if x_jobgers_session != SESSION_SECRET:
            raise HTTPException(status_code=403, detail="FORBIDDEN_SESSION")
        return tracker_fake.list_applications(limit=limit, cursor=cursor).model_dump(mode="json")

    @tracker_asgi.patch("/v1/applications/{app_id}")
    async def _fake_patch_application(
        app_id: str,
        request: Request,
        x_jobgers_session: str | None = Header(default=None),
    ) -> dict[str, Any]:
        if x_jobgers_session != SESSION_SECRET:
            raise HTTPException(status_code=403, detail="FORBIDDEN_SESSION")
        body = cast(dict[str, Any], await request.json())
        try:
            updated = tracker_fake.update_application(app_id, notes=body.get("notes"))
        except DomainError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.code) from exc
        return updated.model_dump(mode="json")

    async with (
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=profile_asgi),
            base_url="http://127.0.0.1:8001",
        ) as profile_http,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=tracker_asgi),
            base_url="http://127.0.0.1:8004",
        ) as tracker_http,
    ):
        http_profile = HttpProfileClient(
            base_url="http://127.0.0.1:8001",
            session_secret=SESSION_SECRET,
            client=profile_http,
        )
        http_tracker = HttpTrackerClient(
            base_url="http://127.0.0.1:8004",
            session_secret=SESSION_SECRET,
            client=tracker_http,
        )
        app = _build_contract_app(
            tmp_path,
            monkeypatch,
            profile_client=http_profile,
            tracker_client=http_tracker,
        )
        cid = new_uuid7()

        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://127.0.0.1:8007",
            ) as client,
        ):
            # 404 APPLICATION_NOT_FOUND when tracked_application_id absent in SVC-004
            not_found_resp = await client.post(
                "/v1/outreach/discover",
                headers=_headers(correlation_id=cid),
                json={"tracked_application_id": new_uuid7()},
            )
            assert not_found_resp.status_code == 404
            _assert_problem_details(not_found_resp, "APPLICATION_NOT_FOUND", spec)

            # 422 VALIDATION_ERROR on invalid payload
            bad_req = await client.post(
                "/v1/outreach/discover",
                headers=_headers(correlation_id=cid),
                json={"tracked_application_id": ""},
            )
            assert bad_req.status_code == 422
            _assert_problem_details(bad_req, "VALIDATION_ERROR", spec)

            # 201 Created OutreachDraft validated against OpenAPI schema
            create_resp = await client.post(
                "/v1/outreach/discover",
                headers=_headers(correlation_id=cid, idempotency_key="iso-phonepe-1"),
                json={"tracked_application_id": phonepe.id},
            )
            assert create_resp.status_code == 201
            created = create_resp.json()
            _assert_matches_schema(created, schemas["OutreachDraft"], components)
            assert len(created["contacts"]) == 2
            assert "14M" in created["draft_message"]

            # GET /v1/outreach/{id} -> 200 OutreachDraft
            get_resp = await client.get(
                f"/v1/outreach/{created['id']}",
                headers=_headers(correlation_id=cid),
            )
            assert get_resp.status_code == 200
            _assert_matches_schema(get_resp.json(), schemas["OutreachDraft"], components)

            # PATCH /v1/outreach/{id} with mark_sent_manually=true logs to SVC-004 over HTTP
            patch_resp = await client.patch(
                f"/v1/outreach/{created['id']}",
                headers=_headers(correlation_id=cid),
                json={
                    "draft_message": (
                        "Hi Rohan Kulkarni, following up on my Senior Backend Engineer "
                        "application at PhonePe."
                    ),
                    "mark_sent_manually": True,
                },
            )
            assert patch_resp.status_code == 200
            patched = patch_resp.json()
            _assert_matches_schema(patched, schemas["OutreachDraft"], components)
            assert patched["sent_manually_at"] is not None

            tracker_after_send = tracker_fake.get_application(phonepe.id)
            assert tracker_after_send.notes is not None
            assert "Initial note" in tracker_after_send.notes
            assert "Outreach Sent" in tracker_after_send.notes
            assert "Rohan Kulkarni" in tracker_after_send.notes

            # Invalid PATCH draft_message (<10 chars) -> 422 VALIDATION_ERROR
            bad_patch = await client.patch(
                f"/v1/outreach/{created['id']}",
                headers=_headers(correlation_id=cid),
                json={"draft_message": "too short"},
            )
            assert bad_patch.status_code == 422
            _assert_problem_details(bad_patch, "VALIDATION_ERROR", spec)

            # DELETE /v1/outreach/{id} -> 200 DeleteResponse, 404 on repeat
            del_resp = await client.delete(
                f"/v1/outreach/{created['id']}",
                headers=_headers(correlation_id=cid),
            )
            assert del_resp.status_code == 200
            _assert_matches_schema(del_resp.json(), schemas["DeleteResponse"], components)

            del_404 = await client.delete(
                f"/v1/outreach/{created['id']}",
                headers=_headers(correlation_id=cid),
            )
            assert del_404.status_code == 404
            _assert_problem_details(del_404, "OUTREACH_NOT_FOUND", spec)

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
# OutreachFake / InMemoryOutreachClient Contract Parity
# ---------------------------------------------------------------------------


def test_API014_outreach_fake_matches_openapi_and_br007() -> None:
    """API-014, BR-007, FR-010.AC2: OutreachFake / InMemoryOutreachClient parity."""
    assert InMemoryOutreachClient is OutreachFake

    spec = _load_openapi_spec()
    components = cast(dict[str, Any], spec["components"])
    schemas = cast(dict[str, dict[str, Any]], components["schemas"])

    # Feature flag disabled raises 503 FEATURE_DISABLED
    disabled_fake = InMemoryOutreachClient(feature_enabled=False)
    with pytest.raises(DomainError) as exc_503:
        disabled_fake.discover_outreach(tracked_application_id=new_uuid7())
    assert exc_503.value.code == "FEATURE_DISABLED"
    assert exc_503.value.status_code == 503

    fake = InMemoryOutreachClient(feature_enabled=True)
    app_id = new_uuid7()

    # Unknown tracked application raises 404 APPLICATION_NOT_FOUND
    with pytest.raises(DomainError) as exc_app_404:
        fake.discover_outreach(
            tracked_application_id=new_uuid7(),
            known_application_ids={app_id},
        )
    assert exc_app_404.value.code == "APPLICATION_NOT_FOUND"
    assert exc_app_404.value.status_code == 404

    # BR-007 PhonePe worked example + Idempotency-Key replay
    draft = fake.discover_outreach(
        tracked_application_id=app_id,
        known_application_ids={app_id},
        company="PhonePe",
        role_title="Senior Backend Engineer",
        idempotency_key="fake-phonepe-1",
        now=FROZEN_NOW,
    )
    _assert_matches_schema(draft.model_dump(mode="json"), schemas["OutreachDraft"], components)
    assert len(draft.contacts) == 2
    assert draft.sent_manually_at is None

    replayed = fake.discover_outreach(
        tracked_application_id=app_id,
        known_application_ids={app_id},
        idempotency_key="fake-phonepe-1",
    )
    assert replayed.id == draft.id

    # FR-010.AC2 empty contacts returns editable role-tailored template
    empty_draft = fake.discover_outreach(
        tracked_application_id=app_id,
        company="Zerodha",
        role_title="Systems Engineer",
        contacts=[],
        now=FROZEN_NOW,
    )
    _assert_matches_schema(
        empty_draft.model_dump(mode="json"),
        schemas["OutreachDraft"],
        components,
    )
    assert empty_draft.contacts == []
    assert "Zerodha" in empty_draft.draft_message
    assert "Systems Engineer" in empty_draft.draft_message

    # Caps >5 contacts to 5
    eight_contacts = [
        FakePublicContact(
            name=f"Manager {i}",
            title="Engineering Manager",
            profile_url=f"https://www.linkedin.com/in/mgr-{i}",
        )
        for i in range(8)
    ]
    capped_draft = fake.discover_outreach(
        tracked_application_id=app_id,
        contacts=eight_contacts,
        now=FROZEN_NOW,
    )
    assert len(capped_draft.contacts) == 5

    # Edit & mark_sent_manually=True
    updated = fake.update_outreach(
        draft.id,
        draft_message="Edited 4-sentence cold outreach note for PhonePe engineering manager.",
        mark_sent_manually=True,
        now=FROZEN_NOW,
    )
    _assert_matches_schema(updated.model_dump(mode="json"), schemas["OutreachDraft"], components)
    assert updated.sent_manually_at == "2026-05-15T11:00:00Z"

    # Zero auto-send methods on OutreachFake
    for method_name in dir(fake):
        assert "auto_send" not in method_name.lower()
        assert "send_email" not in method_name.lower()

    # Delete + 404 + clear_data
    fake.delete_outreach(draft.id)
    with pytest.raises(DomainError) as exc_404:
        fake.get_outreach(draft.id)
    assert exc_404.value.code == "OUTREACH_NOT_FOUND"
    assert exc_404.value.status_code == 404

    fake.clear_data()
    with pytest.raises(DomainError):
        fake.get_outreach(empty_draft.id)
