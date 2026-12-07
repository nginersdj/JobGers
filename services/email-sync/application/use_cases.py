"""Application use cases UC-012..UC-014 and EVT-007 handler for SVC-005 email-sync-service."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

from jobgers_shared.core_ports import Clock
from jobgers_shared.errors import DomainError
from jobgers_shared.ids import new_uuid7
from jobgers_shared.logging import get_logger
from jobgers_shared.outbox import EventBus, OutboxEvent
from services.email_sync.domain.classifier import LlmClassificationHint, classify_email_message
from services.email_sync.domain.entities import (
    DEFAULT_CONFIDENCE_THRESHOLD,
    EVENT_DATA_CLEAR_REQUESTED,
    EVENT_EMAIL_AMBIGUOUS_FLAGGED,
    EVENT_EMAIL_STATUS_DETECTED,
    EVENT_INTEGRATION_ISSUE,
    MAX_SENDER_LENGTH,
    MAX_SNIPPET_LENGTH,
    MAX_SUBJECT_LENGTH,
    VALID_ADAPTER_TYPES,
    AdapterType,
    DetectedStatus,
    EmailCheckSummary,
    EmailConnection,
    EmailScanEvent,
    PaginatedEmailEvents,
    ResolveAction,
    TrackedApplicationCandidate,
    normalize_utc,
    truncate_snippet,
)
from services.email_sync.domain.state_machines import (
    resolve_email_scan_event,
    transition_connection_status,
    validate_connection_transition,
    validate_email_review_transition,
)
from services.email_sync.ports.email_reader import (
    EmailAuthExpiredError,
    EmailHeader,
    EmailProviderUnreachableError,
    EmailReader,
    EmailSnippet,
)
from services.email_sync.ports.repository import EmailSyncRepository
from services.email_sync.ports.tracker_client import EmailLlmClassifier, TrackerClient

_logger = get_logger("email_sync.use_cases")

_DISCONNECTED_PLACEHOLDER_ID = "00000000-0000-0000-0000-000000000000"
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _format_iso_utc(dt: datetime) -> str:
    return normalize_utc(dt).strftime("%Y-%m-%dT%H:%M:%SZ")


class EmailSyncService:
    """Orchestrates UC-012, UC-013, UC-014, and EVT-007 workspace wipe for SVC-005."""

    def __init__(
        self,
        *,
        repo: EmailSyncRepository,
        clock: Clock,
        tracker_client: TrackerClient,
        event_bus: EventBus,
        email_reader: EmailReader | None = None,
        reader_factory: Callable[[EmailConnection], EmailReader] | None = None,
        llm_classifier: EmailLlmClassifier | None = None,
        lookback_days: int = 30,
        confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
        on_auto_matched: Callable[[], None] | None = None,
        on_ambiguous_flagged: Callable[[], None] | None = None,
        on_ignored: Callable[[], None] | None = None,
        on_auth_expired: Callable[[], None] | None = None,
    ) -> None:
        self._repo = repo
        self._clock = clock
        self._tracker_client = tracker_client
        self._event_bus = event_bus
        self._email_reader = email_reader
        self._reader_factory = reader_factory
        self._llm_classifier = llm_classifier
        self._lookback_days = lookback_days
        self._confidence_threshold = confidence_threshold
        self._on_auto_matched = on_auto_matched
        self._on_ambiguous_flagged = on_ambiguous_flagged
        self._on_ignored = on_ignored
        self._on_auth_expired = on_auth_expired

    def now_utc(self) -> datetime:
        """Return current normalized UTC timestamp."""
        return normalize_utc(self._clock.now_utc())

    async def check_ready(self) -> bool:
        """Return True if DB-005 is reachable."""
        return await self._repo.ping()

    def _resolve_reader(self, connection: EmailConnection) -> EmailReader:
        if self._email_reader is not None:
            return self._email_reader
        if self._reader_factory is not None:
            return self._reader_factory(connection)
        raise DomainError(
            "EMAIL_PROVIDER_UNREACHABLE",
            "No read-only email reader adapter is configured.",
            status_code=503,
        )

    async def _dispatch_outbox_best_effort(self, correlation_id: str) -> None:
        try:
            await self._event_bus.dispatch_pending()
        except Exception as exc:
            _logger.warning(
                "email_sync_outbox_dispatch_deferred",
                error=type(exc).__name__,
                correlation_id=correlation_id,
            )

    async def _emit_event(
        self,
        *,
        event_type: str,
        correlation_id: str,
        occurred_at: datetime,
        payload: dict[str, Any],
    ) -> None:
        evt_id = str(payload["event_id"])
        outbox_event = OutboxEvent(
            event_id=evt_id,
            event_type=event_type,
            correlation_id=correlation_id,
            occurred_at=occurred_at,
            payload=payload,
        )
        await self._repo.save_outbox_event(outbox_event)
        await self._event_bus.publish(outbox_event)

    async def _handle_auth_expired(
        self,
        connection: EmailConnection,
        *,
        correlation_id: str,
        now: datetime,
    ) -> None:
        expired_conn = transition_connection_status(connection, "Expired")
        await self._repo.save_connection(expired_conn)
        evt_id = new_uuid7()
        await self._emit_event(
            event_type=EVENT_INTEGRATION_ISSUE,
            correlation_id=correlation_id,
            occurred_at=now,
            payload={
                "event_id": evt_id,
                "correlation_id": correlation_id,
                "component": "email-sync-service",
                "target_name": connection.adapter_type,
                "reason": "Email authorization expired or failed; please reconnect.",
                "action_route": "/settings",
                "run_id": correlation_id,
            },
        )
        await self._dispatch_outbox_best_effort(correlation_id)
        if self._on_auth_expired is not None:
            self._on_auth_expired()
        _logger.warning(
            "email_sync_auth_expired",
            connection_id=connection.id,
            adapter_type=connection.adapter_type,
            correlation_id=correlation_id,
        )

    async def get_connection(self) -> EmailConnection:
        """UC-012 (`API-011`): Get current email connection or a Disconnected status snapshot."""
        existing = await self._repo.get_connection()
        if existing is not None:
            return existing
        return EmailConnection(
            id=_DISCONNECTED_PLACEHOLDER_ID,
            adapter_type="imap",
            email_address="",
            imap_host=None,
            status="Disconnected",
            last_checked_at=None,
        )

    async def configure_connection(
        self,
        *,
        adapter_type: AdapterType,
        email_address: str,
        imap_host: str | None = None,
        correlation_id: str | None = None,
    ) -> EmailConnection:
        """UC-012 (`API-011`): Verify read-only login and store non-secret connection config."""
        cid = correlation_id or new_uuid7()
        if adapter_type not in VALID_ADAPTER_TYPES:
            raise DomainError(
                "VALIDATION_ERROR",
                f"Unsupported adapter_type '{adapter_type}'.",
                status_code=422,
            )
        cleaned_email = email_address.strip()
        if not cleaned_email or not _EMAIL_RE.match(cleaned_email):
            raise DomainError(
                "VALIDATION_ERROR",
                "Provide a valid email_address.",
                status_code=422,
            )

        cleaned_host = (
            imap_host.strip() if isinstance(imap_host, str) and imap_host.strip() else None
        )
        existing = await self._repo.get_connection()
        validate_connection_transition(existing.status if existing else None, "Connected")

        candidate = EmailConnection(
            id=existing.id if existing is not None else new_uuid7(),
            adapter_type=adapter_type,
            email_address=cleaned_email,
            imap_host=cleaned_host,
            status="Connected",
            last_checked_at=existing.last_checked_at if existing is not None else None,
        )

        reader = self._resolve_reader(candidate)
        try:
            ok = await reader.test_connection()
        except EmailAuthExpiredError as exc:
            _logger.warning(
                "email_sync_connection_auth_failed",
                adapter_type=adapter_type,
                correlation_id=cid,
            )
            raise DomainError(
                "EMAIL_AUTH_EXPIRED",
                "Email authentication failed; verify your read-only credentials.",
                status_code=401,
            ) from exc
        except EmailProviderUnreachableError as exc:
            _logger.warning(
                "email_sync_provider_unreachable",
                adapter_type=adapter_type,
                correlation_id=cid,
            )
            raise DomainError(
                "EMAIL_PROVIDER_UNREACHABLE",
                "Email provider is unreachable; check host and network connectivity.",
                status_code=503,
            ) from exc

        if not ok:
            raise DomainError(
                "EMAIL_PROVIDER_UNREACHABLE",
                "Email provider connection test returned false.",
                status_code=503,
            )

        saved = await self._repo.save_connection(candidate)
        _logger.info(
            "email_sync_connection_configured",
            connection_id=saved.id,
            adapter_type=saved.adapter_type,
            status=saved.status,
            correlation_id=cid,
        )
        return saved

    async def disconnect_connection(
        self,
        *,
        correlation_id: str | None = None,
    ) -> EmailConnection:
        """UC-012 (`API-011`): Delete connection row (`DB-005`) and return Disconnected state."""
        cid = correlation_id or new_uuid7()
        deleted = await self._repo.delete_connection()
        if deleted is None:
            return await self.get_connection()

        validate_connection_transition(deleted.status, "Disconnected")
        _logger.info(
            "email_sync_connection_disconnected",
            connection_id=deleted.id,
            adapter_type=deleted.adapter_type,
            correlation_id=cid,
        )
        return replace(deleted, status="Disconnected")

    async def check_emails(
        self,
        *,
        correlation_id: str | None = None,
    ) -> EmailCheckSummary:
        """UC-013 (`API-011`): Scan inbox read-only, deduplicate, and classify with BR-006."""
        cid = correlation_id or new_uuid7()
        connection = await self._repo.get_connection()
        if connection is None or connection.status == "Disconnected":
            raise DomainError(
                "EMAIL_PROVIDER_UNREACHABLE",
                "No read-only email connection is configured.",
                status_code=503,
            )
        if connection.status == "Expired":
            raise DomainError(
                "EMAIL_AUTH_EXPIRED",
                "Email authorization expired; please reconnect in Settings.",
                status_code=401,
            )

        now = self.now_utc()
        since = now - timedelta(days=self._lookback_days)
        reader = self._resolve_reader(connection)

        try:
            headers = await reader.list_messages(since)
        except EmailAuthExpiredError as exc:
            await self._handle_auth_expired(connection, correlation_id=cid, now=now)
            raise DomainError(
                "EMAIL_AUTH_EXPIRED",
                "Email authorization expired or failed; please reconnect.",
                status_code=401,
            ) from exc
        except EmailProviderUnreachableError as exc:
            _logger.warning(
                "email_sync_check_unreachable",
                connection_id=connection.id,
                adapter_type=connection.adapter_type,
                correlation_id=cid,
            )
            raise DomainError(
                "EMAIL_PROVIDER_UNREACHABLE",
                "Email provider is unreachable; please retry later.",
                status_code=503,
            ) from exc

        seen_in_batch: set[str] = set()
        unseen_headers: list[EmailHeader] = []
        for header in sorted(headers, key=lambda h: normalize_utc(h.received_at)):
            msg_id = header.provider_message_id.strip()
            if not msg_id or msg_id in seen_in_batch:
                continue
            seen_in_batch.add(msg_id)
            if not await self._repo.has_message_id(msg_id):
                unseen_headers.append(header)

        snippets: list[EmailSnippet] = []
        if unseen_headers:
            try:
                for header in unseen_headers:
                    snippet_obj = await reader.get_snippet(header.provider_message_id)
                    snippets.append(snippet_obj)
            except EmailAuthExpiredError as exc:
                await self._handle_auth_expired(connection, correlation_id=cid, now=now)
                raise DomainError(
                    "EMAIL_AUTH_EXPIRED",
                    "Email authorization expired or failed; please reconnect.",
                    status_code=401,
                ) from exc
            except EmailProviderUnreachableError as exc:
                raise DomainError(
                    "EMAIL_PROVIDER_UNREACHABLE",
                    "Email provider became unreachable while reading snippets.",
                    status_code=503,
                ) from exc

        candidates: list[TrackedApplicationCandidate] = []
        if snippets:
            candidates = await self._tracker_client.list_active_applications(correlation_id=cid)

        candidate_by_id = {c.id: c for c in candidates}
        auto_updated = 0
        ambiguous_flagged = 0
        ignored = 0
        published_any = False

        for msg in snippets:
            minimized_snippet = truncate_snippet(msg.snippet, MAX_SNIPPET_LENGTH)
            clean_sender = msg.sender.strip()[:MAX_SENDER_LENGTH] or "unknown@unknown"
            clean_subject = msg.subject.strip()[:MAX_SUBJECT_LENGTH] or "(no subject)"
            received_utc = normalize_utc(msg.received_at)

            decision = classify_email_message(
                sender=clean_sender,
                subject=clean_subject,
                snippet=minimized_snippet,
                candidates=candidates,
                confidence_threshold=self._confidence_threshold,
            )

            if (
                self._llm_classifier is not None
                and decision.match_status == "NeedsReview"
                and len(decision.candidate_app_ids) == 1
            ):
                only_candidate = candidate_by_id.get(decision.candidate_app_ids[0])
                llm_candidates = [only_candidate] if only_candidate is not None else []
                llm_hint: LlmClassificationHint | None = None
                if llm_candidates:
                    llm_hint = await self._llm_classifier.classify_email(
                        sender=clean_sender,
                        subject=clean_subject,
                        snippet=minimized_snippet,
                        candidates=llm_candidates,
                    )
                if llm_hint is not None:
                    decision = classify_email_message(
                        sender=clean_sender,
                        subject=clean_subject,
                        snippet=minimized_snippet,
                        candidates=candidates,
                        confidence_threshold=self._confidence_threshold,
                        llm_hint=llm_hint,
                    )

            validate_email_review_transition(None, decision.match_status)
            scan_event = EmailScanEvent(
                id=new_uuid7(),
                provider_message_id=msg.provider_message_id.strip(),
                sender=clean_sender,
                subject=clean_subject,
                received_at=received_utc,
                snippet=minimized_snippet,
                detected_status=decision.detected_status,
                confidence_score=decision.confidence_score,
                match_status=decision.match_status,
                matched_application_id=decision.matched_application_id,
                candidate_company=decision.candidate_company,
                candidate_app_ids=decision.candidate_app_ids,
            )
            saved_event = await self._repo.save_scan_event(scan_event)

            if (
                saved_event.match_status == "AutoMatched"
                and saved_event.matched_application_id is not None
                and saved_event.detected_status is not None
            ):
                auto_updated += 1
                if self._on_auto_matched is not None:
                    self._on_auto_matched()
                matched_candidate = candidate_by_id.get(saved_event.matched_application_id)
                evt_id = new_uuid7()
                payload: dict[str, Any] = {
                    "event_id": evt_id,
                    "correlation_id": cid,
                    "tracked_application_id": saved_event.matched_application_id,
                    "new_status": saved_event.detected_status,
                    "email_date": _format_iso_utc(saved_event.received_at),
                    "subject": saved_event.subject,
                    "snippet": saved_event.snippet,
                    "manual": False,
                    "run_id": cid,
                }
                if matched_candidate is not None:
                    payload["company"] = matched_candidate.company
                    payload["role_title"] = matched_candidate.role_title
                    payload["old_status"] = matched_candidate.status
                await self._emit_event(
                    event_type=EVENT_EMAIL_STATUS_DETECTED,
                    correlation_id=cid,
                    occurred_at=now,
                    payload=payload,
                )
                published_any = True
            elif saved_event.match_status == "NeedsReview":
                ambiguous_flagged += 1
                if self._on_ambiguous_flagged is not None:
                    self._on_ambiguous_flagged()
                evt_id = new_uuid7()
                await self._emit_event(
                    event_type=EVENT_EMAIL_AMBIGUOUS_FLAGGED,
                    correlation_id=cid,
                    occurred_at=now,
                    payload={
                        "event_id": evt_id,
                        "correlation_id": cid,
                        "email_event_id": saved_event.id,
                        "sender": saved_event.sender,
                        "subject": saved_event.subject,
                        "candidate_company": saved_event.candidate_company or "Unknown Company",
                        "candidate_app_ids": list(saved_event.candidate_app_ids),
                    },
                )
                published_any = True
            else:
                ignored += 1
                if self._on_ignored is not None:
                    self._on_ignored()

        updated_connection = replace(connection, last_checked_at=now)
        await self._repo.save_connection(updated_connection)

        if published_any:
            await self._dispatch_outbox_best_effort(cid)

        _logger.info(
            "email_sync_check_completed",
            connection_id=connection.id,
            scanned_unseen=len(snippets),
            auto_updated=auto_updated,
            ambiguous_flagged=ambiguous_flagged,
            ignored=ignored,
            correlation_id=cid,
        )
        return EmailCheckSummary(
            auto_updated=auto_updated,
            ambiguous_flagged=ambiguous_flagged,
            ignored=ignored,
        )

    async def list_ambiguous(
        self,
        *,
        limit: int = 25,
        cursor: str | None = None,
    ) -> PaginatedEmailEvents:
        """UC-014 (`API-012`): Return paginated `NeedsReview` email scan events."""
        return await self._repo.list_ambiguous_events(limit=limit, cursor=cursor)

    async def resolve_ambiguous(
        self,
        event_id: str,
        *,
        action: ResolveAction,
        tracked_application_id: str | None = None,
        correlation_id: str | None = None,
    ) -> EmailScanEvent:
        """UC-014 (`API-012`): Assign an ambiguous email to a tracked application or dismiss it."""
        cid = correlation_id or new_uuid7()
        existing = await self._repo.get_scan_event(event_id)
        if existing is None:
            raise DomainError(
                "EMAIL_EVENT_NOT_FOUND",
                f"Email scan event '{event_id}' was not found.",
                status_code=404,
            )

        resolved = resolve_email_scan_event(
            existing,
            action=action,
            tracked_application_id=tracked_application_id,
        )
        saved = await self._repo.update_scan_event(resolved)

        if saved.match_status == "ManuallyAssigned" and saved.matched_application_id is not None:
            now = self.now_utc()
            effective_status: DetectedStatus = saved.detected_status or "UnderReview"
            evt_id = new_uuid7()
            await self._emit_event(
                event_type=EVENT_EMAIL_STATUS_DETECTED,
                correlation_id=cid,
                occurred_at=now,
                payload={
                    "event_id": evt_id,
                    "correlation_id": cid,
                    "tracked_application_id": saved.matched_application_id,
                    "new_status": effective_status,
                    "email_date": _format_iso_utc(saved.received_at),
                    "subject": saved.subject,
                    "snippet": saved.snippet,
                    "manual": True,
                    "run_id": cid,
                },
            )
            await self._dispatch_outbox_best_effort(cid)

        _logger.info(
            "email_sync_ambiguous_resolved",
            email_event_id=saved.id,
            match_status=saved.match_status,
            matched_application_id=saved.matched_application_id,
            correlation_id=cid,
        )
        return saved

    async def handle_event(
        self,
        *,
        event_id: str,
        event_type: str,
        correlation_id: str,
        payload: Mapping[str, Any],
    ) -> dict[str, str]:
        """Consume `EVT-007` (`workspace.data_clear_requested.v1`) idempotently."""
        del payload
        if await self._repo.is_event_processed(event_id):
            return {"status": "duplicate", "event_id": event_id}

        now = self.now_utc()
        if event_type == EVENT_DATA_CLEAR_REQUESTED:
            await self._repo.wipe_all()
            await self._repo.record_processed_event(event_id, event_type, now)
            _logger.info(
                "email_sync_workspace_wiped",
                event_id=event_id,
                correlation_id=correlation_id,
            )
            return {"status": "wiped", "event_id": event_id}

        await self._repo.record_processed_event(event_id, event_type, now)
        return {"status": "ignored", "event_id": event_id}
