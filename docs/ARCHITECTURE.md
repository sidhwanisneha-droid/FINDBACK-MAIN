# FindBack Architecture

## Components

```text
React + TypeScript + Vite
   |  /api and /uploads (development proxy)
   v
FastAPI routes -> schemas/auth dependencies -> services -> SQLAlchemy models
                                             |                 |
                                             v                 v
                                      matching/AI           configured DB
```

The frontend owns page navigation and user interaction. `frontend/src/api/client.ts` centralizes API requests and bearer-token handling; route/page components live under `frontend/src`. Vite serves the development client on port 5173 and proxies API/upload paths to port 8765.

The backend application is assembled in `backend/app/main.py`. Routers handle auth, items, matches, contact requests, notifications, users, claims/recovery, and administrator operations. Schemas define request/response contracts; SQLAlchemy models and the configured `DATABASE_URL` provide persistence. Startup initializes tables and runs the application's additive compatibility migrations.

## Main workflows

1. A student signs up or logs in and receives a bearer token.
2. An authenticated student creates a lost or found report, optionally with an image. Item routes persist report metadata and invoke matching where applicable.
3. Matching extracts or validates compatible image features, retrieves image and text candidates, unions them, and applies a shared score formula. Persisted matches contain component explanations and a decision threshold.
4. Participants can review matches, notifications, claims, private ownership verification, and recovery progress subject to route authorization.
5. Administrator routes apply server-side role checks and expose database-backed management and analytics.

## Persistence and privacy

SQLite is supported for local use; other SQLAlchemy database URLs require the corresponding driver and deployment setup. Never commit a local DB, uploads, `.env`, or user records. Private verification material is not part of public item responses. Claim/recovery actions are authorized by the API, not by client-side visibility alone.

## Configuration

`backend/app/config.py` resolves settings including `DATABASE_URL`, secrets, CORS, upload location, and matching defaults. `.env.example` documents safe placeholders. Production deployments need persistent independent secrets, explicit CORS origins, and an intentionally configured database. Vite's proxy configuration is not a production API gateway.

## Scaling note

The production search manager currently constructs/populates an exact FAISS `IndexFlatIP` index for search calls. This keeps exact normalized-vector similarity behavior but can impose repeated indexing cost as data grows. The 20,000-image experiment's prebuilt-index latency must not be interpreted as this full production path's end-to-end latency.
