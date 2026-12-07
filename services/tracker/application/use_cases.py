"""Application layer use cases UC-009..UC-011 and event handlers for SVC-004."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import datetime
from typing import Any, cast

from jobgers_shared.core_ports import Clock
from jobgers_shared.errors import DomainError
from jobgers_shared.ids import new_uuid7
from jobgers_shared.logging import get_logger
from jobgers_shared.outbox import EventBus, OutboxEvent

from services.tracker.domain.entities import (
    EVENT_DATA_CLEAR_REQUESTED,
    EVENT_EMAIL_STATUS_DETECTED,
    EVENT_SILENT_FOLLOWUP_DUE,
    MAX_COMPANY_LENGTH,
    MAX_NOTES_LENGTH,
    MAX_ROLE_TITLE_LENGTH,
    MIN_INSIGHTS_THRESHOLD,
    RESPONDED_STATUSES,
    VALID_APPLICATION_STATUSES,
    ApplicationPage,
    ApplicationStatus,
    ExportResult,
    ResponseInsights,
    SilentApplicationSummary,
    TimelineEntry,
    TrackedApplication,
    normalize_utc,
)
from services.tracker.domain.state_machines import (
    apply_email_status_event,
    transition_application_status,
)
from services.tracker.ports.external_clients import (
    DiscoveryClient,
    PackClient,
    SpreadsheetExporter,
)
from services.tracker.ports.repository import TrackerRepository

_logger = get_logger("services.tracker.application")

_XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_CSV_MEDIA_TYPE = "text/csv; charset=utf-8"
_EMAIL_ALLOWED_STATUSES: frozenset[str] = frozenset(
    {"UnderReview", "Interview", "Offer", "Rejected"}
)


def _parse_iso_datetime(raw: Any, field_name: str) -> datetime:
    if isinstance(raw, datetime):
        return normalize_utc(raw)
    if not isinstance(raw, str) or not raw.strip():
        raise DomainError(
            "INVALID_EVENT_PAYLOAD",
            f"Event payload requires a valid ISO datetime '{field_name}'.",
            status_code=422,
        )
    try:
        parsed = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise DomainError(
            "INVALID_EVENT_PAYLOAD",
            f"Event payload field '{field_name}' is not a valid ISO datetime.",
            status_code=422,
        ) from exc
    return normalize_utc(parsed)


class TrackerService:
    """Orchestrates UC-009 (log applied), UC-010 (update/delete/export), and UC-011 (insights)."""

    def __init__(
        self,
        *,
        repo: TrackerRepository,
        clock: Clock,
        discovery_client: DiscoveryClient,
        pack_client: PackClient,
        exporter: SpreadsheetExporter,
        event_bus: EventBus,
        silent_days: int = 14,
        on_application_created: Callable[[], None] | None = None,
        on_status_changed: Callable[[str], None] | None = None,
        on_export_completed: Callable[[str], None] | None = None,
    ) -> None:
        self._repo = repo
        self._clock = clock
        self._discovery_client = discovery_client
        self._pack_client = pack_client
        self._exporter = exporter
        self._event_bus = event_bus
        self._silent_days = silent_days
        self._on_application_created = on_application_created
        self._on_status_changed = on_status_changed
        self._on_export_completed = on_export_completed

    def now_utc(self) -> datetime:
        """Return the current UTC timestamp from the injected `Clock` port."""
        return normalize_utc(self._clock.now_utc())

    async def check_ready(self) -> bool:
        """Verify DB-004 readiness."""
        return await self._repo.ping()

    async def create_application(
        self,
        *,
        company: str,
        role_title: str,
        job_listing_id: str | None = None,
        application_pack_id: str | None = None,
        job_url: str | None = None,
        applied_at: datetime | None = None,
        notes: str | None = None,
        idempotency_key: str | None = None,
        correlation_id: str | None = None,
    ) -> TrackedApplication:
        """UC-009: Log a confirmed or manual external application (BR-004)."""
        clean_idem = idempotency_key.strip() if idempotency_key else None
        if clean_idem:
            cached = await self._repo.get_idempotent_application(clean_idem)
            if cached is not None:
                return cached

        clean_company = company.strip()
        clean_role = role_title.strip()
        if not clean_company or len(clean_company) > MAX_COMPANY_LENGTH:
            raise DomainError(
                "VALIDATION_ERROR",
                f"company must be between 1 and {MAX_COMPANY_LENGTH} characters.",
                status_code=422,
            )
        if not clean_role or len(clean_role) > MAX_ROLE_TITLE_LENGTH:
            raise DomainError(
                "VALIDATION_ERROR",
                f"role_title must be between 1 and {MAX_ROLE_TITLE_LENGTH} characters.",
                status_code=422,
            )
        if notes is not None and len(notes) > MAX_NOTES_LENGTH:
            raise DomainError(
                "VALIDATION_ERROR",
                f"notes must not exceed {MAX_NOTES_LENGTH} characters.",
                status_code=422,
            )

        timeline_detail = "Application logged"
        if application_pack_id:
            pack_meta = await self._pack_client.get_pack_metadata(
                application_pack_id,
                correlation_id=correlation_id,
            )
            if pack_meta is not None:
                timeline_detail = (
                    f"Application logged (pack v{pack_meta.version_num}, "
                    f"{pack_meta.llm_provider_used}, {pack_meta.status})"
                )

        if job_listing_id:
            await self._discovery_client.mark_job_applied(
                job_listing_id,
                correlation_id=correlation_id,
            )

        now = self.now_utc()
        applied_ts = normalize_utc(applied_at) if applied_at is not None else now
        app = TrackedApplication(
            id=new_uuid7(),
            job_listing_id=job_listing_id,
            application_pack_id=application_pack_id,
            company=clean_company,
            role_title=clean_role,
            job_url=job_url,
            applied_at=applied_ts,
            status="Applied",
            notes=notes,
            timeline=(
                TimelineEntry(
                    timestamp=applied_ts,
                    event="Applied",
                    detail=timeline_detail,
                ),
            ),
            last_status_change_at=applied_ts,
        )

        try:
            saved = await self._repo.create_application(app, idempotency_key=clean_idem)
        except DomainError:
            raise
        except Exception as exc:
            _logger.error(
                "tracker_application_save_failed",
                operation="create",
                error=type(exc).__name__,
                correlation_id=correlation_id,
            )
            raise DomainError(
                "SAVE_FAILED",
                "Failed to save tracked application; please retry.",
                status_code=500,
            ) from exc
        if self._on_application_created is not None:
            self._on_application_created()

        _logger.info(
            "tracker_application_created",
            application_id=saved.id,
            has_job_listing=job_listing_id is not None,
            has_pack=application_pack_id is not None,
            correlation_id=correlation_id,
        )
        return saved

    async def list_applications(
        self,
        *,
        status: ApplicationStatus | None = None,
        q: str | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> ApplicationPage:
        """UC-010: List tracked applications with optional status, FTS5 search, and cursor."""
        bounded_limit = max(1, min(limit, 100))
        return await self._repo.list_applications(
            status=status,
            q=q,
            limit=bounded_limit,
            cursor=cursor,
        )

    async def update_application(
        self,
        app_id: str,
        *,
        status: ApplicationStatus | None = None,
        notes: str | None = None,
        notes_provided: bool = False,
        applied_at: datetime | None = None,
        manual_override: bool = False,
        correlation_id: str | None = None,
    ) -> TrackedApplication:
        """UC-010: Update status (per SM-004), notes, or applied_at on one application."""
        existing = await self._repo.get_application(app_id)
        if existing is None:
            raise DomainError(
                "APPLICATION_NOT_FOUND",
                f"Tracked application '{app_id}' was not found.",
                status_code=404,
            )

        updated = existing
        if status is not None:
            if status not in VALID_APPLICATION_STATUSES:
                raise DomainError(
                    "INVALID_STATUS_TRANSITION",
                    f"Unsupported application status '{status}'.",
                    status_code=409,
                )
            updated = transition_application_status(
                updated,
                status,
                self.now_utc(),
                manual_override=manual_override,
            )

        if notes_provided or notes is not None:
            if notes is not None and len(notes) > MAX_NOTES_LENGTH:
                raise DomainError(
                    "VALIDATION_ERROR",
                    f"notes must not exceed {MAX_NOTES_LENGTH} characters.",
                    status_code=422,
                )
            updated = replace(updated, notes=notes)

        if applied_at is not None:
            normalized_applied = normalize_utc(applied_at)
            if status is None and updated.status == "Applied":
                updated = replace(
                    updated,
                    applied_at=normalized_applied,
                    last_status_change_at=normalized_applied,
                )
            else:
                updated = replace(updated, applied_at=normalized_applied)

        try:
            saved = await self._repo.update_application(updated)
        except DomainError:
            raise
        except Exception as exc:
            _logger.error(
                "tracker_application_save_failed",
                operation="update",
                application_id=app_id,
                error=type(exc).__name__,
                correlation_id=correlation_id,
            )
            raise DomainError(
                "SAVE_FAILED",
                "Failed to save tracked application; please retry.",
                status_code=500,
            ) from exc
        if status is not None and saved.status != existing.status:
            if self._on_status_changed is not None:
                self._on_status_changed(saved.status)
            _logger.info(
                "tracker_application_status_updated",
                application_id=saved.id,
                from_status=existing.status,
                to_status=saved.status,
                manual_override=manual_override,
                correlation_id=correlation_id,
            )
        return saved

    async def delete_application(
        self,
        app_id: str,
        *,
        correlation_id: str | None = None,
    ) -> None:
        """UC-010: Individually delete a tracked application (FR-009.AC2)."""
        deleted = await self._repo.delete_application(app_id)
        if not deleted:
            raise DomainError(
                "APPLICATION_NOT_FOUND",
                f"Tracked application '{app_id}' was not found.",
                status_code=404,
            )
        _logger.info(
            "tracker_application_deleted",
            application_id=app_id,
            correlation_id=correlation_id,
        )

    async def export_applications(
        self,
        *,
        fmt: str,
        from_date: datetime | None = None,
        to_date: datetime | None = None,
        correlation_id: str | None = None,
    ) -> ExportResult:
        """UC-010: Export tracked applications as `.xlsx` or `.csv` binary stream."""
        fmt_lower = fmt.strip().lower()
        if fmt_lower not in {"xlsx", "csv"}:
            raise DomainError(
                "UNSUPPORTED_FORMAT",
                f"Unsupported export format '{fmt}'; expected 'xlsx' or 'csv'.",
                status_code=400,
            )

        applications = await self._repo.list_all_applications(
            from_date=from_date,
            to_date=to_date,
        )
        try:
            content = self._exporter.export(applications, fmt_lower)
        except DomainError:
            raise
        except Exception as exc:
            _logger.error(
                "tracker_export_failed",
                export_format=fmt_lower,
                error=type(exc).__name__,
                correlation_id=correlation_id,
            )
            raise DomainError(
                "EXPORT_FAILED",
                f"Failed to export tracked applications as {fmt_lower}.",
                status_code=500,
            ) from exc

        if self._on_export_completed is not None:
            self._on_export_completed(fmt_lower)
        _logger.info(
            "tracker_export_completed",
            export_format=fmt_lower,
            row_count=len(applications),
            correlation_id=correlation_id,
        )
        media_type = _XLSX_MEDIA_TYPE if fmt_lower == "xlsx" else _CSV_MEDIA_TYPE
        return ExportResult(
            content=content,
            media_type=media_type,
            filename=f"jobgers-applications.{fmt_lower}",
        )

    async def get_insights(
        self,
        *,
        correlation_id: str | None = None,
    ) -> ResponseInsights:
        """UC-011: Compute response insights, flag >=14-day silent rows, and emit EVT-005."""
        now = self.now_utc()
        corr_id = correlation_id or new_uuid7()
        applications = await self._repo.list_all_applications()

        total = len(applications)
        by_status: dict[str, int] = {}
        responded = 0
        silent_apps: list[SilentApplicationSummary] = []
        published_any = False

        for app in applications:
            by_status[app.status] = by_status.get(app.status, 0) + 1
            if app.status in RESPONDED_STATUSES:
                responded += 1

            days_silent = app.days_since_update(now)
            if app.status == "Applied" and days_silent >= self._silent_days:
                silent_apps.append(
                    SilentApplicationSummary(
                        id=app.id,
                        company=app.company,
                        role_title=app.role_title,
                        applied_at=app.applied_at,
                        last_status_change_at=app.last_status_change_at,
                        days_since_update=days_silent,
                    )
                )
                evt_id = new_uuid7()
                evt = OutboxEvent(
                    event_id=evt_id,
                    event_type=EVENT_SILENT_FOLLOWUP_DUE,
                    correlation_id=corr_id,
                    occurred_at=now,
                    payload={
                        "event_id": evt_id,
                        "correlation_id": corr_id,
                        "tracked_application_id": app.id,
                        "company": app.company,
                        "role_title": app.role_title,
                        "days_silent": days_silent,
                    },
                )
                await self._repo.save_outbox_event(evt)
                await self._event_bus.publish(evt)
                published_any = True

        if published_any:
            await self._event_bus.dispatch_pending()

        response_rate_pct = round((responded / total) * 100.0, 2) if total > 0 else 0.0
        return ResponseInsights(
            total_applications=total,
            min_threshold_met=total >= MIN_INSIGHTS_THRESHOLD,
            by_status=by_status,
            response_rate_pct=response_rate_pct,
            silent_applications=tuple(silent_apps),
        )

    async def handle_event(
        self,
        *,
        event_id: str,
        event_type: str,
        correlation_id: str,
        payload: Mapping[str, Any],
    ) -> dict[str, str]:
        """Consume EVT-003 (email.status_detected.v1) and EVT-007 (workspace clear) idempotently."""
        if await self._repo.is_event_processed(event_id):
            return {"status": "duplicate", "event_id": event_id}

        now = self.now_utc()
        if event_type == EVENT_DATA_CLEAR_REQUESTED:
            await self._repo.wipe_all()
            await self._repo.record_processed_event(event_id, event_type, now)
            _logger.info(
                "tracker_workspace_wiped",
                event_id=event_id,
                correlation_id=correlation_id,
            )
            return {"status": "wiped", "event_id": event_id}

        if event_type == EVENT_EMAIL_STATUS_DETECTED:
            app_id = str(payload.get("tracked_application_id") or "").strip()
            new_status_raw = str(payload.get("new_status") or "").strip()
            if not app_id or new_status_raw not in _EMAIL_ALLOWED_STATUSES:
                raise DomainError(
                    "INVALID_EVENT_PAYLOAD",
                    "EVT-003 requires tracked_application_id and valid new_status.",
                    status_code=422,
                )
            email_date = _parse_iso_datetime(payload.get("email_date"), "email_date")
            subject = str(payload.get("subject") or "")
            snippet = str(payload.get("snippet") or "")
            manual = bool(payload.get("manual", False))

            app = await self._repo.get_application(app_id)
            if app is None:
                await self._repo.record_processed_event(event_id, event_type, now)
                _logger.info(
                    "tracker_email_event_application_missing",
                    event_id=event_id,
                    application_id=app_id,
                    correlation_id=correlation_id,
                )
                return {"status": "ignored", "event_id": event_id}

            updated, status_changed = apply_email_status_event(
                app,
                new_status=cast(ApplicationStatus, new_status_raw),
                email_date=email_date,
                subject=subject,
                snippet=snippet,
                manual=manual,
                now_utc=now,
            )
            await self._repo.update_application(updated)
            await self._repo.record_processed_event(event_id, event_type, now)

            if status_changed and self._on_status_changed is not None:
                self._on_status_changed(updated.status)

            _logger.info(
                "tracker_email_event_processed",
                event_id=event_id,
                application_id=app_id,
                new_status=new_status_raw,
                status_changed=status_changed,
                correlation_id=correlation_id,
            )
            return {"status": "processed", "event_id": event_id}

        await self._repo.record_processed_event(event_id, event_type, now)
        return {"status": "ignored", "event_id": event_id}
