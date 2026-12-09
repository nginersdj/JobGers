# Runbook 03 — Failed Migration & Release Rollback (`< 2 min`)

**Owner:** Bundle Operations (`tools/backup.py`, `Makefile`) · **Tech PRD Ref:** §9.7, §16, §18.2, `SEC-005`

## 1. Trigger Conditions
Roll back immediately if any of the following occur during `make update` or an Alembic migration:
- `alembic upgrade head` fails or exits non-zero on any `DB-001`–`DB-007` SQLite database.
- Any service `/readyz` (`127.0.0.1:8001–8006`) fails health checks after startup.
- Critical functional regression detected after upgrading to a new release tag.

## 2. Pre-Update Protection
`make update` automatically runs `tools/backup.py backup` **before** pulling or migrating, creating a SHA-256-verified archive at:
```text
data/backups/jobgers-backup-YYYYMMDD-HHMMSS.zip
```
Each archive contains online SQLite `.backup()` snapshots of all service DBs, `data/blobs/`, `infra/bundle-manifest.json`, and `backup-manifest.json`.

## 3. Rollback Procedure (`< 2 minutes`)
1. **Stop running containers/services:**
   ```bash
   make down
   ```
2. **Revert code to the previous known-good Git tag:**
   ```bash
   git checkout <prev-tag>
   ```
3. **Restore the pre-update backup (verifies SHA-256 checksums before touching data):**
   ```bash
   make restore FILE=data/backups/jobgers-backup-<timestamp>.zip
   ```
   *(If services are offline during restore, `tools/backup.py restore <zip> --skip-readyz` skips live `/readyz` probing until startup.)*
4. **Start the bundle and verify readiness:**
   ```bash
   make up
   for p in 8001 8002 8003 8004 8005 8006; do curl -sf http://127.0.0.1:$p/readyz; done
   ```
5. **Confirm 100% recovery:** Verify existing profile, feed, packs, blobs, and tracked applications load cleanly in the UI (`http://127.0.0.1:3000`).
