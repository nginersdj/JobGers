"""Security, privacy, debug-bundle, and rollback drill verification (SEC-001..SEC-008)."""

from __future__ import annotations

import inspect
import re
import sqlite3
import zipfile
from pathlib import Path
from time import perf_counter

import httpx
from services.email_sync.adapters.email.fake_inbox import FakeReadOnlyInbox
from services.email_sync.adapters.email.gmail_oauth_adapter import GmailOAuthAdapter
from services.email_sync.adapters.email.imap_adapter import ImapReadOnlyAdapter

from services.profile.application.config import ProfileSettings
from services.profile.main import create_app as create_profile_app
from tools.backup import create_backup, restore_backup
from tools.debug_bundle import create_debug_bundle

REPO_ROOT = Path(__file__).resolve().parents[2]


async def test_SEC001_localhost_binding_and_session_header_enforcement(tmp_path: Path) -> None:
    """Verify Compose binds 127.0.0.1 only (no 0.0.0.0) and missing session header returns 403."""
    compose_text = (REPO_ROOT / "infra" / "docker-compose.yml").read_text(encoding="utf-8")
    non_comment_lines = "\n".join(
        line for line in compose_text.splitlines() if not line.lstrip().startswith("#")
    )
    assert "0.0.0.0" not in non_comment_lines
    assert "127.0.0.1:" in non_comment_lines

    cfg = ProfileSettings(
        profile_db_path=str(tmp_path / "profile" / "service.db"),
        profile_blob_dir=str(tmp_path / "blobs" / "profile"),
        jobgers_session_secret="sec-test-secret",
    )
    app = create_profile_app(settings=cfg)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://127.0.0.1:8001"
        ) as client:
            no_auth = await client.get("/v1/profile")
            assert no_auth.status_code == 403

            bad_auth = await client.get(
                "/v1/profile",
                headers={"X-Jobgers-Session": "wrong-secret"},
            )
            assert bad_auth.status_code == 403

            healthz = await client.get("/healthz")
            assert healthz.status_code == 200


def test_SEC002_debug_bundle_excludes_env_dbs_blobs_and_pii(tmp_path: Path) -> None:
    """Verify tools/debug_bundle.py excludes .env, DBs, blobs, and redacts all secrets."""
    data_dir = tmp_path / "data"
    (data_dir / "profile").mkdir(parents=True)
    (data_dir / "blobs" / "profile").mkdir(parents=True)
    (data_dir / "logs").mkdir(parents=True)

    # Plant sensitive files that must NEVER enter the debug bundle
    (data_dir / ".env").write_text("AI_API_KEY=sk-secret-value-1234567890\n", encoding="utf-8")
    conn = sqlite3.connect(str(data_dir / "profile" / "service.db"))
    conn.execute("CREATE TABLE t (id TEXT)")
    conn.close()
    (data_dir / "blobs" / "profile" / "resume.pdf").write_bytes(b"%PDF-1.4 secret")

    # Plant structured log with sensitive keys and secret patterns
    log_line = (
        '{"service": "pack", "event": "llm_call", '
        '"api_key": "sk-live-secret-abcdef123456", '
        '"email_body": "Confidential candidate reply", '
        '"resume_text": "Private resume bullet", '
        '"token": "apify_api_supersecret123456", '
        '"msg": "Authorization Bearer my-secret-jwt-token"}\n'
    )
    (data_dir / "logs" / "pack.jsonl").write_text(log_line, encoding="utf-8")

    result = create_debug_bundle(
        data_dir=data_dir,
        manifest_path=REPO_ROOT / "infra" / "bundle-manifest.json",
        service_urls={"profile-service": "http://127.0.0.1:59999"},
    )
    assert result.zip_path.is_file()

    with zipfile.ZipFile(result.zip_path, mode="r") as zf:
        names = zf.namelist()
        for name in names:
            lowered = name.lower()
            assert not Path(lowered).name.startswith(".env"), f"Forbidden .env entry: {name}"
            assert not re.search(r"\.db(-wal|-shm)?$", lowered), f"Forbidden DB entry: {name}"
            assert "blobs/" not in lowered, f"Forbidden blob entry: {name}"

            if lowered.endswith((".jsonl", ".json", ".prom", ".log", ".txt")):
                content = zf.read(name).decode("utf-8", errors="replace")
                assert "sk-live-secret-abcdef123456" not in content
                assert "Confidential candidate reply" not in content
                assert "Private resume bullet" not in content
                assert "apify_api_supersecret123456" not in content
                assert "my-secret-jwt-token" not in content


def test_SEC004_email_adapters_enforce_read_only_scope() -> None:
    """Verify PORT-003 adapters expose zero write/send/delete methods."""
    forbidden_methods = {"send_email", "send_message", "delete_email", "delete_message", "reply"}
    for adapter_cls in (ImapReadOnlyAdapter, GmailOAuthAdapter, FakeReadOnlyInbox):
        methods = {
            name for name, _ in inspect.getmembers(adapter_cls, predicate=inspect.isfunction)
        }
        assert not (methods & forbidden_methods), f"{adapter_cls.__name__} exposes write methods"

    imap_src = inspect.getsource(ImapReadOnlyAdapter)
    assert "readonly=True" in imap_src
    gmail_src = inspect.getsource(GmailOAuthAdapter)
    assert "gmail.readonly" in gmail_src


def test_SEC005_backup_restore_and_failed_migration_rollback_under_2_min(tmp_path: Path) -> None:
    """Backup DB + blobs, simulate failed migration corruption, and restore in < 2 minutes."""
    data_dir = tmp_path / "data"
    db_path = data_dir / "profile" / "service.db"
    blob_path = data_dir / "blobs" / "profile" / "resume.txt"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    blob_path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE master_profile (id TEXT PRIMARY KEY, full_name TEXT)")
    conn.execute("INSERT INTO master_profile VALUES ('p1', 'Aarav Sharma')")
    conn.commit()
    conn.close()
    blob_path.write_text("Original verified resume", encoding="utf-8")

    started = perf_counter()
    backup_res = create_backup(
        data_dir=data_dir,
        manifest_path=REPO_ROOT / "infra" / "bundle-manifest.json",
    )
    assert backup_res.backup_path.is_file()
    assert len(backup_res.dbs_backed_up) == 1
    assert backup_res.blobs_backed_up == 1

    # Simulate failed Alembic migration: drop/corrupt table + delete blob
    conn = sqlite3.connect(str(db_path))
    conn.execute("DROP TABLE master_profile")
    conn.commit()
    conn.close()
    blob_path.unlink()

    restore_res = restore_backup(
        zip_path=backup_res.backup_path,
        data_dir=data_dir,
        skip_readyz=True,
    )
    elapsed = perf_counter() - started

    assert elapsed < 120.0, f"Rollback drill exceeded 2 minutes: {elapsed:.2f}s"
    assert len(restore_res.dbs_restored) == 1
    assert restore_res.blobs_restored == 1
    assert blob_path.read_text(encoding="utf-8") == "Original verified resume"

    verify_conn = sqlite3.connect(str(db_path))
    row = verify_conn.execute("SELECT full_name FROM master_profile WHERE id = 'p1'").fetchone()
    verify_conn.close()
    assert row == ("Aarav Sharma",)
