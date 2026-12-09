#!/usr/bin/env python3
"""Bare-metal local launcher for Jobgers services and web-ui (`make dev-local`).

Starts all local microservices strictly bound to `127.0.0.1` (`8001`-`8006`, plus
`8007` when `FEATURE_OUTREACH_ENABLED=true` or `--with-outreach` is passed) and
optionally launches `apps/web-ui` on `127.0.0.1:3000`.
"""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class ServiceSpec:
    """Process definition for a single local Jobgers service."""

    name: str
    module: str
    port: int
    optional_outreach: bool = False


SERVICE_SPECS: tuple[ServiceSpec, ...] = (
    ServiceSpec("profile", "services.profile.main:app", 8001),
    ServiceSpec("discovery", "services.discovery.main:app", 8002),
    ServiceSpec("pack", "services.pack.main:app", 8003),
    ServiceSpec("tracker", "services.tracker.main:app", 8004),
    ServiceSpec("email-sync", "services.email_sync.main:app", 8005),
    ServiceSpec("notification", "services.notification.main:app", 8006),
    ServiceSpec("outreach", "services.outreach.main:app", 8007, optional_outreach=True),
)


def _load_dotenv_defaults(env_file: Path) -> dict[str, str]:
    """Read `.env` key=value pairs without mutating secrets or logging values."""
    loaded: dict[str, str] = {}
    if not env_file.is_file():
        return loaded
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        clean_key = key.strip()
        clean_val = val.strip().strip('"').strip("'")
        if clean_key and clean_key not in os.environ:
            loaded[clean_key] = clean_val
    return loaded


def _resolve_local_path(raw: str | None, fallback: Path) -> str:
    """Map container `/data/...` paths to local workspace `./data/...` for bare-metal runs."""
    if not raw or raw.startswith("/data/"):
        return str(fallback)
    return raw


def build_local_env(*, include_outreach: bool, include_insights: bool) -> dict[str, str]:
    """Build sanitized environment variables for local bare-metal execution."""
    env = dict(os.environ)
    for key, val in _load_dotenv_defaults(REPO_ROOT / ".env").items():
        env.setdefault(key, val)

    data_dir = Path(env.get("JOBGERS_DATA_DIR", str(REPO_ROOT / "data"))).resolve()
    env["JOBGERS_DATA_DIR"] = str(data_dir)
    env.setdefault("JOBGERS_SESSION_SECRET", "jobgers-local-session")
    env.setdefault("AI_PROVIDER", "fake")
    env.setdefault("DISCOVERY_SOURCE_MODE", "fake")
    env.setdefault("EMAIL_ADAPTER", "fake")
    env.setdefault("OUTREACH_CONTACT_PROVIDER", "fake")

    env["PROFILE_DB_PATH"] = _resolve_local_path(
        env.get("PROFILE_DB_PATH"), data_dir / "profile" / "service.db"
    )
    env["PROFILE_BLOB_DIR"] = _resolve_local_path(
        env.get("PROFILE_BLOB_DIR"), data_dir / "blobs" / "profile"
    )
    env["DISCOVERY_DB_PATH"] = _resolve_local_path(
        env.get("DISCOVERY_DB_PATH"), data_dir / "discovery" / "service.db"
    )
    env["PACK_DB_PATH"] = _resolve_local_path(
        env.get("PACK_DB_PATH"), data_dir / "pack" / "service.db"
    )
    env["PACK_BLOB_DIR"] = _resolve_local_path(
        env.get("PACK_BLOB_DIR"), data_dir / "blobs" / "pack"
    )
    env["TRACKER_DB_PATH"] = _resolve_local_path(
        env.get("TRACKER_DB_PATH"), data_dir / "tracker" / "service.db"
    )
    env["EMAIL_DB_PATH"] = _resolve_local_path(
        env.get("EMAIL_DB_PATH"), data_dir / "email-sync" / "service.db"
    )
    env["EMAIL_SYNC_DB_PATH"] = env["EMAIL_DB_PATH"]
    env["NOTIFICATION_DB_PATH"] = _resolve_local_path(
        env.get("NOTIFICATION_DB_PATH"), data_dir / "notification" / "service.db"
    )
    env["OUTREACH_DB_PATH"] = _resolve_local_path(
        env.get("OUTREACH_DB_PATH"), data_dir / "outreach" / "service.db"
    )

    peer_targets = [
        "discovery-service=http://127.0.0.1:8002/internal/events",
        "pack-service=http://127.0.0.1:8003/internal/events",
        "tracker-service=http://127.0.0.1:8004/internal/events",
        "email-sync-service=http://127.0.0.1:8005/internal/events",
        "notification-service=http://127.0.0.1:8006/internal/events",
    ]
    if include_outreach:
        peer_targets.append("outreach-service=http://127.0.0.1:8007/internal/events")
        env["FEATURE_OUTREACH_ENABLED"] = "true"
        env["VITE_FEATURE_OUTREACH_ENABLED"] = "true"
    if include_insights:
        env["FEATURE_INSIGHTS_ENABLED"] = "true"
        env["VITE_FEATURE_INSIGHTS_ENABLED"] = "true"
    env.setdefault("PEER_CLEAR_URLS", ",".join(peer_targets))
    env.setdefault("VITE_JOBGERS_SESSION_TOKEN", env["JOBGERS_SESSION_SECRET"])

    for svc in (
        "profile",
        "discovery",
        "pack",
        "tracker",
        "email-sync",
        "notification",
        "outreach",
    ):
        (data_dir / svc).mkdir(parents=True, exist_ok=True)
    (data_dir / "blobs" / "profile").mkdir(parents=True, exist_ok=True)
    (data_dir / "blobs" / "pack").mkdir(parents=True, exist_ok=True)
    return env


def build_launch_commands(
    *, include_outreach: bool, include_ui: bool
) -> list[tuple[str, list[str], Path]]:
    """Return `(label, argv, cwd)` commands to launch the local Jobgers stack."""
    uv_bin = shutil.which("uv") or "uv"
    cmds: list[tuple[str, list[str], Path]] = []
    for spec in SERVICE_SPECS:
        if spec.optional_outreach and not include_outreach:
            continue
        cmds.append(
            (
                f"{spec.name}:{spec.port}",
                [
                    uv_bin,
                    "run",
                    "--no-sync",
                    "uvicorn",
                    spec.module,
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(spec.port),
                ],
                REPO_ROOT,
            )
        )
    if include_ui:
        pnpm_bin = shutil.which("pnpm") or "pnpm"
        cmds.append(
            (
                "web-ui:3000",
                [pnpm_bin, "dev", "--host", "127.0.0.1", "--port", "3000"],
                REPO_ROOT / "apps" / "web-ui",
            )
        )
    return cmds


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Launch local Jobgers services on 127.0.0.1:8001-8007 and web-ui on :3000."
    )
    parser.add_argument(
        "--with-outreach",
        action="store_true",
        help="Also start outreach-service (8007) and enable Next/Later feature flags.",
    )
    parser.add_argument(
        "--no-ui",
        action="store_true",
        help="Start only backend microservices without Vite web-ui.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print planned process commands and exit 0 without spawning processes.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for `make dev-local`."""
    args = _parse_args(argv)
    dotenv = _load_dotenv_defaults(REPO_ROOT / ".env")
    include_outreach = args.with_outreach or (
        os.environ.get("FEATURE_OUTREACH_ENABLED", dotenv.get("FEATURE_OUTREACH_ENABLED", "false"))
        .strip()
        .lower()
        == "true"
    )
    include_insights = args.with_outreach or (
        os.environ.get("FEATURE_INSIGHTS_ENABLED", dotenv.get("FEATURE_INSIGHTS_ENABLED", "false"))
        .strip()
        .lower()
        == "true"
    )
    commands = build_launch_commands(include_outreach=include_outreach, include_ui=not args.no_ui)

    if args.dry_run:
        for label, cmd, cwd in commands:
            print(f"[dry-run] {label} ({cwd}): {' '.join(cmd)}")
        return 0

    env = build_local_env(include_outreach=include_outreach, include_insights=include_insights)
    procs: list[tuple[str, subprocess.Popen[bytes]]] = []

    def _terminate_all() -> None:
        for _label, proc in procs:
            if proc.poll() is None:
                proc.terminate()
        deadline = time.monotonic() + 5.0
        for _label, proc in procs:
            remaining = max(0.1, deadline - time.monotonic())
            try:
                proc.wait(timeout=remaining)
            except subprocess.TimeoutExpired:
                proc.kill()

    def _handle_signal(_signum: int, _frame: object) -> None:
        _terminate_all()
        raise SystemExit(0)

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    try:
        for label, cmd, cwd in commands:
            print(f"Starting {label}...")
            proc = subprocess.Popen(cmd, cwd=str(cwd), env=env)
            procs.append((label, proc))
        print("Jobgers local stack running at http://127.0.0.1:3000 (Ctrl+C to stop).")
        while True:
            for label, proc in procs:
                rc = proc.poll()
                if rc is not None:
                    print(f"Process {label} exited with code {rc}; shutting down stack.")
                    _terminate_all()
                    return rc
            time.sleep(0.5)
    finally:
        _terminate_all()


if __name__ == "__main__":
    raise SystemExit(main())
