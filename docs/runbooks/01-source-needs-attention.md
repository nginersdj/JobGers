# Runbook 01 — Job Source Stuck in `NeedsAttention`

**Owner:** `SVC-002` (`discovery-service`, `127.0.0.1:8002`) · **Tech PRD Ref:** §16, `SM-001`, `API-004`, `EVT-006`, `COM-004`

## 1. Symptoms
- A configured `JobSource` in **Daily Feed → Sources** shows status **`NeedsAttention`** (amber/red badge).
- An in-product notification (`EVT-006` / `COM-004`) reports consecutive fetch failures or an unreachable URL.
- After 5 consecutive failures, `SVC-002` trips the per-source circuit breaker and skips that source during `Fetch New Jobs` so healthy sources are unaffected.

## 2. Diagnosis
1. Inspect the source error message in the **Job Sources** UI or via `API-004`:
   ```bash
   curl -s -H "X-Jobgers-Session: $JOBGERS_SESSION_SECRET" http://127.0.0.1:8002/v1/sources | jq '.items[] | select(.status=="NeedsAttention")'
   ```
2. Check `discovery-service` structured logs (no PII/secrets) for the `correlation_id` or `source_id`:
   ```bash
   grep "NeedsAttention\|source_fetch_failed" data/logs/discovery.jsonl | tail -n 20
   ```
3. Common root causes:
   - **Malformed or moved career URL:** Company migrated from custom HTML to Greenhouse/Lever or changed URL path (`HTTP 404` / DNS error).
   - **Apify Actor ID / token issue (`INT-002`):** `APIFY_API_TOKEN` expired or `APIFY_LINKEDIN_ACTOR_ID` / `APIFY_NAUKRI_ACTOR_ID` changed.
   - **Temporary rate limit / timeout:** External portal timed out (>30s).

## 3. Resolution
1. **Fix or Pause the Source (UI or `API-004`):**
   - In **Job Sources**, click **Edit** to update the URL, or click **Pause** to silence repeated warnings (`COM-004`).
   - Re-enabling/saving a corrected URL resets the failure counter and transitions `NeedsAttention → Active`.
2. **Swap Apify Actor ID or Token (if Apify source failed):**
   - Update `APIFY_API_TOKEN` or `APIFY_LINKEDIN_ACTOR_ID` in `.env` (`chmod 600 .env`).
   - Restart `discovery-service` (`make down && make up` or restart local dev process).
3. **Verify:**
   - Click **Fetch New Jobs** and confirm `SVC-002` `/readyz` returns `200` and the source transitions to `Active`.
