# FindBack Final Technical Audit

Audit date: 2026-12-21
Scope: current source tree and installed local environment. This report does not imply a live browser session or production database write.

## Executive summary

FindBack contains a working FastAPI/React application, category-aware hybrid matching, a fixed hashed text scorer, MobileNetV3-Small image embeddings, FAISS retrieval, collection tooling, and dataset evaluation utilities. The complete backend test suite passed **109 tests**; Python compilation, the TypeScript check, and the frontend production build passed. A read-only synthetic validation evaluation ran successfully using already cached MobileNet weights.

The synthetic result is a pipeline smoke test only. It uses 3 validation queries and 9 labeled pairs, so its perfect hybrid ranking and ROC/PR values are not estimates of campus performance. Structural/image decoding validation passed, but this audit did not visually re-inspect all object identities. The genuine collection workspace has no registered objects, genuine photographs, verified identities, or labels. **REAL-WORLD ML BENCHMARK: BLOCKED BY DATA.**

This workspace has no Git metadata, so a repository diff could not be used to attribute pre-existing changes. In this audit pass, the files changed were `backend/app/ai/retrieval_metrics.py`, `backend/tests/test_retrieval_metrics.py`, and these two final audit documents.

## Architecture and configuration observed

- Frontend: React 18, TypeScript, Vite 5. The development proxy is configured for `127.0.0.1:8765`.
- Backend: FastAPI, SQLAlchemy, Pydantic, SQLite-compatible session/models, matching services, item/match/claim/admin routers.
- Image: torchvision MobileNetV3-Small `IMAGENET1K_V1`, 576-dimensional features from the feature stack and adaptive average pool. PIL RGB conversion, resize to 224×224, ImageNet normalization, CPU inference, and L2 normalization are encoded in the model ID. The evaluation run used a locally cached 10,306,551-byte checkpoint; no model download was attempted.
- Image search: FAISS inner-product top-list over normalized vectors. Shared `retrieve_candidate_union` combines the image and positive-score text top lists, deduplicates IDs, and the production path applies the shared `score_candidate` formula with deterministic final ordering.
- Text: `findback-hash-tfidf-v1`, a fixed HashingVectorizer word unigram/bigram channel plus character `char_wb` 3–5-gram channel. Sublinear term frequency, constant frozen IDF=1, per-channel L2 normalization, and weighted concatenation make query/candidate-set scoring deterministic and avoid per-request fitting. It is lexical similarity, not semantic language understanding.
- Runtime defaults observed: image 0.70, text 0.30, context 0.10, category 0.05, threshold 0.70. No production matching settings were changed by this audit.
- Configuration: `DATABASE_URL` is required by `backend/app/config.py`. `VERIFICATION_SECRET` falls back to the JWT secret and then a development default. Do not use those defaults in a deployment. The database file present is `backend/findback_demo.sqlite3` (188,416 bytes); it was not opened or modified during this audit. No active `DATABASE_URL` value was printed or inferred.

## Phase completion checklist

| Area | Status | Evidence / remaining condition |
|---|---|---|
| Real-world collection tooling | PARTIAL | Read-only checker returned `EMPTY`; controls and schemas exist, but manual evidence/labels are absent. |
| Synthetic dataset structure | PASS | 20 identities, 100 images, grouped train/validation/test splits; workspace 950,657 bytes. Evaluator validation completed. |
| Synthetic visual identity consistency | NOT TESTED | Image decoding/metadata validation does not prove every variation depicts the same intended object; no fresh visual inspection is claimed here. |
| Image pipeline | PASS | Source provenance and normalization inspected; validation evaluator used cached MobileNet CPU weights and completed. Edge behavior covered by matching tests. |
| Text pipeline | PASS | Shared fixed hashed space and empty-text handling inspected; unit/evaluation tests passed. Semantic quality is not established. |
| Hybrid pipeline | PASS | Shared score and image/text union used by production-aligned evaluator; synthetic smoke evaluation passed. |
| Classification/retrieval metrics | PASS | Metrics and manual known-answer tests passed; metrics are only useful with representative labels. |
| Threshold discipline | PARTIAL | Validation-only selector and frozen-artifact checks exist. This run used explicit 0.70, not a frozen validation-selected artifact. |
| Backend automated verification | PASS | `python -m pytest -q`: 109 passed. Tests include temporary/TestClient workflows, not live server/browser verification. |
| Frontend type/build verification | PASS | local `tsc --noEmit` and `npm.cmd run build` passed. |
| Live browser/backend integration | NOT TESTED | No live browser workflow or HTTP integration was executed in this audit. |
| Genuine ML benchmark | BLOCKED BY DATA | Zero genuine photos and zero verified labels in `real_world_v1`. |
| Production readiness | PARTIAL | Local automated checks pass, but deployment security/configuration, genuine evaluation, and live operations remain unverified. |

## Image retrieval audit

`MobileNetFeatureExtractor` pins a torchvision weight enum and an explicit model/preprocessing ID. It converts images to RGB, resizes to 224×224, normalizes with ImageNet means/standard deviations, pools the 576-channel feature map, rejects non-finite/zero vectors, and L2-normalizes. Compatible-vector checks reject mismatched model IDs/dimensions before use. FAISS uses inner product, equivalent to cosine ranking only when embeddings are normalized.

The dataset evaluator checks the Torch checkpoint cache before calling the production extractor, avoiding a download when absent. During this audit it reported `[AI Engine] MobileNetV3-Small ready (Dimension: 576, Device: CPU)` and completed the synthetic validation run. The evaluator used the first image per report for production-pipeline parity, while exhaustive image scoring considers available image vectors; this difference is documented in `backend/scripts/evaluate_matching_dataset.py`.

Automated tests passed for provenance, normalization/retrieval, and missing-model behavior. This audit did not re-run an exhaustive matrix of corrupted/unsupported image cases as live HTTP uploads. FAISS had one transient Windows DLL initialization failure during a focused test invocation; a retry collected and passed the suites, and the full suite later passed. This is recorded as local native-library flakiness rather than hidden.

## Text and hybrid matching

Text uses a shared, fixed feature space; no vocabulary/IDF is refit over a request’s candidates. Missing query text returns zero scores, and an empty candidate list returns an empty list. Scores are cosine similarities clipped to [0,1]. Character n-grams provide some spelling variation tolerance but do not infer that different words are semantically equivalent.

`score_candidate` clips inputs, computes a weighted image/text average, then adds contextual contributions:

```text
base = (IMAGE_WEIGHT × image_similarity + TEXT_WEIGHT × text_similarity)
       / max(IMAGE_WEIGHT + TEXT_WEIGHT, 1e-12)
context = CONTEXT_WEIGHT × (location_relevance + date_relevance) / 2
          + CATEGORY_WEIGHT × category_compatibility
final = clip(base + context, 0, 1)
```

Unknown/missing location, date, or category produces a zero component; it does not silently become a perfect match. Location compares case-folded campus locations. Date relevance decays linearly to zero at 30 days; invalid/missing dates yield zero. Matching combines image and text candidate lists, deduplicates IDs, and reranks union members by the shared hybrid score. The exhaustive evaluator and production-pipeline evaluator are separately reported; neither is mislabeled as the other.

## Synthetic benchmark

All values below are **SYNTHETIC BENCHMARK — NOT REAL-WORLD PERFORMANCE**. This run evaluated only `validation`, with the unchanged explicit threshold 0.70 and no frozen artifact. It did not select a threshold. Dataset totals: 20 physical identities, 40 reports (28 train / 6 validation / 6 test), 214 pair labels (196 / 9 / 9), 100 images. Validation therefore contains 3 lost queries, 3 found candidates per query, 3 positive pairs, and 6 negative pairs.

| Metric at threshold 0.70 | Image-only | Text-only | Hybrid |
|---|---:|---:|---:|
| TP / FP / TN / FN | 3 / 1 / 5 / 0 | 0 / 0 / 6 / 3 | 3 / 0 / 6 / 0 |
| Accuracy | 0.8889 | 0.6667 | 1.0000 |
| Precision | 0.7500 | 0.0000 | 1.0000 |
| Recall / sensitivity | 1.0000 | 0.0000 | 1.0000 |
| F1 | 0.8571 | 0.0000 | 1.0000 |
| Specificity | 0.8333 | 1.0000 | 1.0000 |
| ROC-AUC | 1.0000 | 1.0000 | 1.0000 |
| Average precision / PR-AUC | 1.0000 / 1.0000 | 1.0000 / 1.0000 | 1.0000 / 1.0000 |
| Precision@1 / Precision@5 | 1.0000 / 0.3333 | 1.0000 / 0.3333 | 1.0000 / 0.3333 |
| Recall@1 / Recall@5 | 1.0000 / 1.0000 | 1.0000 / 1.0000 | 1.0000 / 1.0000 |
| MRR | 1.0000 | 1.0000 | 1.0000 |

Precision@K in the existing metric implementation divides hits by `min(K, candidate_count)`; there are three candidates here, hence P@5 = 1/3. Recall@K divides relevant items found in the top K by all relevant items for each complete query, then macro-averages over queries with at least one positive. MRR also macro-averages those queries. Pair classification is micro-counted over explicitly labeled pairs.

The production candidate union retrieved 3/3 relevant candidates (candidate recall 1.0); mean candidate pool was 3. Image/text limits were 100, which exceed this tiny gallery. Production-pipeline ranking had R@1=1, R@5=1, MRR=1, and P@5=1/3. These results are easy because the candidate pool is only three and synthetic reports share a small controlled description vocabulary and aligned identity/category structure. The labels are same-object identity pairs. A perfect ranking metric does not mean the threshold classifier is perfect for every method: text’s positive scores top out below 0.70, despite separating positives from negatives perfectly in this tiny set.

Measured production-pipeline validation latency in one run (3 queries, Windows CPU, warm model already loaded; `perf_counter`; includes per-query text scoring/selection, vector preparation, FAISS search, union scoring and sorting; excludes one-time image extraction and external I/O): image retrieval mean 0.239 ms, text retrieval mean 5.641 ms, hybrid ranking mean 0.223 ms, total mean 6.167 ms, total p95 6.337 ms. With only three samples, p95 is descriptive and not a stable service-level estimate. Peak memory was not measured. Checkpoint bytes were not included in the dataset storage total.

## Metric implementation and conventions

`backend/app/ai/retrieval_metrics.py` now exposes confusion counts, accuracy, precision, recall/sensitivity, F1, specificity, FPR, FNR, NPV, balanced accuracy, and MCC. Undefined class-conditioned metrics are `null`; precision is 0 when no positive predictions; F1 is 0 if both defined precision/recall sum to zero. MCC is zero for a zero denominator when both actual classes are present, and null if an actual class is absent. The top-level confusion matrix is unavailable until both label classes exist; detailed raw counts remain in the nested diagnostic block.

ROC curve and ROC-AUC use continuous scores grouped at tied values (not thresholded predictions). ROC requires both labels. Average precision is the step sum of precision × recall increments; `pr_auc` is separate trapezoidal integration over grouped PR points. These can differ. Threshold analysis is descriptive and does not select a threshold. Validation threshold selection is implemented separately and rejects non-validation split names; test evaluation requires a matching frozen validation artifact through the CLI.

Metric tests manually verify a four-pair example: TP=1, FP=1, TN=1, FN=1; accuracy/precision/recall/F1/specificity/balanced accuracy=0.5; MCC=0; ROC-AUC=0.75; AP=5/6; trapezoidal PR-AUC=19/24. Additional tests cover ties, a single class, missed retrieval, incomplete query exclusion, no-positive queries, multiple positives, empty pools, and duplicate candidate rejection.

## Real-world readiness, storage, and privacy

The read-only collection checker returned `collection_state=EMPTY`, `evaluation_approval_status=NOT_APPROVED_FOR_EVALUATION`, `research_approval_status=NOT_GRANTED_BY_THIS_TOOL`, 0 registered objects, 0 verified identities, 0 genuine photographs, 0 fabricated labels, and 0 positive/negative pairs. There are 30 planning slots; they are not counted as objects. Workspace size is 5,854 bytes against the 100 MiB limit. No manual approval is represented as granted.

To unblock genuine evaluation, collectors still need to register actual physical objects, capture and independently register genuine permitted photos, provide independently written lost/found reports, obtain a separate identity review, annotate positive and negative candidate pairs, complete privacy review, and obtain human research/evaluation approval. The tooling can validate declared provenance and hashes, but cannot prove that a human’s camera-origin attestation is truthful.

`synthetic_v1` remains unchanged at 950,657 bytes. The production demo SQLite file was not read or modified. No secrets or personal dataset fields were copied into this report.

## Backend, frontend, and security verification

- Backend: final full suite `python -m pytest -q` from `backend`: **109 passed in 43.63s**. The final directly affected metric/evaluator subset passed **18 tests**. `python -m compileall -q app scripts tests`: exit 0. Tests use isolated fixtures/TestClient for selected authentication, claims, admin/evaluation, migrations, and matching behavior.
- Frontend: `frontend\node_modules\.bin\tsc.cmd --noEmit`: exit 0. `npm.cmd run build`: exit 0; Vite 5.4.21 built 55 modules.
- Dataset tools: real-world checker exit 0 and correctly returned EMPTY/not approved; synthetic validation evaluation exited 0.
- Live HTTP and browser: not verified. A controlled foreground Uvicorn attempt used a temporary SQLite URL (`sqlite:///an isolated temporary SQLite database outside the project workspace`) on port 8765, after confirming the port was free. `curl.exe -i --max-time 8 http://127.0.0.1:8765/api/health` failed with `curl: (28) Failed to connect to 127.0.0.1:8765 after 1015 ms: Could not connect to server`. Uvicorn startup messages appeared only when the foreground session was interrupted, so there is no observed successful HTTP status/body. The process was stopped; no port cycling or production DB access followed. Browser connectivity remains not tested.
- Security observations: `allow_origins=["*"]` with credentials enabled is broader than a production campus deployment should use. `VERIFICATION_SECRET` can reuse the JWT secret and has a development fallback. Deployment must supply a separate high-entropy verification secret and an explicit CORS allow-list. These were not changed because doing so without the deployment’s origin/secret configuration could break the current local demo.
- Startup catches database initialization errors and prints a warning rather than failing startup; an operator should verify database readiness separately. This audit did not connect to the configured application database because `DATABASE_URL` is runtime-only and production/demo data must remain untouched.

## Dependencies and resource limits

No packages were installed. No external dataset or model was downloaded. The project’s frontend lockfile/dependencies exist; backend has no `requirements.txt` at the inspected backend root, so dependency reproducibility is incomplete. Synthetic workspace: 104 files, 950,657 bytes. Real-world workspace: 8 files, 5,854 bytes. Available disk was approximately 90.9 GiB at initial check. Memory peak and a representative multi-query production load test were not measured.

## Readiness verdicts

| Decision | Verdict | Reason |
|---|---|---|
| Local demonstration | PARTIAL | Unit/API tests and production build pass, but this audit did not keep live servers running or verify a browser workflow. |
| Live demonstration | NOT TESTED | No live HTTP/browser session was executed. |
| Software testing | PASS | 109 backend tests, compile, TypeScript check, and frontend build pass. |
| Synthetic ML pipeline testing | PASS | Evaluation executed on the grouped synthetic validation split; only a smoke test. |
| Genuine ML benchmarking | BLOCKED BY DATA | No genuine photos or verified labels. |
| Portfolio presentation | PARTIAL | Good software evidence is available; label synthetic metrics clearly and avoid claiming benchmark validity. |
| Production deployment | PARTIAL | No live deployment or browser test, no genuine benchmark, and deployment CORS/secrets/database configuration need environment-specific verification. |

## Remaining work

1. Collect and independently review genuine data with consent/privacy controls; do not use synthetic metrics as a substitute.
2. Generate a validation-frozen threshold artifact from the genuine validation split and evaluate the held-out test split once.
3. Run actual local HTTP and browser workflows against a temporary SQLite database, including uploads and match display.
4. Set deployment CORS origins and independent JWT/verification secrets; add a reproducible backend dependency lock/manifest.
5. Measure memory and latency with enough representative queries to make tail statistics useful.
