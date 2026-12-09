#!/usr/bin/env python3
"""Create a PII-free Jobgers diagnostics bundle (Tech PRD §16, SEC-002).

Packages scrubbed service logs, `/healthz` + `/readyz` snapshots, anonymized
`/metrics` text, and `infra/bundle-manifest.json` into
`<data-dir>/debug-bundle-<timestamp>.zip`.

Explicitly excludes `.env*`, SQLite `.db*` files, and `data/blobs/`.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

DEFAULT_DATA_DIR = Path("data")
DEFAULT_MANIFEST_PATH = Path("infra/bundle-manifest.json")

DEFAULT_SERVICE_URLS: dict[str, str] = {
    "profile-service": "http://127.0.0.1:8001",
    "discovery-service": "http://127.0.0.1:8002",
    "pack-service": "http://127.0.0.1:8003",
    "tracker-service": "http://127.0.0.1:8004",
    "email-sync-service": "http://127.0.0.1:8005",
    "notification-service": "http://127.0.0.1:8006",
    "outreach-service": "http://127.0.0.1:8007",
}

REDACTED = "[REDACTED]"

SENSITIVE_KEY_PATTERNS: tuple[str, ...] = (
    "api_key",
    "password",
    "token",
    "secret",
    "authorization",
    "email_body",
    "resume_text",
    "cover_letter_text",
)

SECRET_VALUE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-._~+/]+=*"),
    re.compile(r"\bsk-[A-Za-z0-9\-_]{12,}\b"),
    re.compile(r"\bapify_api_[A-Za-z0-9]{10,}\b"),
    re.compile(r"(?i)\b((?:api_key|password|token|secret)\s*[=:]\s*)[^\s,;\"']+"),
)


@dataclass(frozen=True)
class DebugBundleResult:
    """Summary returned after creating a PII-free diagnostics archive."""

    zip_path: Path
    log_files_included: int
    services_probed: int
    entries: tuple[str, ...]


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return any(pattern in lowered for pattern in SENSITIVE_KEY_PATTERNS)


def scrub_text(text: str) -> str:
    """Redact common credential and secret patterns from plain text."""
    scrubbed = text
    for pattern in SECRET_VALUE_PATTERNS:
        if pattern.groups >= 1:
            scrubbed = pattern.sub(rf"\1{REDACTED}", scrubbed)
        else:
            scrubbed = pattern.sub(REDACTED, scrubbed)
    return scrubbed


def _scrub_json_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        mapping = cast(Mapping[Any, Any], value)
        out: dict[str, Any] = {}
        for key, item in mapping.items():
            key_str = str(key)
            if _is_sensitive_key(key_str):
                out[key_str] = REDACTED
            else:
                out[key_str] = _scrub_json_value(item)
        return out
    if isinstance(value, list):
        items = cast(list[Any], value)
        return [_scrub_json_value(item) for item in items]
    if isinstance(value, str):
        return scrub_text(value)
    return value


def scrub_log_content(raw_text: str) -> str:
    """Scrub sensitive keys and secret patterns line-by-line from log text."""
    lines: list[str] = []
    for raw_line in raw_text.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            lines.append(scrub_text(raw_line))
            continue
        scrubbed = _scrub_json_value(parsed)
        lines.append(json.dumps(scrubbed, ensure_ascii=False))
    return ("\n".join(lines) + "\n") if lines else ""


def _is_forbidden_archive_path(rel_path: str) -> bool:
    norm = rel_path.replace("\\", "/").lstrip("/")
    name = Path(norm).name.lower()
    if name.startswith(".env"):
        return True
    if ".db" in name and (
        name.endswith(".db") or name.endswith(".db-wal") or name.endswith(".db-shm")
    ):
        return True
    return norm.startswith("blobs/") or "/blobs/" in norm


def _probe_endpoint(url: str, timeout_seconds: float = 1.5) -> dict[str, Any]:
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            return {
                "url": url,
                "status_code": resp.status,
                "body": scrub_text(body),
            }
    except urllib.error.HTTPError as exc:
        return {
            "url": url,
            "status_code": exc.code,
            "error": scrub_text(str(exc.reason)),
        }
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {
            "url": url,
            "status_code": None,
            "status": "unreachable",
            "error": scrub_text(str(exc)),
        }


def create_debug_bundle(
    data_dir: Path = DEFAULT_DATA_DIR,
    *,
    output: Path | None = None,
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
    service_urls: Mapping[str, str] | None = None,
) -> DebugBundleResult:
    """Build a PII-free diagnostics `.zip` excluding `.env`, DBs, and blobs."""
    resolved_data = data_dir.resolve()
    resolved_data.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    zip_path = (
        output.resolve()
        if output is not None
        else (resolved_data / f"debug-bundle-{timestamp}.zip")
    )
    zip_path.parent.mkdir(parents=True, exist_ok=True)

    urls = dict(service_urls) if service_urls is not None else dict(DEFAULT_SERVICE_URLS)
    entries: list[str] = []
    log_count = 0

    with zipfile.ZipFile(zip_path, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        if manifest_path.is_file():
            arc = "bundle-manifest.json"
            zf.writestr(arc, scrub_text(manifest_path.read_text(encoding="utf-8")))
            entries.append(arc)

        logs_dir = resolved_data / "logs"
        if logs_dir.is_dir():
            for log_file in sorted(logs_dir.rglob("*")):
                if not log_file.is_file():
                    continue
                rel = log_file.relative_to(resolved_data).as_posix()
                if _is_forbidden_archive_path(rel):
                    continue
                if log_file.suffix.lower() not in {".jsonl", ".log", ".txt"}:
                    continue
                arc = rel
                scrubbed = scrub_log_content(log_file.read_text(encoding="utf-8", errors="replace"))
                zf.writestr(arc, scrubbed)
                entries.append(arc)
                log_count += 1

        health_snapshot: dict[str, Any] = {}
        metrics_snapshot: dict[str, str] = {}
        for service_name, base_url in sorted(urls.items()):
            base = base_url.rstrip("/")
            health_snapshot[service_name] = {
                "healthz": _probe_endpoint(f"{base}/healthz"),
                "readyz": _probe_endpoint(f"{base}/readyz"),
            }
            metrics_res = _probe_endpoint(f"{base}/metrics")
            if "body" in metrics_res:
                metrics_snapshot[service_name] = str(metrics_res["body"])
            else:
                metrics_snapshot[service_name] = f"# {service_name}: unreachable\n"

        zf.writestr(
            "snapshots/health.json",
            json.dumps(health_snapshot, indent=2, ensure_ascii=False),
        )
        entries.append("snapshots/health.json")

        for service_name, metrics_text in sorted(metrics_snapshot.items()):
            arc = f"snapshots/metrics/{service_name}.prom"
            zf.writestr(arc, metrics_text)
            entries.append(arc)

        bundle_meta = {
            "generated_at_utc": datetime.now(UTC).isoformat(),
            "excluded": [".env*", "*.db", "*.db-wal", "*.db-shm", "data/blobs/**"],
            "entries": entries,
        }
        zf.writestr("debug-manifest.json", json.dumps(bundle_meta, indent=2))
        entries.append("debug-manifest.json")

    return DebugBundleResult(
        zip_path=zip_path,
        log_files_included=log_count,
        services_probed=len(urls),
        entries=tuple(entries),
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="debug_bundle.py",
        description="Export a PII-free Jobgers diagnostics zip bundle (SEC-002, Tech PRD §16).",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help="Jobgers data directory (default: ./data).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional explicit output zip path.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    args = _build_parser().parse_args(argv)
    result = create_debug_bundle(data_dir=args.data_dir, output=args.output)
    print(
        json.dumps(
            {
                "zip_path": str(result.zip_path),
                "log_files_included": result.log_files_included,
                "services_probed": result.services_probed,
                "entry_count": len(result.entries),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
