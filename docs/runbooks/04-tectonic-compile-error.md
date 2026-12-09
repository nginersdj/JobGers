# Runbook 04 — Tectonic PDF Compile Error

**Owner:** `SVC-003` (`pack-service`, `127.0.0.1:8003`) · **Tech PRD Ref:** §16, `ADR-008`, `PORT-004`, `SEC-007`, `FR-006.AC3`

## 1. Symptoms
- Clicking **Download PDF** in **Application Pack Editor** returns a formatting/compile warning instead of a `.pdf` binary.
- `SVC-003` (`POST /v1/packs/{id}/export/pdf`) logs a `tectonic` non-zero exit code.
- **User Impact Mitigation (`FR-006.AC3`):** The UI automatically provides the `.tex` source and plain-text copy fallback so the user is never blocked from applying.

## 2. Diagnosis
1. Verify `tectonic` (`0.17.0`) is installed and executable at `TECTONIC_BIN_PATH` (default `tectonic`):
   ```bash
   which tectonic && tectonic --version
   ```
2. Inspect `pack-service` logs for the compile failure (note: logs never contain raw resume text per `SEC-002`):
   ```bash
   grep "tectonic\|pdf_render_failed" data/logs/pack.jsonl | tail -n 20
   ```
3. Common root causes:
   - **Unescaped LaTeX metacharacters (`SEC-007`):** Characters `\`, `%`, `$`, `&`, `#`, `_`, `{`, `}`, `~`, `^` in user edits or bullet text.
   - **Missing/corrupt Tectonic binary or offline bundle cache:** `tectonic` cannot find its binary or cached LaTeX packages inside `Dockerfile.pack`.
   - **Timeout:** Compilation exceeded the 15s timeout.

## 3. Resolution
1. **Immediate User Workaround:** Use **Download `.tex` / Plain Text** or **Copy** in `ExportToolbar` (`FR-006.AC3`) — all user edits are preserved.
2. **Fix Binary / Environment:**
   - Local bare-metal: ensure `TECTONIC_BIN_PATH` in `.env` points to `tectonic` `0.17.0`.
   - Docker: rebuild `pack-service` image (`docker compose -f infra/docker-compose.yml build pack-service && make up`) so the pre-warmed Tectonic cache is intact.
3. **Fix LaTeX Escaping Regression (if triggered by specific characters):**
   - Run `SVC-003` unit & Tectonic integration tests:
     ```bash
     uv run pytest services/pack/tests/
     ```
