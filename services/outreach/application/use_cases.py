"""Application use cases UC-017 and UC-018 for SVC-007 outreach-service."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any, cast

from jobgers_shared.core_ports import Clock
from jobgers_shared.errors import DomainError
from jobgers_shared.ids import new_uuid7
from jobgers_shared.logging import get_logger

from services.outreach.domain.entities import (
    EVENT_DATA_CLEAR_REQUESTED,
    HiringManagerContact,
    MasterBulletSnapshot,
    OutreachDraft,
    TrackedApplicationSnapshot,
    normalize_utc,
)
from services.outreach.domain.rules import (
    build_fallback_outreach_template,
    cap_public_contacts,
    validate_draft_message,
    verify_outreach_truthfulness,
)
from services.outreach.ports.clients import (
    LLMProvider,
    ProfileClient,
    TrackerClient,
    load_prompt_bundle,
)
from services.outreach.ports.contact_finder import ContactFinder
from services.outreach.ports.repository import OutreachRepository

_logger = get_logger("services.outreach.application")


class OutreachService:
    """Orchestrates UC-017 (discover & draft) and UC-018 (edit, mark sent manually, discard)."""

    def __init__(
        self,
        *,
        repo: OutreachRepository,
        clock: Clock,
        contact_finder: ContactFinder,
        llm_provider: LLMProvider,
        profile_client: ProfileClient,
        tracker_client: TrackerClient,
        feature_enabled: bool = False,
        prompts_dir: Path | str | None = None,
        on_discover_completed: Callable[[bool], None] | None = None,
    ) -> None:
        self._repo, self._clock = repo, clock
        self._contact_finder, self._llm_provider = contact_finder, llm_provider
        self._profile_client, self._tracker_client = profile_client, tracker_client
        self._feature_enabled, self._prompts_dir = feature_enabled, prompts_dir
        self._on_discover_completed = on_discover_completed

    def now_utc(self) -> datetime:
        """Return the current UTC timestamp from the injected `Clock` port."""
        return normalize_utc(self._clock.now_utc())

    async def check_ready(self) -> bool:
        """Verify DB-007 readiness."""
        return await self._repo.ping()

    def _require_feature_enabled(self) -> None:
        if not self._feature_enabled:
            raise DomainError(
                "FEATURE_DISABLED",
                "Outreach feature flag (FEATURE_OUTREACH_ENABLED) is disabled.",
                status_code=503,
            )

    async def _find_contacts_safely(
        self, app: TrackedApplicationSnapshot, cid: str | None
    ) -> tuple[HiringManagerContact, ...]:
        try:
            found = await self._contact_finder.find_hiring_managers(
                app.company, app.role_title, "India"
            )
        except Exception as exc:
            _logger.warning(
                "outreach_contact_lookup_failed",
                application_id=app.id,
                error=type(exc).__name__,
                correlation_id=cid,
            )
            return ()
        return cap_public_contacts(
            [
                HiringManagerContact(c.name.strip(), c.title.strip(), c.profile_url.strip())
                for c in found
                if c.name.strip() and c.profile_url.strip()
            ]
        )

    async def _draft_truthful_message(
        self,
        app: TrackedApplicationSnapshot,
        contacts: Sequence[HiringManagerContact],
        bullets: Sequence[MasterBulletSnapshot],
        guidance: str | None,
        cid: str | None,
    ) -> str:
        if not bullets:
            return build_fallback_outreach_template(
                company=app.company, role_title=app.role_title, contacts=contacts, master_bullets=()
            )
        try:
            bundle = load_prompt_bundle("draft_outreach", self._prompts_dir)
            payload: dict[str, Any] = {
                "company": app.company,
                "role_title": app.role_title,
                "contact_name": contacts[0].name if contacts else None,
                "contact_title": contacts[0].title if contacts else None,
                "guidance": guidance.strip()[:300] if guidance and guidance.strip() else None,
                "master_bullets": [
                    {
                        "id": b.id,
                        "org_or_title": b.org_or_title,
                        "content_text": b.content_text,
                        "skills_tags": list(b.skills_tags),
                    }
                    for b in bullets
                ],
            }
            res = await self._llm_provider.generate_structured(
                "draft_outreach", bundle.output_schema, payload
            )
            raw_msg = str(res.data.get("draft_message") or "")
            raw_cited = res.data.get("cited_bullet_ids")
            cited = (
                [str(i) for i in cast(list[Any], raw_cited)] if isinstance(raw_cited, list) else []
            )
            verify_outreach_truthfulness(bullets, raw_msg, cited)
            return validate_draft_message(raw_msg)
        except Exception as exc:
            _logger.warning(
                "outreach_llm_fallback_used",
                application_id=app.id,
                error=type(exc).__name__,
                correlation_id=cid,
            )
            return build_fallback_outreach_template(
                company=app.company,
                role_title=app.role_title,
                contacts=contacts,
                master_bullets=bullets,
            )

    async def discover_outreach(
        self,
        *,
        tracked_application_id: str,
        guidance: str | None = None,
        idempotency_key: str | None = None,
        correlation_id: str | None = None,
    ) -> OutreachDraft:
        """UC-017: Find <=5 public contacts and generate a truthful manual-send outreach draft."""
        self._require_feature_enabled()
        if idempotency_key and (cached := await self._repo.get_idempotent_draft(idempotency_key)):
            return cached
        app = await self._tracker_client.get_application(
            tracked_application_id, correlation_id=correlation_id
        )
        if app is None:
            raise DomainError(
                "APPLICATION_NOT_FOUND",
                f"Tracked application '{tracked_application_id}' was not found.",
                status_code=404,
            )
        bullets = await self._profile_client.get_master_bullets(correlation_id=correlation_id)
        contacts = await self._find_contacts_safely(app, correlation_id)
        msg = await self._draft_truthful_message(app, contacts, bullets, guidance, correlation_id)
        draft = OutreachDraft(
            id=new_uuid7(),
            tracked_application_id=app.id,
            contacts=contacts,
            draft_message=msg,
            sent_manually_at=None,
            created_at=self.now_utc(),
        )
        saved = await self._repo.create_draft(draft, idempotency_key=idempotency_key)
        if self._on_discover_completed is not None:
            self._on_discover_completed(len(saved.contacts) > 0)
        _logger.info(
            "outreach_draft_created",
            outreach_id=saved.id,
            tracked_application_id=saved.tracked_application_id,
            contact_count=len(saved.contacts),
            correlation_id=correlation_id,
        )
        return saved

    async def get_outreach(self, outreach_id: str) -> OutreachDraft:
        """API-014: Fetch an existing OutreachDraft by ID."""
        self._require_feature_enabled()
        draft = await self._repo.get_draft(outreach_id)
        if draft is None:
            raise DomainError(
                "OUTREACH_NOT_FOUND", f"Outreach draft '{outreach_id}' was not found.", 404
            )
        return draft

    async def update_outreach(
        self,
        outreach_id: str,
        *,
        draft_message: str | None = None,
        mark_sent_manually: bool = False,
        correlation_id: str | None = None,
    ) -> OutreachDraft:
        """UC-018: Edit outreach draft text and/or record manual send timestamp (BR-007)."""
        self._require_feature_enabled()
        existing = await self._repo.get_draft(outreach_id)
        if existing is None:
            raise DomainError(
                "OUTREACH_NOT_FOUND", f"Outreach draft '{outreach_id}' was not found.", 404
            )
        new_msg = (
            validate_draft_message(draft_message)
            if draft_message is not None
            else existing.draft_message
        )
        sent_at = self.now_utc() if mark_sent_manually else existing.sent_manually_at
        saved = await self._repo.update_draft(
            replace(existing, draft_message=new_msg, sent_manually_at=sent_at)
        )
        if mark_sent_manually and saved.sent_manually_at is not None:
            app = await self._tracker_client.get_application(
                saved.tracked_application_id, correlation_id=correlation_id
            )
            await self._tracker_client.log_manual_outreach_sent(
                saved.tracked_application_id,
                saved.sent_manually_at,
                saved.contacts,
                existing_notes=app.notes if app is not None else None,
                correlation_id=correlation_id,
            )
        _logger.info(
            "outreach_draft_updated",
            outreach_id=saved.id,
            marked_sent_manually=mark_sent_manually,
            correlation_id=correlation_id,
        )
        return saved

    async def delete_outreach(self, outreach_id: str, *, correlation_id: str | None = None) -> None:
        """UC-018: Discard an outreach draft with zero effect on TrackedApplication."""
        self._require_feature_enabled()
        if not await self._repo.delete_draft(outreach_id):
            raise DomainError(
                "OUTREACH_NOT_FOUND", f"Outreach draft '{outreach_id}' was not found.", 404
            )
        _logger.info(
            "outreach_draft_deleted", outreach_id=outreach_id, correlation_id=correlation_id
        )

    async def handle_event(
        self,
        *,
        event_id: str,
        event_type: str,
        correlation_id: str,
        payload: Mapping[str, Any],
    ) -> dict[str, str]:
        """Consume EVT-007 workspace clear idempotently even when feature flag is disabled."""
        del payload
        if await self._repo.has_processed_event(event_id):
            return {"status": "duplicate", "event_id": event_id}
        now = self.now_utc()
        if event_type == EVENT_DATA_CLEAR_REQUESTED:
            await self._repo.clear_all()
            await self._repo.mark_event_processed(event_id, event_type, now)
            _logger.info(
                "outreach_workspace_wiped", event_id=event_id, correlation_id=correlation_id
            )
            return {"status": "wiped", "event_id": event_id}
        await self._repo.mark_event_processed(event_id, event_type, now)
        return {"status": "ignored", "event_id": event_id}
