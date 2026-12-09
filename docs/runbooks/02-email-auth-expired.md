# Runbook 02 — Read-Only Email Auth Expired

**Owner:** `SVC-005` (`email-sync-service`, `127.0.0.1:8005`) · **Tech PRD Ref:** §16, `SEC-004`, `FR-008.AC3`, `API-011`, `EVT-006`, `COM-004`

## 1. Symptoms
- Clicking **Check Emails** in **Application Tracker** fails with an authentication error and leaves all existing `TrackedApplication` records untouched (`FR-008.AC3`).
- In-product banner (`COM-004`) prompts: **"Email access expired — Reconnect read-only email"**.
- `EmailConnection` state in `DB-005` is `Expired`.

## 2. Safety Invariants (`SEC-004`)
- Email access is **strictly read-only** (`readonly=True` for IMAP, `gmail.readonly` scope for Gmail OAuth).
- Never store email passwords or OAuth tokens in SQLite or logs; keep them exclusively in `.env` (`chmod 600 .env`) loaded via `PORT-007 SecretStore`.

## 3. Resolution
1. **For IMAP (`EMAIL_ADAPTER=imap`):**
   - Generate a new App Password in your email provider's security settings.
   - Update `EMAIL_IMAP_APP_PASSWORD` in `.env` and ensure permissions: `chmod 600 .env`.
2. **For Gmail OAuth (`EMAIL_ADAPTER=gmail`):**
   - Re-authorize with `gmail.readonly` scope and update `EMAIL_GMAIL_REFRESH_TOKEN` in `.env` (`chmod 600 .env`).
3. **Reconnect & Verify:**
   - Restart `email-sync-service` (or `make down && make up` in Compose) so `SecretStore` reloads `.env`.
   - In **Settings / Setup Wizard** or **Tracker**, click **Reconnect Email** (`PUT /v1/email/connection`).
   - Confirm `/readyz` on `127.0.0.1:8005` returns `200` and **Check Emails** completes cleanly.
