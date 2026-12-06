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


def _utc_now_iso() -> str:
    return datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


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


class PaginatedApplications(BaseModel):
    """Cursor-paginated tracker list (API-009)."""

    items: list[TrackedApplication]
    next_cursor: str | None = None


class InsightsResponse(BaseModel):
    """Response DTO for API-010 GET /v1/insights."""

    total_applications: int = Field(ge=0)
    min_threshold_met: bool
    by_status: dict[str, int]
    response_rate_pct: float = Field(ge=0.0, le=100.0)


class TrackerFake:
    """In-memory fake for SVC-004 (`API-009`..`API-010`, `SM-004`, `BR-004`)."""

    service_name: str = "tracker-service"

    def __init__(self) -> None:
        self._apps: dict[str, TrackedApplication] = {}
        self._idempotency: dict[str, TrackedApplication] = {}

    def list_applications(
        self,
        *,
        status: ApplicationStatus | None = None,
        company: str | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> PaginatedApplications:
        """Handle API-009 GET /v1/applications."""
        items = list(self._apps.values())
        if status is not None:
            items = [a for a in items if a.status == status]
        if company is not None:
            comp_lower = company.strip().lower()
            items = [a for a in items if comp_lower in a.company.lower()]

        offset = int(cursor) if cursor is not None else 0
        page = items[offset : offset + limit]
        next_cursor = str(offset + limit) if offset + limit < len(items) else None
        return PaginatedApplications(
            items=[a.model_copy(deep=True) for a in page],
            next_cursor=next_cursor,
        )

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
    ) -> TrackedApplication:
        """Handle API-009 POST /v1/applications (separate row per role per BR-004)."""
        if idempotency_key and idempotency_key in self._idempotency:
            return self._idempotency[idempotency_key].model_copy(deep=True)

        now_iso = _utc_now_iso()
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
            last_status_change_at=now_iso,
        )
        self._apps[app.id] = app
        if idempotency_key:
            self._idempotency[idempotency_key] = app.model_copy(deep=True)
        return app.model_copy(deep=True)

    def update_application(
        self,
        app_id: str,
        *,
        status: ApplicationStatus | None = None,
        notes: str | None = None,
        manual_override: bool = False,
        note: str | None = None,
    ) -> TrackedApplication:
        """Handle API-009 PATCH /v1/applications/{id} enforcing SM-004."""
        app = self._apps.get(app_id)
        if app is None:
            raise DomainError(
                "APPLICATION_NOT_FOUND",
                f"Tracked application {app_id} not found",
                404,
            )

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
            now_iso = _utc_now_iso()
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

        if notes is not None:
            app.notes = notes
        return app.model_copy(deep=True)

    def delete_application(self, app_id: str) -> None:
        """Handle API-009 DELETE /v1/applications/{id}."""
        if app_id not in self._apps:
            raise DomainError(
                "APPLICATION_NOT_FOUND",
                f"Tracked application {app_id} not found",
                404,
            )
        del self._apps[app_id]

    def export_applications(self, *, fmt: str = "csv") -> bytes:
        """Handle API-010 GET /v1/applications/export."""
        if fmt not in {"csv", "xlsx"}:
            raise DomainError(
                "UNSUPPORTED_FORMAT",
                f"Unsupported export format '{fmt}'; expected csv or xlsx",
                400,
            )
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["id", "company", "role_title", "status", "applied_at", "job_url"])
        for app in self._apps.values():
            writer.writerow(
                [
                    app.id,
                    app.company,
                    app.role_title,
                    app.status,
                    app.applied_at,
                    app.job_url or "",
                ]
            )
        return buf.getvalue().encode("utf-8")

    def get_insights(self) -> InsightsResponse:
        """Handle API-010 GET /v1/insights."""
        total = len(self._apps)
        breakdown: dict[str, int] = {}
        responded = 0
        for app in self._apps.values():
            breakdown[app.status] = breakdown.get(app.status, 0) + 1
            if app.status in {"UnderReview", "Interview", "Offer", "Rejected"}:
                responded += 1
        rate_pct = round((responded / total) * 100.0, 2) if total > 0 else 0.0
        return InsightsResponse(
            total_applications=total,
            min_threshold_met=total >= 5,
            by_status=breakdown,
            response_rate_pct=rate_pct,
        )

    def clear_data(self) -> None:
        """Clear all tracked applications (EVT-007)."""
        self._apps.clear()
        self._idempotency.clear()
