#!/usr/bin/env python3
"""Online SQLite backup & checksum-verified restore CLI for Jobgers (Tech PRD §9.7, §18.2)."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MANIFEST_PATH = REPO_ROOT / "infra" / "bundle-manifest.json"

ALL_SERVICES: tuple[str, ...] = (
    "profile",
    "discovery",
    "pack",
    "tracker",
    "email-sync",
    "notification",
    "outreach",
)

SERVICE_PORTS: dict[str, int] = {
    "profile": 8001,
    "discovery": 8002,
    "pack": 8003,
    "tracker": 8004,
    "email-sync": 8005,
    "notification": 8006,
    "outreach": 8007,
}


@dataclass(frozen=True)
class BackupResult:
    """Summary of a completed backup archive."""

    backup_path: Path
    dbs_backed_up: list[str]
    blobs_backed_up: int
    total_files: int


@dataclass(frozen=True)
class RestoreResult:
    """Summary of a completed checksum-verified restore."""

    restored_from: Path
    dbs_restored: list[str]
    blobs_restored: int
    readyz_checked: bool
    readyz_results: dict[str, str]


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _validate_zip_member(name: str) -> None:
    if name.startswith("/") or "\\" in name:
        raise ValueError(f"Unsafe zip member path: {name}")
    parts = Path(name).parts
    if ".." in parts:
        raise ValueError(f"Path traversal detected in zip member: {name}")


def create_backup(
    data_dir: Path,
    *,
    output: Path | None = None,
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
) -> BackupResult:
    """Create an online SQLite .backup() + blobs + manifest zip archive with SHA-256 checksums."""
    timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    target_zip = output or (data_dir / "backups" / f"jobgers-backup-{timestamp}.zip")
    target_zip.parent.mkdir(parents=True, exist_ok=True)

    dbs_backed_up: list[str] = []
    blobs_backed_up = 0
    manifest_files: dict[str, dict[str, Any]] = {}

    bundle_version = "0.1.0"
    if manifest_path.exists():
        try:
            raw_bundle = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(raw_bundle, dict):
                bundle_dict = cast(dict[str, Any], raw_bundle)
                ver = bundle_dict.get("bundle_version")
                if isinstance(ver, str):
                    bundle_version = ver
        except json.JSONDecodeError:
            pass

    with tempfile.TemporaryDirectory(prefix="jobgers-backup-") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        tmp_zip = target_zip.with_suffix(".zip.tmp")

        with zipfile.ZipFile(tmp_zip, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            # 1. Online SQLite backup for each existing service DB
            for service in ALL_SERVICES:
                src_db = data_dir / service / "service.db"
                if not src_db.is_file():
                    continue
                staged_db = tmp_dir / f"{service}.db"
                with (
                    sqlite3.connect(f"file:{src_db}?mode=ro", uri=True) as src_conn,
                    sqlite3.connect(staged_db) as dst_conn,
                ):
                    src_conn.backup(dst_conn)
                arcname = f"dbs/{service}/service.db"
                zf.write(staged_db, arcname=arcname)
                manifest_files[arcname] = {
                    "sha256": _sha256_file(staged_db),
                    "size_bytes": staged_db.stat().st_size,
                }
                dbs_backed_up.append(service)

            # 2. Copy data/blobs/
            blobs_dir = data_dir / "blobs"
            if blobs_dir.is_dir():
                for blob_path in sorted(blobs_dir.rglob("*")):
                    if not blob_path.is_file():
                        continue
                    rel = blob_path.relative_to(blobs_dir).as_posix()
                    arcname = f"blobs/{rel}"
                    zf.write(blob_path, arcname=arcname)
                    manifest_files[arcname] = {
                        "sha256": _sha256_file(blob_path),
                        "size_bytes": blob_path.stat().st_size,
                    }
                    blobs_backed_up += 1

            # 3. Copy infra/bundle-manifest.json
            if manifest_path.is_file():
                arcname = "bundle-manifest.json"
                zf.write(manifest_path, arcname=arcname)
                manifest_files[arcname] = {
                    "sha256": _sha256_file(manifest_path),
                    "size_bytes": manifest_path.stat().st_size,
                }

            # 4. Write backup-manifest.json
            backup_manifest: dict[str, Any] = {
                "schema_version": "1.0.0",
                "created_at": datetime.now(UTC).isoformat(),
                "bundle_version": bundle_version,
                "dbs": dbs_backed_up,
                "files": manifest_files,
            }
            zf.writestr(
                "backup-manifest.json",
                json.dumps(backup_manifest, indent=2, sort_keys=True),
            )

        os.replace(tmp_zip, target_zip)

    return BackupResult(
        backup_path=target_zip,
        dbs_backed_up=dbs_backed_up,
        blobs_backed_up=blobs_backed_up,
        total_files=len(manifest_files),
    )


def _check_readyz(timeout_seconds: float = 2.0) -> dict[str, str]:
    results: dict[str, str] = {}
    for service, port in SERVICE_PORTS.items():
        url = f"http://127.0.0.1:{port}/readyz"
        try:
            with urllib.request.urlopen(url, timeout=timeout_seconds) as resp:
                results[service] = f"ok:{resp.status}"
        except urllib.error.HTTPError as exc:
            results[service] = f"error:http_{exc.code}"
        except Exception as exc:
            results[service] = f"unreachable:{type(exc).__name__}"
    return results


def restore_backup(
    zip_path: Path,
    data_dir: Path,
    *,
    skip_readyz: bool = False,
) -> RestoreResult:
    """Verify backup-manifest.json SHA-256 checksums and atomically restore DBs and blobs."""
    if not zip_path.is_file():
        raise FileNotFoundError(f"Backup archive not found: {zip_path}")

    with zipfile.ZipFile(zip_path, mode="r") as zf:
        names = set(zf.namelist())
        if "backup-manifest.json" not in names:
            raise ValueError("Backup archive is missing backup-manifest.json")

        for name in names:
            _validate_zip_member(name)

        manifest_raw = zf.read("backup-manifest.json").decode("utf-8")
        raw_manifest = json.loads(manifest_raw)
        if not isinstance(raw_manifest, dict):
            raise ValueError("Invalid backup-manifest.json: root must be an object")
        manifest = cast(dict[str, Any], raw_manifest)
        raw_files_spec = manifest.get("files")
        if not isinstance(raw_files_spec, dict):
            raise ValueError("Invalid backup-manifest.json: 'files' must be an object")
        files_spec = cast(dict[str, Any], raw_files_spec)

        # Verify every archived file checksum BEFORE modifying target files
        verified_entries: dict[str, bytes] = {}
        for arcname, raw_meta in files_spec.items():
            if not isinstance(raw_meta, dict):
                raise ValueError(f"Invalid manifest entry: {arcname!r}")
            meta = cast(dict[str, Any], raw_meta)
            if arcname not in names:
                raise ValueError(f"Missing archived file declared in manifest: {arcname}")
            expected_sha = meta.get("sha256")
            if not isinstance(expected_sha, str):
                raise ValueError(f"Missing sha256 for {arcname}")
            payload = zf.read(arcname)
            actual_sha = _sha256_bytes(payload)
            if actual_sha != expected_sha:
                raise ValueError(
                    f"Checksum mismatch for {arcname}: expected {expected_sha}, got {actual_sha}"
                )
            verified_entries[arcname] = payload

    # All checksums verified; now atomically restore DBs and blobs
    data_dir.mkdir(parents=True, exist_ok=True)
    dbs_restored: list[str] = []
    blobs_restored = 0

    for arcname, payload in sorted(verified_entries.items()):
        if arcname.startswith("dbs/") and arcname.endswith("/service.db"):
            parts = Path(arcname).parts
            if len(parts) != 3:
                continue
            service = parts[1]
            if service not in ALL_SERVICES:
                continue
            target_dir = data_dir / service
            target_dir.mkdir(parents=True, exist_ok=True)
            target_db = target_dir / "service.db"

            # Remove stale WAL/SHM sidecars before replacing DB
            for suffix in ("-wal", "-shm"):
                sidecar = Path(f"{target_db}{suffix}")
                if sidecar.exists():
                    sidecar.unlink()

            tmp_db = target_dir / "service.db.restore.tmp"
            tmp_db.write_bytes(payload)
            os.replace(tmp_db, target_db)
            dbs_restored.append(service)

    # Atomically restore blobs directory
    blobs_dir = data_dir / "blobs"
    staging_blobs = data_dir / "blobs.restore.tmp"
    if staging_blobs.exists():
        shutil.rmtree(staging_blobs)
    staging_blobs.mkdir(parents=True, exist_ok=True)

    for arcname, payload in sorted(verified_entries.items()):
        if arcname.startswith("blobs/"):
            rel_path = Path(arcname).relative_to("blobs")
            dest = staging_blobs / rel_path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(payload)
            blobs_restored += 1

    if blobs_dir.exists():
        old_blobs = data_dir / "blobs.old.tmp"
        if old_blobs.exists():
            shutil.rmtree(old_blobs)
        os.replace(blobs_dir, old_blobs)
        os.replace(staging_blobs, blobs_dir)
        shutil.rmtree(old_blobs)
    else:
        os.replace(staging_blobs, blobs_dir)

    readyz_results: dict[str, str] = {}
    if not skip_readyz:
        readyz_results = _check_readyz()

    return RestoreResult(
        restored_from=zip_path,
        dbs_restored=dbs_restored,
        blobs_restored=blobs_restored,
        readyz_checked=not skip_readyz,
        readyz_results=readyz_results,
    )


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Jobgers online SQLite backup & checksum-verified restore CLI."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    backup_p = sub.add_parser("backup", help="Create a backup .zip archive.")
    backup_p.add_argument(
        "--data-dir",
        type=Path,
        default=Path("data"),
        help="Source data directory (default: ./data).",
    )
    backup_p.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Explicit output .zip path (default: <data-dir>/backups/jobgers-backup-<ts>.zip).",
    )

    restore_p = sub.add_parser("restore", help="Verify checksums and restore from a backup .zip.")
    restore_p.add_argument("zip_path", type=Path, help="Path to backup .zip archive.")
    restore_p.add_argument(
        "--data-dir",
        type=Path,
        default=Path("data"),
        help="Target data directory (default: ./data).",
    )
    restore_p.add_argument(
        "--skip-readyz",
        action="store_true",
        help="Skip /readyz HTTP checks (useful for offline or pre-startup rollback drills).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.command == "backup":
        res = create_backup(args.data_dir, output=args.output)
        print(
            json.dumps(
                {
                    "backup_path": str(res.backup_path),
                    "dbs_backed_up": res.dbs_backed_up,
                    "blobs_backed_up": res.blobs_backed_up,
                    "total_files": res.total_files,
                },
                indent=2,
            )
        )
        return 0

    if args.command == "restore":
        res = restore_backup(args.zip_path, args.data_dir, skip_readyz=args.skip_readyz)
        print(
            json.dumps(
                {
                    "restored_from": str(res.restored_from),
                    "dbs_restored": res.dbs_restored,
                    "blobs_restored": res.blobs_restored,
                    "readyz_checked": res.readyz_checked,
                    "readyz_results": res.readyz_results,
                },
                indent=2,
            )
        )
        if res.readyz_checked and any(
            not status.startswith("ok:") for status in res.readyz_results.values()
        ):
            return 1
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
