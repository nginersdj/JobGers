"""Reusable PORT-002 (`JobSource`) contract & adapter test suite (PH-06)."""

from __future__ import annotations

import io
import json
import ssl
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
from jobgers_shared.core_ports import DictSecretStore
from jobgers_shared.logging import configure_logging

from services.discovery.adapters.sources import (
    ApifyLinkedInAdapter,
    ApifyNaukriAdapter,
    AshbyApiAdapter,
    CareerPageHtmlAdapter,
    GreenhouseApiAdapter,
    LeverApiAdapter,
    SourceAdapterError,
    build_job_source_registry,
)
from services.discovery.adapters.sources._common import (
    USER_AGENT,
    PerHostRateLimiter,
    build_tls_context,
)
from services.discovery.domain.dedup import compute_composite_key, deduplicate_batch
from services.discovery.domain.entities import (
    JobSource,
    RawDiscoveredJob,
    SearchPreferences,
    SourceType,
)
from services.discovery.ports.job_source import (
    ALL_SOURCE_TYPES,
    JobSourcePort,
    JobSourceRegistry,
    RecordedFixtureJobSource,
    SourceFetchPermanentError,
)

FIXTURES_DIR = (
    Path(__file__).resolve().parents[3]
    / "services"
    / "discovery"
    / "tests"
    / "fixtures"
    / "sources"
)

_SECRET_APIFY_TOKEN = "apify_api_super_secret_token_999"
_CUSTOM_LINKEDIN_ACTOR = "custom-org/linkedin-jobs-actor-v2"
_CUSTOM_NAUKRI_ACTOR = "custom-org/naukri-jobs-actor-v2"


def _load_text(filename: str) -> str:
    return (FIXTURES_DIR / filename).read_text(encoding="utf-8")


def _load_json(filename: str) -> Any:
    return json.loads(_load_text(filename))


class _RecordedSleeper:
    """Instant async sleep double recording every requested backoff or rate-limit delay."""

    def __init__(self) -> None:
        self.delays: list[float] = []

    async def __call__(self, delay: float) -> None:
        self.delays.append(delay)


class _FakeClock:
    """Deterministic monotonic clock double for testing per-host rate limiting."""

    def __init__(self, initial: float = 100.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@dataclass(slots=True)
class _FakeDatasetPage:
    items: list[dict[str, Any]]


class _FakeDatasetClient:
    """In-memory Apify dataset double matching `dataset(ds_id).list_items(limit=...).items`."""

    def __init__(
        self,
        items: list[dict[str, Any]],
        recorded_limits: list[int | None],
    ) -> None:
        self._items = items
        self._recorded_limits = recorded_limits

    def list_items(self, *, limit: int | None = None, **_kwargs: Any) -> _FakeDatasetPage:
        self._recorded_limits.append(limit)
        if limit is None:
            return _FakeDatasetPage(items=list(self._items))
        return _FakeDatasetPage(items=list(self._items[:limit]))


class _FakeActorClient:
    """In-memory Apify actor double matching `actor(actor_id).call(...)`."""

    def __init__(
        self,
        *,
        dataset_id: str,
        status: str,
        error: Exception | None,
        recorded_calls: list[dict[str, Any]],
    ) -> None:
        self._dataset_id = dataset_id
        self._status = status
        self._error = error
        self._recorded_calls = recorded_calls

    def call(
        self,
        run_input: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        self._recorded_calls.append({"run_input": run_input, "kwargs": kwargs})
        if self._error is not None:
            raise self._error
        return {
            "id": "run-001",
            "status": self._status,
            "defaultDatasetId": self._dataset_id,
        }


class _FakeUserClient:
    """In-memory Apify user double matching `user('me').get()`."""

    def __init__(self, monthly_usage_usd: float, max_monthly_usage_usd: float) -> None:
        self._monthly_usage_usd = monthly_usage_usd
        self._max_monthly_usage_usd = max_monthly_usage_usd

    def get(self) -> dict[str, Any]:
        return {
            "monthlyUsageUsd": self._monthly_usage_usd,
            "maxMonthlyUsageUsd": self._max_monthly_usage_usd,
            "plan": {"maxMonthlyUsageUsd": self._max_monthly_usage_usd},
            "usage": {"monthlyUsageUsd": self._monthly_usage_usd},
        }


class _FakeApifyClient:
    """In-memory ApifyClient double capturing actor IDs, dataset limits, and usage."""

    def __init__(
        self,
        *,
        datasets: dict[str, list[dict[str, Any]]],
        dataset_by_actor: dict[str, str],
        status: str = "SUCCEEDED",
        monthly_usage_usd: float = 0.25,
        max_monthly_usage_usd: float = 5.0,
        error: Exception | None = None,
    ) -> None:
        self._datasets = datasets
        self._dataset_by_actor = dataset_by_actor
        self._status = status
        self._monthly_usage_usd = monthly_usage_usd
        self._max_monthly_usage_usd = max_monthly_usage_usd
        self._error = error
        self.called_actor_ids: list[str] = []
        self.actor_calls: list[dict[str, Any]] = []
        self.requested_limits: list[int | None] = []

    def actor(self, actor_id: str) -> _FakeActorClient:
        self.called_actor_ids.append(actor_id)
        dataset_id = self._dataset_by_actor.get(actor_id, "ds-default")
        return _FakeActorClient(
            dataset_id=dataset_id,
            status=self._status,
            error=self._error,
            recorded_calls=self.actor_calls,
        )

    def dataset(self, dataset_id: str) -> _FakeDatasetClient:
        return _FakeDatasetClient(
            items=self._datasets.get(dataset_id, []),
            recorded_limits=self.requested_limits,
        )

    def user(self, _user_id: str = "me") -> _FakeUserClient:
        return _FakeUserClient(self._monthly_usage_usd, self._max_monthly_usage_usd)


def _make_default_apify_factory(
    *,
    monthly_usage_usd: float = 0.25,
    max_monthly_usage_usd: float = 5.0,
    status: str = "SUCCEEDED",
    error: Exception | None = None,
    linkedin_items: list[dict[str, Any]] | None = None,
    naukri_items: list[dict[str, Any]] | None = None,
    seen_tokens: list[str] | None = None,
    created_clients: list[_FakeApifyClient] | None = None,
) -> Callable[[str], _FakeApifyClient]:
    li_data = (
        linkedin_items
        if linkedin_items is not None
        else cast(list[dict[str, Any]], _load_json("apify_linkedin.json"))
    )
    nk_data = (
        naukri_items
        if naukri_items is not None
        else cast(list[dict[str, Any]], _load_json("apify_naukri.json"))
    )

    def _factory(token: str) -> _FakeApifyClient:
        if seen_tokens is not None:
            seen_tokens.append(token)
        client = _FakeApifyClient(
            datasets={"ds-linkedin": li_data, "ds-naukri": nk_data, "ds-default": li_data},
            dataset_by_actor={
                _CUSTOM_LINKEDIN_ACTOR: "ds-linkedin",
                _CUSTOM_NAUKRI_ACTOR: "ds-naukri",
            },
            status=status,
            monthly_usage_usd=monthly_usage_usd,
            max_monthly_usage_usd=max_monthly_usage_usd,
            error=error,
        )
        if created_clients is not None:
            created_clients.append(client)
        return client

    return _factory


def _default_secret_store() -> DictSecretStore:
    return DictSecretStore(
        {
            "APIFY_API_TOKEN": _SECRET_APIFY_TOKEN,
            "APIFY_LINKEDIN_ACTOR_ID": _CUSTOM_LINKEDIN_ACTOR,
            "APIFY_NAUKRI_ACTOR_ID": _CUSTOM_NAUKRI_ACTOR,
        }
    )


def _build_fixture_transport(
    recorded_requests: list[httpx.Request] | None = None,
) -> httpx.MockTransport:
    greenhouse_payload = cast(dict[str, Any], _load_json("greenhouse_board.json"))
    lever_payload = cast(list[dict[str, Any]], _load_json("lever_board.json"))
    ashby_payload = cast(dict[str, Any], _load_json("ashby_board.json"))
    career_html = _load_text("career_page_jsonld.html")

    def _handler(request: httpx.Request) -> httpx.Response:
        if recorded_requests is not None:
            recorded_requests.append(request)

        url = str(request.url)
        host = request.url.host.lower()
        path = request.url.path.lower()
        segments = [seg for seg in path.split("/") if seg]

        if path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")

        if host == "boards-api.greenhouse.io" and "/jobs" in path:
            if path.endswith("/jobs"):
                return httpx.Response(200, json=greenhouse_payload)
            return httpx.Response(200, json=greenhouse_payload["jobs"][0])

        if host == "boards.greenhouse.io":
            return httpx.Response(
                200,
                text=(
                    "<html><body><h1>Senior Backend Engineer</h1>"
                    "<p>Build high-throughput payments APIs in Python and Go at Razorpay.</p>"
                    "</body></html>"
                ),
            )

        if host == "api.lever.co" and "/postings/" in path:
            if len(segments) >= 4:
                return httpx.Response(200, json=lever_payload[0])
            return httpx.Response(200, json=lever_payload)

        if host == "jobs.lever.co":
            return httpx.Response(
                200,
                text=(
                    "<html><body><h1>Senior Data Platform Engineer</h1>"
                    "<p>Own streaming data pipelines in Python and Kafka for India fintech.</p>"
                    "</body></html>"
                ),
            )

        if host == "api.ashbyhq.com" and "/job-board/" in path:
            return httpx.Response(200, json=ashby_payload)

        if host == "jobs.ashbyhq.com":
            return httpx.Response(
                200,
                text=(
                    "<html><body><h1>Senior Full-Stack Engineer</h1>"
                    "<p>Build investing workflows in Python, FastAPI, and React.</p>"
                    "</body></html>"
                ),
            )

        if host == "zerodha.com" and path.startswith("/careers/jobs/"):
            return httpx.Response(
                200,
                text=(
                    "<html><body><main><h1>Senior Systems Engineer</h1>"
                    "<p>Design ultra-low-latency order routing and market data services.</p>"
                    "</main></body></html>"
                ),
            )

        if host == "zerodha.com" and path.rstrip("/") == "/careers":
            return httpx.Response(200, text=career_html)

        return httpx.Response(404, json={"error": f"Unmocked URL: {url}"})

    return httpx.MockTransport(_handler)


def _sample_source(source_type: SourceType) -> JobSource:
    sources: dict[SourceType, JobSource] = {
        "apify_linkedin": JobSource(
            id="src-li-1",
            source_type="apify_linkedin",
            company_name="LinkedIn India",
            source_url="https://www.linkedin.com/jobs",
        ),
        "apify_naukri": JobSource(
            id="src-nk-1",
            source_type="apify_naukri",
            company_name="Naukri India",
            source_url="https://www.naukri.com/jobs-in-bengaluru",
        ),
        "greenhouse": JobSource(
            id="src-gh-1",
            source_type="greenhouse",
            company_name="Razorpay",
            source_url="https://boards.greenhouse.io/razorpay",
        ),
        "lever": JobSource(
            id="src-lv-1",
            source_type="lever",
            company_name="CRED",
            source_url="https://jobs.lever.co/cred",
        ),
        "ashby": JobSource(
            id="src-as-1",
            source_type="ashby",
            company_name="Groww",
            source_url="https://jobs.ashbyhq.com/groww",
        ),
        "career_page": JobSource(
            id="src-cp-1",
            source_type="career_page",
            company_name="Zerodha",
            source_url="https://zerodha.com/careers",
        ),
    }
    return sources[source_type]


def _default_preferences() -> SearchPreferences:
    return SearchPreferences(
        target_titles=(
            "Backend Engineer",
            "Software Engineer",
            "Platform Engineer",
            "Full-Stack Engineer",
            "Systems Engineer",
            "Python Engineer",
            "Infrastructure Engineer",
            "Cloud Architect",
            "Tech Lead",
        ),
        cities=("Bengaluru", "Hyderabad"),
        remote_india=True,
        experience_level="Senior",
        min_salary_inr=2_500_000,
    )


def _build_real_adapter(
    source_type: SourceType,
    *,
    transport: httpx.MockTransport | None = None,
    sleep_fn: _RecordedSleeper | None = None,
    rate_limiter: PerHostRateLimiter | None = None,
    secret_store: DictSecretStore | None = None,
    client_factory: Callable[[str], _FakeApifyClient] | None = None,
    on_credit_warning: Callable[[float], None] | None = None,
) -> JobSourcePort:
    sleeper = sleep_fn or _RecordedSleeper()
    mock_transport = transport or _build_fixture_transport()
    store = secret_store or _default_secret_store()
    factory = client_factory or _make_default_apify_factory()

    if source_type == "apify_linkedin":
        return ApifyLinkedInAdapter(
            secret_store=store,
            client_factory=factory,
            sleep_fn=sleeper,
            on_credit_warning=on_credit_warning,
        )
    if source_type == "apify_naukri":
        return ApifyNaukriAdapter(
            secret_store=store,
            client_factory=factory,
            sleep_fn=sleeper,
            on_credit_warning=on_credit_warning,
        )
    if source_type == "greenhouse":
        return GreenhouseApiAdapter(
            transport=mock_transport,
            rate_limiter=rate_limiter,
            sleep_fn=sleeper,
        )
    if source_type == "lever":
        return LeverApiAdapter(
            transport=mock_transport,
            rate_limiter=rate_limiter,
            sleep_fn=sleeper,
        )
    if source_type == "ashby":
        return AshbyApiAdapter(
            transport=mock_transport,
            rate_limiter=rate_limiter,
            sleep_fn=sleeper,
        )
    return CareerPageHtmlAdapter(
        transport=mock_transport,
        rate_limiter=rate_limiter,
        sleep_fn=sleeper,
    )


_CONTRACT_CASES: list[tuple[str, SourceType]] = [
    *((f"fake:{st}", st) for st in sorted(ALL_SOURCE_TYPES)),
    *((f"real:{st}", st) for st in sorted(ALL_SOURCE_TYPES)),
]


@pytest.fixture(params=_CONTRACT_CASES, ids=[case[0] for case in _CONTRACT_CASES])
def port002_adapter_and_source(
    request: pytest.FixtureRequest,
) -> tuple[JobSourcePort, JobSource, SearchPreferences]:
    mode_and_type = cast(tuple[str, SourceType], request.param)
    mode, source_type = mode_and_type
    source = _sample_source(source_type)
    prefs = _default_preferences()

    if mode.startswith("fake:"):
        return RecordedFixtureJobSource(), source, prefs
    return _build_real_adapter(source_type), source, prefs


# ---------------------------------------------------------------------------
# PORT-002 Shared Contract Suite (Fake + All 6 Real Adapters)
# ---------------------------------------------------------------------------


async def test_PORT_002_search_returns_valid_raw_jobs(
    port002_adapter_and_source: tuple[JobSourcePort, JobSource, SearchPreferences],
) -> None:
    adapter, source, prefs = port002_adapter_and_source
    assert source.source_type in adapter.source_types

    jobs = await adapter.search(source, prefs)
    assert isinstance(jobs, list)
    assert len(jobs) >= 1

    for job in jobs:
        assert isinstance(job, RawDiscoveredJob)
        assert job.source_type == source.source_type
        assert job.source_id == source.id
        assert job.title.strip() != ""
        assert job.company.strip() != ""
        assert job.location_india.strip() != ""
        assert job.job_url.startswith(("http://", "https://"))
        assert job.description_text is not None
        assert job.description_text.strip() != ""
        if job.salary_inr_min is not None:
            assert isinstance(job.salary_inr_min, int)
            assert job.salary_inr_min > 0
        if job.salary_inr_max is not None:
            assert isinstance(job.salary_inr_max, int)
            assert job.salary_inr_max >= (job.salary_inr_min or 0)


async def test_PORT_002_registry_resolves_all_six_sources() -> None:
    sleeper = _RecordedSleeper()
    registry = build_job_source_registry(
        secret_store=_default_secret_store(),
        transport=_build_fixture_transport(),
        apify_client_factory=_make_default_apify_factory(),
        sleep_fn=sleeper,
    )

    assert isinstance(registry, JobSourceRegistry)
    assert registry.supported_types() == ALL_SOURCE_TYPES

    for source_type in ALL_SOURCE_TYPES:
        adapter = registry.resolve(source_type)
        assert source_type in adapter.source_types
        jobs = await adapter.search(_sample_source(source_type), _default_preferences())
        assert len(jobs) >= 1
        assert all(job.source_type == source_type for job in jobs)


async def test_PORT_002_source_isolation_across_sequential_searches() -> None:
    sleeper = _RecordedSleeper()
    adapter = GreenhouseApiAdapter(transport=_build_fixture_transport(), sleep_fn=sleeper)

    src_one = JobSource(
        id="src-gh-one",
        source_type="greenhouse",
        company_name="Razorpay",
        source_url="https://boards.greenhouse.io/razorpay",
    )
    src_two = JobSource(
        id="src-gh-two",
        source_type="greenhouse",
        company_name="Razorpay India",
        source_url="https://boards.greenhouse.io/razorpay",
    )
    prefs = _default_preferences()

    first = await adapter.search(src_one, prefs)
    second = await adapter.search(src_two, prefs)
    assert first and second
    assert all(job.source_id == "src-gh-one" for job in first)
    assert all(job.source_id == "src-gh-two" for job in second)


async def test_EC_002_cross_source_dedup_compatibility() -> None:
    linkedin_adapter = _build_real_adapter("apify_linkedin")
    greenhouse_adapter = _build_real_adapter("greenhouse")
    prefs = _default_preferences()

    li_jobs = await linkedin_adapter.search(_sample_source("apify_linkedin"), prefs)
    gh_jobs = await greenhouse_adapter.search(_sample_source("greenhouse"), prefs)

    li_razorpay = next(j for j in li_jobs if "razorpay" in j.company.lower())
    gh_razorpay = next(j for j in gh_jobs if j.title == "Senior Backend Engineer")
    assert compute_composite_key(
        li_razorpay.company, li_razorpay.title, li_razorpay.location_india
    ) == compute_composite_key(gh_razorpay.company, gh_razorpay.title, gh_razorpay.location_india)

    deduped = deduplicate_batch(li_jobs + gh_jobs)
    razorpay_senior = [
        job
        for job in deduped
        if "razorpay" in job.company.lower() and job.title == "Senior Backend Engineer"
    ]
    assert len(razorpay_senior) == 1
    assert razorpay_senior[0].source_type == "greenhouse"


# ---------------------------------------------------------------------------
# FR-002: validate(source) & read_description(url) across adapters
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("source_type", sorted(ALL_SOURCE_TYPES))
async def test_FR_002_adapters_validate_and_read_description(source_type: SourceType) -> None:
    adapter: Any = _build_real_adapter(source_type)
    valid_source = _sample_source(source_type)

    assert await adapter.validate(valid_source) is True

    wrong_type: SourceType = "lever" if source_type != "lever" else "greenhouse"
    mismatched_source = JobSource(
        id="src-bad-type",
        source_type=wrong_type,
        company_name="Mismatch",
        source_url=valid_source.source_url,
    )
    assert await adapter.validate(mismatched_source) is False

    bad_url_source = JobSource(
        id="src-bad-url",
        source_type=source_type,
        company_name="Invalid",
        source_url="ftp://not-http.example.com/jobs",
    )
    assert await adapter.validate(bad_url_source) is False

    jobs = await adapter.search(valid_source, _default_preferences())
    assert len(jobs) >= 1
    description = await adapter.read_description(jobs[0].job_url)
    assert isinstance(description, str)
    if source_type in {"apify_linkedin", "apify_naukri"}:
        # NFR-007: Apify adapters never directly scrape LinkedIn/Naukri pages.
        assert description == ""
    else:
        assert description.strip() != ""


async def test_FR_002_apify_validate_requires_token_and_actor_id() -> None:
    empty_store = DictSecretStore({})
    li_adapter = ApifyLinkedInAdapter(
        secret_store=empty_store,
        client_factory=_make_default_apify_factory(),
        sleep_fn=_RecordedSleeper(),
    )
    nk_adapter = ApifyNaukriAdapter(
        secret_store=empty_store,
        client_factory=_make_default_apify_factory(),
        sleep_fn=_RecordedSleeper(),
    )

    assert await li_adapter.validate(_sample_source("apify_linkedin")) is False
    assert await nk_adapter.validate(_sample_source("apify_naukri")) is False


# ---------------------------------------------------------------------------
# NFR-007 & INT-004: Career Page Politeness, Robots.txt, Wall Skips & Fallback
# ---------------------------------------------------------------------------


async def test_NFR007_career_page_respects_robots_txt() -> None:
    requested_urls: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        requested_urls.append(str(request.url))
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /careers\n")
        return httpx.Response(200, text=_load_text("career_page_jsonld.html"))

    adapter = CareerPageHtmlAdapter(
        transport=httpx.MockTransport(_handler),
        sleep_fn=_RecordedSleeper(),
    )
    source = _sample_source("career_page")
    jobs = await adapter.search(source, _default_preferences())

    assert jobs == []
    assert any(url.endswith("/robots.txt") for url in requested_urls)
    assert not any("/careers" in url for url in requested_urls)


@pytest.mark.parametrize(
    "wall_case",
    [
        ("http_401", 401, "<html><body>Unauthorized</body></html>"),
        ("http_403", 403, "<html><body>Forbidden</body></html>"),
        (
            "login_form",
            200,
            "<html><head><title>Sign In</title></head><body>"
            '<form action="/login" method="post">'
            '<input type="email" name="email" />'
            '<input type="password" name="password" />'
            "<button>Log in to view jobs</button></form></body></html>",
        ),
        (
            "captcha_wall",
            200,
            "<html><head><title>Just a moment...</title></head><body>"
            '<div class="g-recaptcha" data-sitekey="abc">Verify you are human (CAPTCHA)</div>'
            "</body></html>",
        ),
    ],
    ids=["http_401", "http_403", "login_form", "captcha_wall"],
)
async def test_NFR_007_career_page_skips_login_and_captcha_walls(
    wall_case: tuple[str, int, str],
) -> None:
    _label, status_code, body = wall_case
    observed_headers: list[dict[str, str]] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        observed_headers.append({k.lower(): v for k, v in request.headers.items()})
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        return httpx.Response(status_code, text=body)

    adapter = CareerPageHtmlAdapter(
        transport=httpx.MockTransport(_handler),
        sleep_fn=_RecordedSleeper(),
    )
    jobs = await adapter.search(_sample_source("career_page"), _default_preferences())

    assert jobs == []
    assert observed_headers
    for headers in observed_headers:
        assert "authorization" not in headers
        assert "cookie" not in headers
        assert USER_AGENT in headers.get("user-agent", "")


async def test_NFR_007_career_page_html_fallback_when_no_jsonld() -> None:
    html_without_jsonld = """
    <!DOCTYPE html>
    <html lang="en">
      <head><title>Acme India Careers</title></head>
      <body>
        <main>
          <section class="open-roles">
            <article class="job-card">
              <a href="/careers/jobs/senior-python-engineer">
                <h2>Senior Python Engineer</h2>
              </a>
              <span class="location">Bengaluru</span>
            </article>
            <article class="job-card">
              <a href="https://acme.in/careers/jobs/staff-sre">
                <h2>Staff Backend Engineer</h2>
              </a>
              <span class="location">Remote (India)</span>
            </article>
          </section>
        </main>
      </body>
    </html>
    """

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        return httpx.Response(200, text=html_without_jsonld)

    adapter = CareerPageHtmlAdapter(
        transport=httpx.MockTransport(_handler),
        sleep_fn=_RecordedSleeper(),
    )
    source = JobSource(
        id="src-cp-fallback",
        source_type="career_page",
        company_name="Acme India",
        source_url="https://acme.in/careers",
    )
    jobs = await adapter.search(source, _default_preferences())

    assert len(jobs) >= 1
    assert all(job.source_type == "career_page" for job in jobs)
    assert all(job.source_id == "src-cp-fallback" for job in jobs)
    assert any("Senior Python Engineer" in job.title for job in jobs)
    assert all(job.job_url.startswith("https://acme.in/") for job in jobs)


# ---------------------------------------------------------------------------
# RISK-001 / RISK-T01 / SEC-006 / INT-002: Apify Timeout, Secrets & Caps
# ---------------------------------------------------------------------------


async def test_RISK001_apify_timeout_raises_typed_error() -> None:
    log_stream = io.StringIO()
    configure_logging("discovery-test", stream=log_stream)

    store = _default_secret_store()
    timeout_factory = _make_default_apify_factory(
        error=TimeoutError(f"Actor run timed out using token={_SECRET_APIFY_TOKEN}")
    )
    adapter = ApifyLinkedInAdapter(
        secret_store=store,
        client_factory=timeout_factory,
        max_retries=1,
        sleep_fn=_RecordedSleeper(),
    )

    with pytest.raises(SourceAdapterError) as exc_info:
        await adapter.search(_sample_source("apify_linkedin"), _default_preferences())

    assert _SECRET_APIFY_TOKEN not in str(exc_info.value)
    assert _SECRET_APIFY_TOKEN not in log_stream.getvalue()

    failed_status_factory = _make_default_apify_factory(status="TIMED-OUT")
    naukri_adapter = ApifyNaukriAdapter(
        secret_store=store,
        client_factory=failed_status_factory,
        max_retries=1,
        sleep_fn=_RecordedSleeper(),
    )
    with pytest.raises(SourceAdapterError) as nk_exc:
        await naukri_adapter.search(_sample_source("apify_naukri"), _default_preferences())

    assert _SECRET_APIFY_TOKEN not in str(nk_exc.value)
    assert _SECRET_APIFY_TOKEN not in log_stream.getvalue()


async def test_RISK001_apify_uses_config_actor_ids_caps_30_and_warns_80pct() -> None:
    over_cap_items = [
        {
            "id": f"li-cap-{idx}",
            "title": f"Senior Backend Engineer {idx}",
            "companyName": f"IndiaTech {idx}",
            "location": "Bengaluru",
            "jobUrl": f"https://www.linkedin.com/jobs/view/9900{idx}",
            "salary": "₹35,00,000 - ₹45,00,000",
            "descriptionText": f"Backend role {idx} in Bengaluru.",
        }
        for idx in range(45)
    ]
    created_clients: list[_FakeApifyClient] = []
    warnings: list[float] = []

    factory = _make_default_apify_factory(
        monthly_usage_usd=4.25,
        max_monthly_usage_usd=5.0,
        linkedin_items=over_cap_items,
        created_clients=created_clients,
    )
    adapter = ApifyLinkedInAdapter(
        secret_store=_default_secret_store(),
        client_factory=factory,
        sleep_fn=_RecordedSleeper(),
        on_credit_warning=warnings.append,
    )

    jobs = await adapter.search(_sample_source("apify_linkedin"), _default_preferences())

    assert len(jobs) == 30
    assert created_clients
    assert created_clients[0].called_actor_ids == [_CUSTOM_LINKEDIN_ACTOR]
    assert created_clients[0].requested_limits == [30]
    assert len(warnings) == 1
    assert warnings[0] >= 0.80


async def test_SEC_006_apify_naukri_reads_custom_actor_id_and_zero_live_calls() -> None:
    seen_tokens: list[str] = []
    created_clients: list[_FakeApifyClient] = []
    factory = _make_default_apify_factory(
        seen_tokens=seen_tokens,
        created_clients=created_clients,
    )
    adapter = ApifyNaukriAdapter(
        secret_store=_default_secret_store(),
        client_factory=factory,
        sleep_fn=_RecordedSleeper(),
    )

    jobs = await adapter.search(_sample_source("apify_naukri"), _default_preferences())
    assert len(jobs) == 3
    assert seen_tokens == [_SECRET_APIFY_TOKEN]
    assert created_clients[0].called_actor_ids == [_CUSTOM_NAUKRI_ACTOR]


# ---------------------------------------------------------------------------
# EC-001, SEC-003, INT-003: ATS 429 Backoff, 404 Permanent, TLS & Rate Limits
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("ats_type", ["greenhouse", "lever", "ashby"])
async def test_EC_001_ats_429_backoff_and_permanent_404(ats_type: SourceType) -> None:
    fixture_by_type: dict[str, Any] = {
        "greenhouse": _load_json("greenhouse_board.json"),
        "lever": _load_json("lever_board.json"),
        "ashby": _load_json("ashby_board.json"),
    }
    source = _sample_source(ats_type)
    prefs = _default_preferences()

    # 1. 429 twice with Retry-After -> backoff via sleep_fn -> 200 recovery
    attempts = 0

    def _retry_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts <= 2:
            return httpx.Response(429, headers={"Retry-After": "1"}, json={"error": "rate limit"})
        return httpx.Response(200, json=fixture_by_type[ats_type])

    retry_sleeper = _RecordedSleeper()
    retry_adapter = _build_real_adapter(
        ats_type,
        transport=httpx.MockTransport(_retry_handler),
        rate_limiter=PerHostRateLimiter(0.0, sleep_fn=retry_sleeper),
        sleep_fn=retry_sleeper,
    )
    jobs = await retry_adapter.search(source, prefs)

    assert len(jobs) >= 1
    assert attempts == 3
    assert len(retry_sleeper.delays) == 2
    assert all(delay >= 1.0 for delay in retry_sleeper.delays)

    # 2. 404 raises SourceFetchPermanentError immediately with zero retry sleeps
    not_found_calls = 0

    def _404_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal not_found_calls
        not_found_calls += 1
        return httpx.Response(404, json={"error": "board not found"})

    perm_sleeper = _RecordedSleeper()
    perm_adapter = _build_real_adapter(
        ats_type,
        transport=httpx.MockTransport(_404_handler),
        rate_limiter=PerHostRateLimiter(0.0, sleep_fn=perm_sleeper),
        sleep_fn=perm_sleeper,
    )
    with pytest.raises(SourceFetchPermanentError):
        await perm_adapter.search(source, prefs)
    assert not_found_calls == 1
    assert perm_sleeper.delays == []

    # 3. Persistent 503 exhausts retries and raises SourceAdapterError
    err_sleeper = _RecordedSleeper()
    err_adapter = _build_real_adapter(
        ats_type,
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(503, json={"error": "unavailable"})
        ),
        rate_limiter=PerHostRateLimiter(0.0, sleep_fn=err_sleeper),
        sleep_fn=err_sleeper,
    )
    with pytest.raises(SourceAdapterError):
        await err_adapter.search(source, prefs)
    assert len(err_sleeper.delays) == 3


async def test_SEC_003_tls_context_and_user_agent_and_rate_limits() -> None:
    tls_ctx = build_tls_context()
    assert isinstance(tls_ctx, ssl.SSLContext)
    assert tls_ctx.minimum_version == ssl.TLSVersion.TLSv1_2

    # Verify ATS 1 req/s spacing + User-Agent header
    ats_clock = _FakeClock(100.0)
    ats_sleeper = _RecordedSleeper()
    ats_requests: list[httpx.Request] = []
    greenhouse_payload = _load_json("greenhouse_board.json")

    def _gh_handler(request: httpx.Request) -> httpx.Response:
        ats_requests.append(request)
        return httpx.Response(200, json=greenhouse_payload)

    gh_adapter = GreenhouseApiAdapter(
        transport=httpx.MockTransport(_gh_handler),
        rate_limiter=PerHostRateLimiter(1.0, clock_fn=ats_clock, sleep_fn=ats_sleeper),
        sleep_fn=ats_sleeper,
    )
    gh_source = _sample_source("greenhouse")
    prefs = _default_preferences()

    await gh_adapter.search(gh_source, prefs)
    ats_clock.advance(0.25)
    await gh_adapter.search(gh_source, prefs)

    assert len(ats_requests) == 2
    assert all(req.headers.get("user-agent") == USER_AGENT for req in ats_requests)
    assert ats_sleeper.delays == [pytest.approx(0.75)]

    # Verify CareerPage 1 req/2s spacing + User-Agent header
    cp_clock = _FakeClock(200.0)
    cp_sleeper = _RecordedSleeper()
    cp_requests: list[httpx.Request] = []

    def _cp_handler(request: httpx.Request) -> httpx.Response:
        cp_requests.append(request)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        return httpx.Response(200, text=_load_text("career_page_jsonld.html"))

    cp_adapter = CareerPageHtmlAdapter(
        transport=httpx.MockTransport(_cp_handler),
        rate_limiter=PerHostRateLimiter(2.0, clock_fn=cp_clock, sleep_fn=cp_sleeper),
        sleep_fn=cp_sleeper,
    )
    await cp_adapter.search(_sample_source("career_page"), prefs)

    # /robots.txt + /careers on the same host at identical clock -> 2.0s rate-limit wait
    assert len(cp_requests) == 2
    assert all(req.headers.get("user-agent") == USER_AGENT for req in cp_requests)
    assert cp_sleeper.delays == [pytest.approx(2.0)]
