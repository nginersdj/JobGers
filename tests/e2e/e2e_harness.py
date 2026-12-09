#!/usr/bin/env python3
"""Local E2E test harness launching all 7 Jobgers services on 127.0.0.1:8001-8007.

Runs strictly with fake external providers (`AI_PROVIDER=fake`,
`DISCOVERY_SOURCE_MODE=fake`, `EMAIL_ADAPTER=fake`) and an isolated temp data
directory so Playwright tests never touch `./data` or make live network calls.
"""

from __future__ import annotations

import os
import shutil
import signal
import sys
import tempfile
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import uvicorn

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _configure_env(data_dir: Path, session_secret: str) -> None:
    os.environ["JOBGERS_DATA_DIR"] = str(data_dir)
    os.environ["JOBGERS_SESSION_SECRET"] = session_secret
    os.environ["JOBGERS_LOG_LEVEL"] = "WARNING"
    os.environ["AI_PROVIDER"] = "fake"
    os.environ["DISCOVERY_SOURCE_MODE"] = "fake"
    os.environ["EMAIL_ADAPTER"] = "fake"
    os.environ["OUTREACH_CONTACT_PROVIDER"] = "fake"
    os.environ["FEATURE_OUTREACH_ENABLED"] = "true"
    os.environ["FEATURE_INSIGHTS_ENABLED"] = "true"
    os.environ["TECTONIC_BIN_PATH"] = os.environ.get("TECTONIC_BIN_PATH", "tectonic")
    os.environ["PROFILE_SERVICE_URL"] = "http://127.0.0.1:8001"
    os.environ["TRACKER_SERVICE_URL"] = "http://127.0.0.1:8004"
    os.environ["PROFILE_DB_PATH"] = str(data_dir / "profile" / "service.db")
    os.environ["PROFILE_BLOB_DIR"] = str(data_dir / "blobs" / "profile")
    os.environ["DISCOVERY_DB_PATH"] = str(data_dir / "discovery" / "service.db")
    os.environ["PACK_DB_PATH"] = str(data_dir / "pack" / "service.db")
    os.environ["PACK_BLOB_DIR"] = str(data_dir / "blobs" / "pack")
    os.environ["TRACKER_DB_PATH"] = str(data_dir / "tracker" / "service.db")
    os.environ["EMAIL_SYNC_DB_PATH"] = str(data_dir / "email-sync" / "service.db")
    os.environ["NOTIFICATION_DB_PATH"] = str(data_dir / "notification" / "service.db")
    os.environ["OUTREACH_DB_PATH"] = str(data_dir / "outreach" / "service.db")
    os.environ["PEER_CLEAR_URLS"] = ",".join(
        [
            "discovery-service=http://127.0.0.1:8002/internal/events",
            "pack-service=http://127.0.0.1:8003/internal/events",
            "tracker-service=http://127.0.0.1:8004/internal/events",
            "email-sync-service=http://127.0.0.1:8005/internal/events",
            "notification-service=http://127.0.0.1:8006/internal/events",
            "outreach-service=http://127.0.0.1:8007/internal/events",
        ]
    )


def _build_apps() -> list[tuple[str, int, Any]]:
    from services.email_sync.adapters.email.fake_inbox import FakeReadOnlyInbox
    from services.email_sync.main import create_app as create_email_app
    from services.email_sync.ports.email_reader import EmailSnippet

    from services.discovery.main import create_app as create_discovery_app
    from services.notification.main import create_app as create_notification_app
    from services.outreach.main import create_app as create_outreach_app
    from services.pack.main import create_app as create_pack_app
    from services.profile.main import create_app as create_profile_app
    from services.tracker.main import create_app as create_tracker_app

    now = datetime.now(UTC)
    fake_inbox = FakeReadOnlyInbox(
        snippets=[
            EmailSnippet(
                provider_message_id="msg-zepto-ambiguous-1",
                sender="talent@zepto.com",
                subject="Update on your Zepto application",
                received_at=now,
                snippet=(
                    "Hi Aarav, thank you for applying to Zepto. Our recruiting team has "
                    "reviewed your profile and would like to share an update shortly."
                ),
            ),
            EmailSnippet(
                provider_message_id="msg-swiggy-interview-1",
                sender="careers@swiggy.in",
                subject="Interview Invitation — Swiggy Staff Backend Engineer",
                received_at=now,
                snippet=(
                    "Hi Aarav, we would love to schedule your technical interview round "
                    "for the Staff Backend Engineer role at Swiggy."
                ),
            ),
        ]
    )

    return [
        ("profile", 8001, create_profile_app()),
        ("discovery", 8002, create_discovery_app()),
        ("pack", 8003, create_pack_app()),
        ("tracker", 8004, create_tracker_app()),
        ("email-sync", 8005, create_email_app(email_reader=fake_inbox)),
        ("notification", 8006, create_notification_app()),
        ("outreach", 8007, create_outreach_app()),
    ]


def main() -> int:
    data_dir = Path(tempfile.mkdtemp(prefix="jobgers_e2e_"))
    session_secret = os.environ.get("JOBGERS_SESSION_SECRET", "jobgers-local-session")
    _configure_env(data_dir, session_secret)

    apps = _build_apps()
    servers: list[uvicorn.Server] = []
    threads: list[threading.Thread] = []

    for _name, port, app in apps:
        config = uvicorn.Config(
            app=app,
            host="127.0.0.1",
            port=port,
            log_level="warning",
            access_log=False,
        )
        server = uvicorn.Server(config)
        servers.append(server)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        threads.append(thread)

    stop_event = threading.Event()

    def _handle_signal(_signum: int, _frame: Any) -> None:
        stop_event.set()
        for srv in servers:
            srv.should_exit = True

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    try:
        stop_event.wait()
    finally:
        for srv in servers:
            srv.should_exit = True
        for thread in threads:
            thread.join(timeout=3.0)
        shutil.rmtree(data_dir, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
