"""Reusable PORT-005 (`ContactFinder`) contract & adapter test suite (PH-16)."""

from __future__ import annotations

import io
from typing import Any

import httpx
import pytest
from jobgers_shared.core_ports import DictSecretStore
from jobgers_shared.errors import DomainError
from jobgers_shared.logging import configure_logging

from contracts.ports.protocols import ContactFinder, PublicContact
from services.outreach.adapters.contacts.fake_contact_finder import FakeContactFinder
from services.outreach.adapters.contacts.public_search_adapter import PublicSearchContactAdapter

_SEARCH_URL = "https://search.example.test/v1/contacts"
_SECRET_API_KEY = "outreach_secret_api_key_do_not_log_987"


def _sample_contacts(count: int, *, company: str = "PhonePe") -> list[dict[str, str]]:
    return [
        {
            "name": f"Engineering Manager {idx}",
            "title": f"Engineering Manager at {company}",
            "profile_url": f"https://www.linkedin.com/in/em-{idx}-{company.lower()}",
        }
        for idx in range(1, count + 1)
    ]


def _build_public_search_adapter(
    handler: Any,
    *,
    secret_store: DictSecretStore | None = None,
    search_url: str = _SEARCH_URL,
) -> PublicSearchContactAdapter:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return PublicSearchContactAdapter(
        search_url=search_url,
        secret_store=secret_store or DictSecretStore({"OUTREACH_CONTACT_API_KEY": _SECRET_API_KEY}),
        client=client,
    )


@pytest.fixture(params=["fake", "public_search"], ids=["fake", "public_search"])
def port005_adapter(request: pytest.FixtureRequest) -> ContactFinder:
    if request.param == "fake":
        return FakeContactFinder()

    def _handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"contacts": _sample_contacts(2, company="PhonePe")})

    return _build_public_search_adapter(_handler)


# ---------------------------------------------------------------------------
# PORT-005 Shared Contract Suite (FakeContactFinder + PublicSearchContactAdapter)
# ---------------------------------------------------------------------------


async def test_PORT_005_search_returns_valid_public_contacts(
    port005_adapter: ContactFinder,
) -> None:
    """PORT-005: Both FakeContactFinder and PublicSearchContactAdapter return <=5 PublicContacts."""
    contacts = await port005_adapter.find_hiring_managers(
        "PhonePe",
        "Senior Backend Engineer",
        "Bengaluru",
    )
    assert isinstance(contacts, list)
    assert 1 <= len(contacts) <= 5
    for contact in contacts:
        assert isinstance(contact, PublicContact)
        assert contact.name.strip() != ""
        assert contact.title.strip() != ""
        assert contact.profile_url.startswith(("http://", "https://"))


@pytest.mark.parametrize("mode", ["fake", "public_search"])
async def test_PORT_005_caps_results_at_five(mode: str) -> None:
    """PORT-005, FR-010: Never returns more than 5 public hiring manager contacts."""
    eight_raw = _sample_contacts(8, company="Swiggy")
    if mode == "fake":
        adapter: ContactFinder = FakeContactFinder(
            contacts=[PublicContact(**item) for item in eight_raw]
        )
    else:

        def _handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"contacts": eight_raw})

        adapter = _build_public_search_adapter(_handler)

    contacts = await adapter.find_hiring_managers("Swiggy", "Data Engineer", "Bengaluru")
    assert len(contacts) == 5
    assert [c.name for c in contacts] == [f"Engineering Manager {idx}" for idx in range(1, 6)]


@pytest.mark.parametrize("mode", ["fake", "public_search_empty", "public_search_404"])
async def test_PORT_005_empty_results_return_empty_list(mode: str) -> None:
    """PORT-005, FR-010.AC2: Empty responses and 404 return [] cleanly."""
    if mode == "fake":
        adapter: ContactFinder = FakeContactFinder(contacts=[])
    elif mode == "public_search_empty":

        def _empty_handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"contacts": []})

        adapter = _build_public_search_adapter(_empty_handler)
    else:

        def _not_found_handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(404, json={"detail": "No contacts"})

        adapter = _build_public_search_adapter(_not_found_handler)

    contacts = await adapter.find_hiring_managers("Zerodha", "Systems Engineer", "Bengaluru")
    assert contacts == []


# ---------------------------------------------------------------------------
# INT-006 PublicSearchContactAdapter & SEC-002/006 Security Tests
# ---------------------------------------------------------------------------


async def test_INT006_public_search_payload_shapes_headers_and_filtering() -> None:
    """INT-006: Sends auth/query params, accepts results/list JSON, filters invalid URLs."""
    captured_requests: list[httpx.Request] = []

    def _results_handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "name": "Ananya Rao",
                        "title": "Engineering Manager",
                        "url": "https://www.linkedin.com/in/ananya-rao",
                    },
                    {
                        "name": "Bad Scheme",
                        "title": "Manager",
                        "profile_url": "ftp://invalid.example/profile",
                    },
                    {
                        "name": "",
                        "title": "Missing Name",
                        "profile_url": "https://www.linkedin.com/in/missing",
                    },
                ]
            },
        )

    adapter = _build_public_search_adapter(_results_handler)
    contacts = await adapter.find_hiring_managers("PhonePe", "Backend Engineer", "Bengaluru")

    assert len(contacts) == 1
    assert contacts[0] == PublicContact(
        name="Ananya Rao",
        title="Engineering Manager",
        profile_url="https://www.linkedin.com/in/ananya-rao",
    )
    assert len(captured_requests) == 1
    req = captured_requests[0]
    assert req.headers.get("authorization") == f"Bearer {_SECRET_API_KEY}"
    assert "Jobgers-Personal" in req.headers.get("user-agent", "")
    assert req.url.params["company"] == "PhonePe"
    assert req.url.params["role"] == "Backend Engineer"
    assert req.url.params["location"] == "Bengaluru"
    assert req.url.params["limit"] == "5"

    # Also supports top-level JSON array and skips blank search_url/company cleanly
    def _list_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_sample_contacts(2, company="Cred"))

    list_adapter = _build_public_search_adapter(_list_handler)
    assert len(await list_adapter.find_hiring_managers("Cred", "SDE-2", "Bengaluru")) == 2

    unconfigured = _build_public_search_adapter(_list_handler, search_url="")
    assert await unconfigured.find_hiring_managers("Cred", "SDE-2", "Bengaluru") == []
    assert await list_adapter.find_hiring_managers("   ", "SDE-2", "Bengaluru") == []


async def test_INT006_timeout_http_error_and_zero_secret_pii_logging() -> None:
    """INT-006, SEC-002/006: Timeout/5xx/bad JSON raise typed errors with zero secret/PII logs."""
    log_stream = io.StringIO()
    configure_logging("outreach-port-contract-test", stream=log_stream)

    def _timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout(
            f"Timed out calling search with {_SECRET_API_KEY}",
            request=request,
        )

    timeout_adapter = _build_public_search_adapter(_timeout_handler)
    with pytest.raises(DomainError) as exc_timeout:
        await timeout_adapter.find_hiring_managers("PhonePe", "Backend Engineer", "Bengaluru")
    assert exc_timeout.value.code == "CONTACT_LOOKUP_UNAVAILABLE"
    assert exc_timeout.value.status_code == 503
    assert _SECRET_API_KEY not in str(exc_timeout.value)

    def _error_status_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, text=f"Upstream failure for {_SECRET_API_KEY}")

    status_adapter = _build_public_search_adapter(_error_status_handler)
    with pytest.raises(DomainError) as exc_502:
        await status_adapter.find_hiring_managers("PhonePe", "Backend Engineer", "Bengaluru")
    assert exc_502.value.code == "CONTACT_LOOKUP_UNAVAILABLE"
    assert exc_502.value.status_code == 503

    def _bad_json_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>not json</html>")

    json_adapter = _build_public_search_adapter(_bad_json_handler)
    with pytest.raises(DomainError) as exc_json:
        await json_adapter.find_hiring_managers("PhonePe", "Backend Engineer", "Bengaluru")
    assert exc_json.value.code == "CONTACT_LOOKUP_UNAVAILABLE"
    assert exc_json.value.status_code == 503

    logs = log_stream.getvalue()
    assert _SECRET_API_KEY not in logs
    assert "PhonePe" not in logs
    assert "Backend Engineer" not in logs


async def test_BR007_fake_contact_finder_phonepe_and_error_injection() -> None:
    """BR-007: FakeContactFinder returns 2 PhonePe managers and supports error injection."""
    finder = FakeContactFinder()
    contacts = await finder.find_hiring_managers("PhonePe", "Senior Backend Engineer", "Bengaluru")
    assert len(contacts) == 2
    assert all(c.profile_url.startswith("https://") for c in contacts)

    failing = FakeContactFinder(raise_error=TimeoutError("simulated timeout"))
    with pytest.raises(TimeoutError):
        await failing.find_hiring_managers("PhonePe", "Senior Backend Engineer", "Bengaluru")
