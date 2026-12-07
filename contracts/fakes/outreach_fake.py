"""In-memory fake for SVC-007 (outreach-service: API-014, BR-007 — Next Slice)."""

from __future__ import annotations

from collections.abc import Collection
from datetime import UTC, datetime

from jobgers_shared.errors import DomainError
from jobgers_shared.ids import new_uuid7
from pydantic import BaseModel, Field


def _utc_now_iso(now: datetime | None = None) -> str:
    dt = (now or datetime.now(tz=UTC)).astimezone(UTC)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


class PublicContact(BaseModel):
    """Public hiring manager contact record (max 5 per draft)."""

    name: str
    title: str
    profile_url: str


class OutreachDraft(BaseModel):
    """Manual-send-only cold outreach draft stored in SVC-007 (DB-007, BR-007)."""

    id: str
    tracked_application_id: str
    contacts: list[PublicContact] = Field(default_factory=list[PublicContact], max_length=5)
    draft_message: str = Field(min_length=10, max_length=2000)
    sent_manually_at: str | None = None
    created_at: str


class OutreachFake:
    """In-memory fake for SVC-007 (`API-014`, `BR-007`)."""

    service_name: str = "outreach-service"

    def __init__(self, *, feature_enabled: bool = True) -> None:
        self.feature_enabled = feature_enabled
        self._drafts: dict[str, OutreachDraft] = {}
        self._idempotency: dict[str, OutreachDraft] = {}

    def _require_enabled(self) -> None:
        if not self.feature_enabled:
            raise DomainError(
                "FEATURE_DISABLED",
                "Outreach feature flag (FEATURE_OUTREACH_ENABLED) is disabled",
                503,
            )

    def discover_outreach(
        self,
        *,
        tracked_application_id: str,
        known_application_ids: Collection[str] | None = None,
        company: str = "Acme India",
        role_title: str = "Senior Backend Engineer",
        contacts: list[PublicContact] | None = None,
        idempotency_key: str | None = None,
        now: datetime | None = None,
    ) -> OutreachDraft:
        """Handle API-014 POST /v1/outreach/discover (never auto-sends per BR-007)."""
        self._require_enabled()
        if not tracked_application_id.strip():
            raise DomainError(
                "VALIDATION_ERROR",
                "tracked_application_id must not be empty",
                422,
            )
        if known_application_ids is not None and tracked_application_id not in set(
            known_application_ids
        ):
            raise DomainError(
                "APPLICATION_NOT_FOUND",
                f"Tracked application {tracked_application_id} not found",
                404,
            )
        if idempotency_key and idempotency_key in self._idempotency:
            return self._idempotency[idempotency_key].model_copy(deep=True)

        default_contacts = [
            PublicContact(
                name="Priya Nair",
                title=f"Engineering Manager, {company}",
                profile_url="https://www.linkedin.com/in/priya-nair-example",
            ),
            PublicContact(
                name="Rohan Kulkarni",
                title=f"Senior Engineering Manager, {company}",
                profile_url="https://www.linkedin.com/in/rohan-kulkarni-example",
            ),
        ]
        selected_contacts = list((contacts if contacts is not None else default_contacts)[:5])
        if selected_contacts:
            draft_text = (
                f"Hi {selected_contacts[0].name}, I recently applied for the {role_title} "
                f"opening at {company}. "
                "I bring hands-on experience building reliable backend services and "
                "high-throughput APIs. "
                "I would love to connect briefly if your team is hiring for this role. "
                "Thank you for your time and consideration."
            )
        else:
            draft_text = (
                f"Hi Hiring Manager, I recently applied for the {role_title} opening at "
                f"{company}. "
                "I am excited to contribute my backend engineering experience to your team. "
                "Please let me know if there is a relevant engineering lead I can connect "
                "with regarding this role."
            )
        draft = OutreachDraft(
            id=new_uuid7(),
            tracked_application_id=tracked_application_id,
            contacts=selected_contacts,
            draft_message=draft_text[:2000],
            sent_manually_at=None,
            created_at=_utc_now_iso(now),
        )
        self._drafts[draft.id] = draft
        if idempotency_key:
            self._idempotency[idempotency_key] = draft.model_copy(deep=True)
        return draft.model_copy(deep=True)

    def get_outreach(self, outreach_id: str) -> OutreachDraft:
        """Handle API-014 GET /v1/outreach/{id}."""
        self._require_enabled()
        draft = self._drafts.get(outreach_id)
        if draft is None:
            raise DomainError(
                "OUTREACH_NOT_FOUND",
                f"Outreach draft {outreach_id} not found",
                404,
            )
        return draft.model_copy(deep=True)

    def update_outreach(
        self,
        outreach_id: str,
        *,
        draft_message: str | None = None,
        mark_sent_manually: bool = False,
        now: datetime | None = None,
    ) -> OutreachDraft:
        """Handle API-014 PATCH /v1/outreach/{id} (BR-007 manual-send tracking)."""
        self._require_enabled()
        draft = self._drafts.get(outreach_id)
        if draft is None:
            raise DomainError(
                "OUTREACH_NOT_FOUND",
                f"Outreach draft {outreach_id} not found",
                404,
            )
        if draft_message is not None:
            cleaned = draft_message.strip()
            if not 10 <= len(cleaned) <= 2000:
                raise DomainError(
                    "VALIDATION_ERROR",
                    "Draft message must be between 10 and 2000 characters",
                    422,
                )
            draft.draft_message = cleaned
        if mark_sent_manually:
            draft.sent_manually_at = _utc_now_iso(now)
        return draft.model_copy(deep=True)

    def delete_outreach(self, outreach_id: str) -> None:
        """Handle API-014 DELETE /v1/outreach/{id}."""
        self._require_enabled()
        if outreach_id not in self._drafts:
            raise DomainError(
                "OUTREACH_NOT_FOUND",
                f"Outreach draft {outreach_id} not found",
                404,
            )
        del self._drafts[outreach_id]

    def clear_data(self) -> None:
        """Clear all outreach drafts (EVT-007)."""
        self._drafts.clear()
        self._idempotency.clear()


InMemoryOutreachClient = OutreachFake
