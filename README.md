# FindBack

FindBack is a campus lost-and-found application that helps students report items and review possible lost/found matches. It combines image similarity, lexical text similarity, and lightweight context signals. This repository includes a React client, FastAPI service, evaluation tooling, and explicitly separated synthetic and product-catalogue evidence.

## Problem and motivation

Campus lost-property desks often receive incomplete descriptions and many reports. FindBack provides searchable reports and candidate suggestions so people can review potentially related items. Suggestions support human review; they do not establish ownership or guarantee a match.

## Features

- Student registration, login, profiles, lost/found reports, image uploads, browse/search, and report management.
- Candidate matching with image, text, location, date, and category components; match records expose their score explanation.
- Notifications, contact requests, claims with private verification, recovery tracking, and administrator views.
- Dataset validation, grouped splitting, labelled-pair evaluation, and unlabelled retrieval experiments.

## Architecture

The React/Vite frontend calls the FastAPI backend through `/api`; Vite proxies `/api` and `/uploads` to `127.0.0.1:8765` during development. FastAPI uses SQLAlchemy models and a configured database URL. See [architecture](docs/ARCHITECTURE.md), [ML pipeline](docs/ML_PIPELINE.md), and [project structure](docs/PROJECT_STRUCTURE.md).

## Technology

- Frontend: React 18, TypeScript, React Router, Vite.
- Backend: FastAPI, Pydantic, SQLAlchemy, SQLite-compatible persistence.
- Image retrieval: torchvision MobileNetV3-Small, Pillow, NumPy, FAISS CPU.
- Text matching: scikit-learn HashingVectorizer word and character channels.
- Testing/evaluation: pytest, dataset-specific Python scripts, existing labelled fixtures.

## Matching pipeline

Image vectors use the pinned MobileNetV3-Small ImageNet weights, RGB 224×224 preprocessing, ImageNet normalization, and 576-dimensional L2-normalized features. Text uses a shared fixed hashing space; it does not fit a new vocabulary or IDF for each request. Production candidate generation unions image-retrieved and text-ranked candidates, deduplicates them, then reranks with the shared score formula. Defaults are image 0.70, text 0.30, context 0.10, category 0.05, and threshold 0.70. These are implementation settings, not evidence of accuracy. Details and limitations are in [docs/ML_PIPELINE.md](docs/ML_PIPELINE.md).

## Database and authentication

The backend requires `DATABASE_URL`. SQLite works for local development; copy `.env.example` to `.env` and use a local SQLite URL. The example contains placeholders only. Authentication uses bearer tokens. Before deployment, configure durable independent JWT and verification secrets and an explicit CORS origin list. Keep `.env`, local databases, uploads, and user data private. Administrator endpoints enforce the stored administrator role. The current source has no administrator provisioning command, and the `FINDBACK_ADMIN_EMAILS` setting is not consumed by a provisioning workflow; do not assume that setting grants access. No default administrator credentials are included.

## Setup

Prerequisites: Python 3.11 or the version supported by the pinned dependencies, Node.js/npm, and sufficient disk for the CPU PyTorch/torchvision packages. The backend pins CPU-specific PyTorch builds; a fresh environment needs a package source that provides those exact builds. This repository does not configure an extra package index. No model download is required when the pinned checkpoint is already available locally; first model initialization may otherwise need the configured torchvision weights source. Do not use a production database for local tests.

1. Create and activate a Python virtual environment. Install backend runtime and test requirements in the backend directory:

   ```powershell
   cd backend
   python -m pip install -r requirements-dev.txt
   ```

2. From the repository root, copy `.env.example` to `.env`, then set a local database URL and development secrets. The sample SQLite URL is relative to the backend working directory when Uvicorn starts there.

3. Start the backend from `backend`:

   ```powershell
   python -m uvicorn app.main:app --host 127.0.0.1 --port 8765 --log-level info
   ```

   Health endpoint: `http://127.0.0.1:8765/api/health`.

4. In another terminal, install frontend dependencies and start Vite:

   ```powershell
   cd frontend
   npm.cmd install
   npm.cmd run dev -- --host 127.0.0.1
   ```

   Open `http://127.0.0.1:5173`. The Vite proxy is configured for backend port 8765. A deployed frontend needs a reverse proxy or equivalent routing for `/api` and `/uploads`; the Vite proxy is development-only.

## Checks

From `backend`:

```powershell
python -m pytest -q
python -m compileall -q app scripts tests
```

From `frontend`:

```powershell
npm.cmd run build
```

There is no separate frontend test script. These commands verify automated backend tests, Python compilation, TypeScript compilation, and the production bundle; they are not a live browser or deployment test.

## Evaluation and evidence

See [docs/EVALUATION.md](docs/EVALUATION.md) and the detailed [final evaluation report](docs/FINAL_ML_EVALUATION_REPORT.md). The evidence has distinct scopes:

- **Synthetic benchmark:** 20 generated object identities, 100 generated images, object-grouped splits. Results are a small software-pipeline check, not campus performance.
- **ABO v1:** 20 commercial catalogue product identities and 40 catalogue images. It is exploratory product-catalogue retrieval, not lost/found matching or independent physical-item views.
- **20,000-image ABO experiment:** unlabelled nearest-neighbor and throughput engineering only; no accuracy metrics. Its 5.4 ms mean search timing used a prebuilt FAISS index and is not end-to-end production latency.
- **Real-world campus data:** no genuine labelled benchmark has been collected; real-world model performance is unknown.

The synthetic hybrid result is not a real-world accuracy claim. The small ABO results do not establish that hybrid matching outperforms text matching. Use any reported metrics only with their dataset, split, protocol, and limitations.

## Known limitations and future work

- Genuine consented campus reports and independently reviewed labels are needed for meaningful evaluation.
- The production FAISS manager currently builds an exact `IndexFlatIP` index during a search call; this adds work as the report pool grows.
- Text similarity is lexical hashing, not semantic understanding. Context boosts are simple and missing signals contribute zero.
- Existing catalogue and synthetic evaluation sets are small and not representative of campus use.
- No administrator provisioning workflow is included; an operator must establish the role through a separately controlled process before admin endpoints can be used.
- Live browser workflows and production deployment are not certified by unit tests/build checks alone.

Future work should focus on collecting privacy-reviewed genuine data, representative held-out evaluation, measuring retrieval load with realistic report volumes, and deployment-specific security/configuration checks before changing weights or thresholds.

## Project organization

See [docs/PROJECT_STRUCTURE.md](docs/PROJECT_STRUCTURE.md). Application code remains in its existing locations to preserve imports, scripts, and runtime paths.
