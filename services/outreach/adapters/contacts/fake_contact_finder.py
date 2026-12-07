"""Deterministic PORT-005 ContactFinder test double (`FakeContactFinder`)."""

from __future__ import annotations

import re
from collections.abc import Sequence

from services.outreach.domain.entities import MAX_CONTACTS
from services.outreach.ports.contact_finder import PublicContact

_PHONEPE_CONTACTS: tuple[PublicContact, ...] = (
    PublicContact(
        name="Rohan Kulkarni",
        title="Engineering Manager, Payments Platform",
        profile_url="https://www.linkedin.com/in/rohan-kulkarni-phonepe-example",
    ),
    PublicContact(
        name="Ananya Deshmukh",
        title="Senior Engineering Manager, Core Systems",
        profile_url="https://www.linkedin.com/in/ananya-deshmukh-phonepe-example",
    ),
)


class FakeContactFinder:
    """Offline deterministic `PORT-005 ContactFinder` test double (BR-007 PhonePe fixture)."""

    def __init__(
        self,
        contacts: Sequence[PublicContact] | None = None,
        *,
        raise_error: Exception | None = None,
    ) -> None:
        self._contacts = tuple(contacts[:MAX_CONTACTS]) if contacts is not None else None
        self._raise_error = raise_error

    async def find_hiring_managers(
        self,
        company: str,
        role: str,
        location: str,
    ) -> list[PublicContact]:
        """Return deterministic public hiring manager contacts (capped at <= 5)."""
        del role, location
        if self._raise_error is not None:
            raise self._raise_error

        if self._contacts is not None:
            return list(self._contacts[:MAX_CONTACTS])

        clean_company = company.strip()
        if not clean_company:
            return []

        if clean_company.lower() == "phonepe":
            return list(_PHONEPE_CONTACTS)

        slug = re.sub(r"[^a-z0-9]+", "-", clean_company.lower()).strip("-") or "company"
        return [
            PublicContact(
                name="Priya Nair",
                title=f"Engineering Manager, {clean_company}",
                profile_url=f"https://www.linkedin.com/in/priya-nair-{slug}-example",
            )
        ]
