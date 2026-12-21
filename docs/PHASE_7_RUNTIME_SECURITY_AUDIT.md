# Phase 7 — Runtime, Security and Live Integration Audit

## Scope and evidence

This pass inspected the backend settings, database initialization, CORS setup, JWT and claim verification code, image upload handling, frontend API client and Vite proxy. It did not change matching formulas, weights, threshold, datasets, or a production database. No packages or models were downloaded or installed.

The runtime check used a separate SQLite URL at `an isolated temporary SQLite database outside the project workspace` and an isolated temporary upload directory. Uvicorn logged startup on `127.0.0.1:8765` (PID 16724); Vite logged ready at `http://127.0.0.1:5173/`. In this execution environment, subsequent `curl.exe` requests to both loopback listeners failed, so no live HTTP/API/browser workflow is claimed. The processes were interrupted after the network check; no listener was reported available afterward. A TestClient test is not a substitute for that live check.

## Changes

- `backend/app/config.py`: replaced predictable auth-secret defaults with independent process-random development secrets; production requires independent 32-character JWT and verification secrets and explicit comma-separated CORS origins. Wildcard origins are rejected. `DATABASE_URL` remains required and its error is explicit.
- `backend/app/main.py`: CORS now uses configured origins. Database initialization failure is logged without the potentially sensitive connection exception and aborts startup instead of allowing a misleading healthy service.
- `backend/app/routes/claims.py`: new `v2:` answer hashes continue to use `VERIFICATION_SECRET`. Legacy unversioned HMAC hashes are checked only when an operator explicitly supplies `LEGACY_VERIFICATION_SECRET`; they are never implicitly checked with the JWT secret.
- `backend/app/utils/image_utils.py`: reads at most 10 MiB plus one byte, rejects oversized data with HTTP 413, verifies image decoding and declared extension/content agreement, normalizes image mode, and ensures generated destination paths remain inside the upload directory. Failed saves clean up partial output.
- `backend/tests/test_runtime_security.py`: configuration, database URL, upload boundary/format, CORS and startup-failure regression tests.
- `backend/tests/test_claim_workflow.py`: legacy hash coverage now proves that migration-key opt-in is required and uses a test-scoped monkeypatch.
- `backend/requirements.txt`: records the locally verified runtime package versions. PyMySQL was absent from this environment and is intentionally not represented as installed; a MySQL deployment needs its driver provisioned separately. SQLite does not need it.
- `.env.example`: documents explicit environment, SQLite demo URL, independent secrets, migration-only legacy secret, and explicit CORS origins. Existing `.env` files were not present or modified.

## Verification results

- Full backend suite, after the final test additions: **121 tests passed** (see command output from `python -m pytest -q`; final exit code 0).
- Focused runtime/security, claim, and migration tests: **15 passed** (exit code 0).
- Python compile check: `python -m compileall -q app tests` completed with exit code 0.
- Frontend TypeScript: `npx.cmd tsc --noEmit` completed with exit code 0. There is no `typecheck` npm script; `npm.cmd run typecheck` returned “Missing script: typecheck”.
- Frontend production build: `npm.cmd run build` completed successfully; Vite transformed 55 modules.
- CORS and database-startup failure behavior: exercised in-process with FastAPI TestClient; only the explicitly configured frontend origin receives the allow-origin response, and database initialization exceptions abort startup.
- Live backend and frontend: startup messages were observed, but HTTP checks could not connect from this environment. `curl.exe` to `127.0.0.1:8765/api/health` and to `127.0.0.1:5173/` failed with connection errors. Therefore API health, proxy communication, signup/login, reports, upload retrieval and matching were not live-verified in this pass.
- ML matching smoke test: not performed live. No model download was attempted, and production score configuration was not changed.

## Configuration notes

Development without configured secrets gets independent random secrets for that process; tokens and newly created verification hashes will not remain verifiable across restart unless explicit values are configured. Production startup rejects missing/short or shared JWT and verification secrets and rejects wildcard CORS. Set a distinct `LEGACY_VERIFICATION_SECRET` only if existing unversioned claim hashes need to remain verifiable, then remove it after migration/retirement. Existing `v2:` hashes remain keyed by `VERIFICATION_SECRET`, so production operators must retain that key.

SQLite initialization remains supported through SQLAlchemy. Uvicorn reported application startup complete with the isolated temporary path configured, which means the startup callback returned; its application-level initialization print was not captured in the terminal output. Live database reads/writes were not verified over HTTP because the listener was unreachable from the tool environment.

## Remaining blockers and risks

1. Repeat the HTTP health, browser, registration/login, lost/found upload, browse, matching, and persistence checks in a Windows session where local TCP listeners are reachable. This is the principal unverified integration requirement.
2. The local environment has no PyMySQL. SQLite is available; MySQL is not verified here.
3. Existing Pydantic class-based `Config` and FastAPI `on_event` APIs emit deprecation warnings under the installed versions. They work in the test suite but should be migrated in a separate compatibility task.
4. Do not deploy with example secrets. Configure durable, independent production keys and explicit deployment origins first.
