"""In-memory fake for SVC-004 (tracker-service: API-009..API-010, SM-004, BR-004)."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from typing import Literal

from jobgers_shared.errors import DomainError
from jobgers_shared.ids import new_uuid7
from pydantic import BaseModel, Field

ApplicationStatus = Literal[
    "Applied",
    "UnderReview",
    "Interview",
    "Offer",
    "Rejected",
    "Withdrawn",
]

_STAGE_RANK: dict[ApplicationStatus, int] = {
    "Applied": 0,
    "UnderReview": 1,
    "Interview": 2,
    "Offer": 3,
    "Rejected": 3,
    "Withdrawn": 3,
}
_TERMINAL_STATUSES: frozenset[ApplicationStatus] = frozenset({"Offer", "Rejected", "Withdrawn"})

_EXPORT_HEADERS: tuple[str, ...] = (
    "id",
    "company",
    "role_title",
    "status",
    "applied_at",
    "last_status_change_at",
    "job_url",
    "application_pack_id",
    "job_listing_id",
    "notes",
)


def _utc_now_iso(now: datetime | None = None) -> str:
    dt = (now or datetime.now(tz=UTC)).astimezone(UTC)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso_utc(value: str) -> datetime:
    normalized = value.strip()
    if len(normalized) == 10 and normalized[4] == "-" and normalized[7] == "-":
        normalized = f"{normalized}T00:00:00+00:00"
    dt = datetime.fromisoformat(normalized.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _compute_days_since_update(last_status_change_at: str, now: datetime | None = None) -> int:
    ref = (now or datetime.now(tz=UTC)).astimezone(UTC)
    last_dt = _parse_iso_utc(last_status_change_at)
    return max(0, (ref - last_dt).days)


class TimelineEntry(BaseModel):
    """Audit entry on a TrackedApplication timeline."""

    timestamp: str
    event: str
    detail: str


class TrackedApplication(BaseModel):
    """Independent tracked application record (DB-004, BR-004)."""

    id: str
    job_listing_id: str | None = None
    application_pack_id: str | None = None
    company: str = Field(min_length=1, max_length=150)
    role_title: str = Field(min_length=1, max_length=200)
    job_url: str | None = None
    applied_at: str
    status: ApplicationStatus = "Applied"
    notes: str | None = Field(default=None, max_length=5000)
    timeline: list[TimelineEntry] = Field(default_factory=list[TimelineEntry])
    last_status_change_at: str
    days_since_update: int = Field(default=0, ge=0)


class PaginatedApplications(BaseModel):
    """Cursor-paginated tracker list (API-009)."""

    items: list[TrackedApplication]
    next_cursor: str | None = None


class SilentApplicationSummary(BaseModel):
    """Summary of an Applied application silent for >= 14 days (FR-011, EVT-005)."""

    id: str
    company: str
    role_title: str
    applied_at: str
    last_status_change_at: str
    days_since_update: int = Field(ge=0)


class InsightsResponse(BaseModel):
    """Response DTO for API-010 GET /v1/insights."""

    total_applications: int = Field(ge=0)
    min_threshold_met: bool
    by_status: dict[str, int]
    response_rate_pct: float = Field(ge=0.0, le=100.0)
    silent_applications: list[SilentApplicationSummary] = Field(
        default_factory=list[SilentApplicationSummary]
    )


class TrackerFake:
    """In-memory fake for SVC-004 (`API-009`..`API-010`, `SM-004`, `BR-004`)."""

    service_name: str = "tracker-service"

    def __init__(self) -> None:
        self._apps: dict[str, TrackedApplication] = {}
        self._idempotency: dict[str, TrackedApplication] = {}
        self._processed_events: set[str] = set()

    def _snapshot(
        self, app: TrackedApplication, *, now: datetime | None = None
    ) -> TrackedApplication:
        days = _compute_days_since_update(app.last_status_change_at, now=now)
        return app.model_copy(deep=True, update={"days_since_update": days})

    def list_applications(
        self,
        *,
        status: ApplicationStatus | None = None,
        company: str | None = None,
        q: str | None = None,
        limit: int = 50,
        cursor: str | None = None,
        now: datetime | None = None,
    ) -> PaginatedApplications:
        """Handle API-009 GET /v1/applications."""
        items = list(self._apps.values())
        if status is not None:
            items = [a for a in items if a.status == status]
        if company is not None:
            comp_lower = company.strip().lower()
            items = [a for a in items if comp_lower in a.company.lower()]
        if q is not None and q.strip():
            tokens = [tok for tok in q.strip().lower().split() if tok]
            items = [
                a
                for a in items
                if all(
                    tok in f"{a.company} {a.role_title} {a.notes or ''}".lower() for tok in tokens
                )
            ]

        offset = int(cursor) if cursor is not None else 0
        page = items[offset : offset + limit]
        next_cursor = str(offset + limit) if offset + limit < len(items) else None
        return PaginatedApplications(
            items=[self._snapshot(a, now=now) for a in page],
            next_cursor=next_cursor,
        )

    def get_application(self, app_id: str, *, now: datetime | None = None) -> TrackedApplication:
        """Return a single TrackedApplication by ID."""
        app = self._apps.get(app_id)
        if app is None:
            raise DomainError(
                "APPLICATION_NOT_FOUND",
                f"Tracked application {app_id} not found",
                404,
            )
        return self._snapshot(app, now=now)

    def create_application(
        self,
        *,
        company: str,
        role_title: str,
        job_listing_id: str | None = None,
        application_pack_id: str | None = None,
        job_url: str | None = None,
        applied_at: str | None = None,
        notes: str | None = None,
        idempotency_key: str | None = None,
        now: datetime | None = None,
    ) -> TrackedApplication:
        """Handle API-009 POST /v1/applications (separate row per role per BR-004)."""
        if idempotency_key and idempotency_key in self._idempotency:
            return self._snapshot(self._idempotency[idempotency_key], now=now)

        now_iso = _utc_now_iso(now)
        applied_ts = applied_at or now_iso
        app = TrackedApplication(
            id=new_uuid7(),
            job_listing_id=job_listing_id,
            application_pack_id=application_pack_id,
            company=company.strip(),
            role_title=role_title.strip(),
            job_url=job_url,
            applied_at=applied_ts,
            status="Applied",
            notes=notes,
            timeline=[
                TimelineEntry(
                    timestamp=applied_ts,
                    event="Applied",
                    detail="Application logged",
                )
            ],
            last_status_change_at=applied_ts,
            days_since_update=_compute_days_since_update(applied_ts, now=now),
        )
        self._apps[app.id] = app
        if idempotency_key:
            self._idempotency[idempotency_key] = app.model_copy(deep=True)
        return self._snapshot(app, now=now)

    def update_application(
        self,
        app_id: str,
        *,
        status: ApplicationStatus | None = None,
        notes: str | None = None,
        applied_at: str | None = None,
        manual_override: bool = False,
        note: str | None = None,
        now: datetime | None = None,
    ) -> TrackedApplication:
        """Handle API-009 PATCH /v1/applications/{id} enforcing SM-004."""
        app = self._apps.get(app_id)
        if app is None:
            raise DomainError(
                "APPLICATION_NOT_FOUND",
                f"Tracked application {app_id} not found",
                404,
            )

        now_iso = _utc_now_iso(now)
        if status is not None and status != app.status:
            if not manual_override:
                if app.status in _TERMINAL_STATUSES:
                    raise DomainError(
                        "INVALID_STATUS_TRANSITION",
                        (
                            f"Cannot transition from terminal status {app.status} "
                            "without manual_override"
                        ),
                        409,
                    )
                if status != "Withdrawn" and _STAGE_RANK[status] <= _STAGE_RANK[app.status]:
                    raise DomainError(
                        "INVALID_STATUS_TRANSITION",
                        (
                            f"Cannot regress status from {app.status} to {status} "
                            "without manual_override"
                        ),
                        409,
                    )
            app.status = status
            app.last_status_change_at = now_iso
            app.timeline.append(
                TimelineEntry(
                    timestamp=now_iso,
                    event=status,
                    detail=note
                    or ("Manual status override" if manual_override else "Status updated"),
                )
            )

        if applied_at is not None:
            app.applied_at = applied_at
            if status is None and app.status == "Applied":
                app.last_status_change_at = applied_at

        if notes is not None:
            app.notes = notes

        return self._snapshot(app, now=now)

    def apply_email_status_event(
        self,
        *,
        tracked_application_id: str,
        new_status: ApplicationStatus,
        email_date: str,
        subject: str,
        snippet: str,
        manual: bool = False,
        event_id: str | None = None,
        now: datetime | None = None,
    ) -> TrackedApplication:
        """Handle EVT-003 email.status_detected.v1 enforcing SM-004 out-of-order protection."""
        app = self._apps.get(tracked_application_id)
        if app is None:
            raise DomainError(
                "APPLICATION_NOT_FOUND",
                f"Tracked application {tracked_application_id} not found",
                404,
            )

        if event_id is not None:
            if event_id in self._processed_events:
                return self._snapshot(app, now=now)
            self._processed_events.add(event_id)

        email_dt = _parse_iso_utc(email_date)
        last_change_dt = _parse_iso_utc(app.last_status_change_at)
        is_older_email = email_dt < last_change_dt
        is_non_forward = (
            app.status in _TERMINAL_STATUSES
            or new_status == "Applied"
            or _STAGE_RANK[new_status] <= _STAGE_RANK[app.status]
        )

        if is_older_email or is_non_forward:
            app.timeline.append(
                TimelineEntry(
                    timestamp=email_date,
                    event="EmailNote",
                    detail=(f"Ignored out-of-order {new_status} email ({subject}): {snippet}"),
                )
            )
            return self._snapshot(app, now=now)

        app.status = new_status
        app.last_status_change_at = email_date
        source_tag = "manual email assignment" if manual else "email update"
        app.timeline.append(
            TimelineEntry(
                timestamp=email_date,
                event=new_status,
                detail=f"{subject} ({source_tag}): {snippet}",
            )
        )
        return self._snapshot(app, now=now)

    def delete_application(self, app_id: str) -> None:
        """Handle API-009 DELETE /v1/applications/{id}."""
        if app_id not in self._apps:
            raise DomainError(
                "APPLICATION_NOT_FOUND",
                f"Tracked application {app_id} not found",
                404,
            )
        del self._apps[app_id]

    def export_applications(
        self,
        *,
        fmt: str = "csv",
        from_date: str | None = None,
        to_date: str | None = None,
    ) -> bytes:
        """Handle API-010 GET /v1/applications/export."""
        if fmt not in {"csv", "xlsx"}:
            raise DomainError(
                "UNSUPPORTED_FORMAT",
                f"Unsupported export format '{fmt}'; expected csv or xlsx",
                400,
            )

        from_dt = _parse_iso_utc(from_date) if from_date is not None else None
        to_dt = _parse_iso_utc(to_date) if to_date is not None else None

        filtered: list[TrackedApplication] = []
        for app in self._apps.values():
            applied_dt = _parse_iso_utc(app.applied_at)
            if from_dt is not None and applied_dt < from_dt:
                continue
            if to_dt is not None and applied_dt > to_dt:
                continue
            filtered.append(app)

        rows: list[list[str]] = [
            [
                app.id,
                app.company,
                app.role_title,
                app.status,
                app.applied_at,
                app.last_status_change_at,
                app.job_url or "",
                app.application_pack_id or "",
                app.job_listing_id or "",
                app.notes or "",
            ]
            for app in filtered
        ]

        if fmt == "csv":
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(_EXPORT_HEADERS)
            writer.writerows(rows)
            return buf.getvalue().encode("utf-8")

        from openpyxl import Workbook  # type: ignore[import-untyped]

        wb = Workbook()
        ws = wb.active
        assert ws is not None
        ws.title = "Applications"
        ws.append(list(_EXPORT_HEADERS))
        for row in rows:
            ws.append(row)
        out = io.BytesIO()
        wb.save(out)
        return out.getvalue()

    def get_insights(
        self,
        *,
        now: datetime | None = None,
        silent_days: int = 14,
    ) -> InsightsResponse:
        """Handle API-010 GET /v1/insights."""
        total = len(self._apps)
        breakdown: dict[str, int] = {}
        responded = 0
        silent: list[SilentApplicationSummary] = []
        for app in self._apps.values():
            breakdown[app.status] = breakdown.get(app.status, 0) + 1
            if app.status in {"UnderReview", "Interview", "Offer", "Rejected"}:
                responded += 1
            days = _compute_days_since_update(app.last_status_change_at, now=now)
            if app.status == "Applied" and days >= silent_days:
                silent.append(
                    SilentApplicationSummary(
                        id=app.id,
                        company=app.company,
                        role_title=app.role_title,
                        applied_at=app.applied_at,
                        last_status_change_at=app.last_status_change_at,
                        days_since_update=days,
                    )
                )

        rate_pct = round((responded / total) * 100.0, 2) if total > 0 else 0.0
        return InsightsResponse(
            total_applications=total,
            min_threshold_met=total >= 5,
            by_status=breakdown,
            response_rate_pct=rate_pct,
            silent_applications=silent,
        )

    def clear_data(self) -> None:
        """Clear all tracked applications (EVT-007)."""
        self._apps.clear()
        self._idempotency.clear()
        self._processed_events.clear()


InMemoryTrackerClient = TrackerFake
