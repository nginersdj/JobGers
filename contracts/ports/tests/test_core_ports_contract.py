"""Reusable PORT-007 (`Clock`, `Storage`, `SecretStore`) contract test suite."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from jobgers_shared.core_ports import (
    Clock,
    DictSecretStore,
    DotEnvSecretStore,
    FrozenClock,
    LocalFsStorage,
    SecretStore,
    Storage,
    SystemClock,
    TempStorage,
)
from jobgers_shared.errors import DomainError

# ---------------------------------------------------------------------------
# Clock contract (`SystemClock` & `FrozenClock`)
# ---------------------------------------------------------------------------


@pytest.fixture(params=["system", "frozen"])
def clock_impl(request: pytest.FixtureRequest) -> Clock:
    if request.param == "system":
        return SystemClock()
    return FrozenClock(datetime(2026, 3, 1, 12, 0, 0, tzinfo=UTC))


def test_PORT007_clock_returns_utc_aware_datetime(clock_impl: Clock) -> None:
    now = clock_impl.now_utc()
    assert isinstance(now, datetime)
    assert now.tzinfo == UTC


def test_PORT007_frozen_clock_advance_set_and_timezone_normalization() -> None:
    ist = timezone(timedelta(hours=5, minutes=30))
    clock = FrozenClock(datetime(2026, 3, 1, 17, 30, 0, tzinfo=ist))
    assert clock.now_utc() == datetime(2026, 3, 1, 12, 0, 0, tzinfo=UTC)

    clock.advance(seconds=30, minutes=1, hours=2, days=14)
    assert clock.now_utc() == datetime(2026, 3, 15, 14, 1, 30, tzinfo=UTC)

    clock.set(datetime(2026, 4, 1, 0, 0, 0))
    assert clock.now_utc() == datetime(2026, 4, 1, 0, 0, 0, tzinfo=UTC)


# ---------------------------------------------------------------------------
# Storage contract (`LocalFsStorage` & `TempStorage`)
# ---------------------------------------------------------------------------


@pytest.fixture(params=["local_fs", "temp"])
def storage_impl(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Storage]:
    if request.param == "local_fs":
        yield LocalFsStorage(tmp_path / "blobs", max_bytes=128)
        return

    temp = TempStorage(max_bytes=128)
    try:
        yield temp
    finally:
        temp.cleanup()


def test_PORT007_storage_save_read_delete_roundtrip(storage_impl: Storage) -> None:
    saved_path = storage_impl.save_blob("resumes/aarav/pack.pdf", b"%PDF-1.4\nhello")
    assert saved_path == "resumes/aarav/pack.pdf"
    assert storage_impl.read_blob(saved_path) == b"%PDF-1.4\nhello"
    assert storage_impl.delete_blob(saved_path) is True
    assert storage_impl.delete_blob(saved_path) is False


def test_PORT007_storage_read_missing_raises_404(storage_impl: Storage) -> None:
    with pytest.raises(DomainError) as exc_info:
        storage_impl.read_blob("missing/file.pdf")
    assert exc_info.value.code == "BLOB_NOT_FOUND"
    assert exc_info.value.status_code == 404


def test_PORT007_storage_delete_all_removes_nested_files(storage_impl: Storage) -> None:
    assert storage_impl.delete_all() == 0
    storage_impl.save_blob("top.txt", b"1")
    storage_impl.save_blob("a/b/c.txt", b"23")
    removed = storage_impl.delete_all()
    assert removed == 2
    with pytest.raises(DomainError) as exc_info:
        storage_impl.read_blob("top.txt")
    assert exc_info.value.code == "BLOB_NOT_FOUND"


@pytest.mark.parametrize(
    "bad_path",
    [
        "",
        "../outside.txt",
        "nested/../../escape.txt",
        "/etc/passwd",
        "bad\x00path.txt",
        ".",
    ],
)
def test_SEC007_storage_blocks_path_traversal_and_invalid_paths(
    storage_impl: Storage,
    bad_path: str,
) -> None:
    with pytest.raises(DomainError) as exc_info:
        storage_impl.save_blob(bad_path, b"payload")
    assert exc_info.value.code == "INVALID_PATH"
    assert exc_info.value.status_code == 400


def test_SEC007_storage_enforces_max_bytes_cap(storage_impl: Storage) -> None:
    exact = b"x" * 128
    assert storage_impl.save_blob("exact.bin", exact) == "exact.bin"

    oversized = b"x" * 129
    with pytest.raises(DomainError) as exc_info:
        storage_impl.save_blob("too-big.bin", oversized)
    assert exc_info.value.code == "FILE_TOO_LARGE"
    assert exc_info.value.status_code == 413


# ---------------------------------------------------------------------------
# SecretStore contract (`DotEnvSecretStore` & `DictSecretStore`)
# ---------------------------------------------------------------------------


@pytest.fixture(params=["dotenv", "dict"])
def secret_store_impl(request: pytest.FixtureRequest, tmp_path: Path) -> SecretStore:
    if request.param == "dict":
        return DictSecretStore({"AI_API_KEY": "secret-from-store", "IMAP_APP_PASSWORD": "app-pw"})

    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "# Comment line",
                "AI_API_KEY='secret-from-store'",
                'export IMAP_APP_PASSWORD="app-pw"',
                "MALFORMED_LINE_WITHOUT_EQUALS",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return DotEnvSecretStore(env_file)


def test_PORT007_secret_store_returns_present_and_none_for_missing(
    secret_store_impl: SecretStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("AI_API_KEY", raising=False)
    monkeypatch.delenv("IMAP_APP_PASSWORD", raising=False)
    assert secret_store_impl.get_secret("AI_API_KEY") == "secret-from-store"
    assert secret_store_impl.get_secret("IMAP_APP_PASSWORD") == "app-pw"
    assert secret_store_impl.get_secret("NON_EXISTENT_KEY") is None


def test_SEC002_dotenv_secret_store_prefers_os_environ_and_handles_missing_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("AI_API_KEY=from-dotenv\n", encoding="utf-8")
    store = DotEnvSecretStore(env_file)

    monkeypatch.setenv("AI_API_KEY", "from-os-env")
    assert store.get_secret("AI_API_KEY") == "from-os-env"

    missing_store = DotEnvSecretStore(tmp_path / "does-not-exist.env")
    monkeypatch.delenv("MISSING_KEY", raising=False)
    assert missing_store.get_secret("MISSING_KEY") is None
