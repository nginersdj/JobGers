"""PORT-007 core infrastructure ports (Clock, Storage, SecretStore) and adapters."""

from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Protocol

from jobgers_shared.errors import DomainError


class Clock(Protocol):
    """PORT-007 UTC time provider."""

    def now_utc(self) -> datetime: ...


class SystemClock:
    """Production `Clock` backed by system UTC time."""

    def now_utc(self) -> datetime:
        return datetime.now(UTC)


def _normalize_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


class FrozenClock:
    """Deterministic `Clock` test double."""

    def __init__(self, initial: datetime) -> None:
        self._now = _normalize_utc(initial)

    def now_utc(self) -> datetime:
        return self._now

    def advance(
        self,
        seconds: float = 0,
        *,
        minutes: float = 0,
        hours: float = 0,
        days: float = 0,
    ) -> datetime:
        """Advance frozen clock by the specified duration and return the new time."""
        self._now = self._now + timedelta(
            seconds=seconds,
            minutes=minutes,
            hours=hours,
            days=days,
        )
        return self._now

    def set(self, dt: datetime) -> datetime:
        """Set frozen clock to a specific UTC timestamp."""
        self._now = _normalize_utc(dt)
        return self._now


class Storage(Protocol):
    """PORT-007 local blob storage contract."""

    def save_blob(self, rel_path: str, data: bytes) -> str: ...

    def read_blob(self, rel_path: str) -> bytes: ...

    def delete_blob(self, rel_path: str) -> bool: ...

    def delete_all(self) -> int: ...


class LocalFsStorage:
    """Filesystem-backed `Storage` enforcing path safety and size limits."""

    def __init__(self, base_dir: Path, max_bytes: int = 10 * 1024 * 1024) -> None:
        self._base_dir = base_dir.resolve()
        self._base_dir.mkdir(parents=True, exist_ok=True)
        self._max_bytes = max_bytes

    def _resolve_safe(self, rel_path: str) -> Path:
        if not rel_path or "\x00" in rel_path:
            raise DomainError("INVALID_PATH", "Storage path must not be empty.", status_code=400)

        candidate = Path(rel_path)
        if candidate.is_absolute() or ".." in candidate.parts:
            raise DomainError(
                "INVALID_PATH",
                f"Path traversal or absolute path is not allowed: {rel_path}",
                status_code=400,
            )

        resolved = (self._base_dir / candidate).resolve()
        if resolved == self._base_dir or not resolved.is_relative_to(self._base_dir):
            raise DomainError(
                "INVALID_PATH",
                f"Resolved path escapes storage root: {rel_path}",
                status_code=400,
            )
        return resolved

    def save_blob(self, rel_path: str, data: bytes) -> str:
        if len(data) > self._max_bytes:
            raise DomainError(
                "FILE_TOO_LARGE",
                f"File exceeds maximum size of {self._max_bytes} bytes.",
                status_code=413,
            )
        target = self._resolve_safe(rel_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return target.relative_to(self._base_dir).as_posix()

    def read_blob(self, rel_path: str) -> bytes:
        target = self._resolve_safe(rel_path)
        if not target.is_file():
            raise DomainError(
                "BLOB_NOT_FOUND",
                f"Blob not found: {rel_path}",
                status_code=404,
            )
        return target.read_bytes()

    def delete_blob(self, rel_path: str) -> bool:
        target = self._resolve_safe(rel_path)
        if target.is_file():
            target.unlink()
            return True
        return False

    def delete_all(self) -> int:
        if not self._base_dir.exists():
            return 0
        count = 0
        for item in list(self._base_dir.iterdir()):
            if item.is_file() or item.is_symlink():
                item.unlink()
                count += 1
            elif item.is_dir():
                for child in item.rglob("*"):
                    if child.is_file() or child.is_symlink():
                        count += 1
                shutil.rmtree(item)
        return count


class TempStorage(LocalFsStorage):
    """Temporary directory `Storage` test double."""

    def __init__(self, max_bytes: int = 10 * 1024 * 1024) -> None:
        self._tmp_dir = tempfile.TemporaryDirectory(prefix="jobgers_storage_")
        super().__init__(Path(self._tmp_dir.name), max_bytes=max_bytes)

    def cleanup(self) -> None:
        """Remove the underlying temporary directory."""
        self._tmp_dir.cleanup()


class SecretStore(Protocol):
    """PORT-007 read-only secret lookup contract (SEC-002)."""

    def get_secret(self, key: str) -> str | None: ...


def _parse_dotenv(env_path: Path | None) -> dict[str, str]:
    if env_path is None or not env_path.is_file():
        return {}
    parsed: dict[str, str] = {}
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        if key:
            parsed[key] = value
    return parsed


class DotEnvSecretStore:
    """Reads secrets with OS environment precedence over a `.env` file."""

    def __init__(self, env_path: Path | None = None) -> None:
        self._file_secrets = _parse_dotenv(env_path)

    def get_secret(self, key: str) -> str | None:
        if key in os.environ:
            return os.environ[key]
        return self._file_secrets.get(key)


class DictSecretStore:
    """In-memory `SecretStore` test double."""

    def __init__(self, secrets: Mapping[str, str] | None = None) -> None:
        self._secrets: dict[str, str] = dict(secrets) if secrets is not None else {}

    def get_secret(self, key: str) -> str | None:
        return self._secrets.get(key)
