# Project Structure

```text
.
├── backend/
│   ├── app/                 # FastAPI routes, schemas, services, ORM, AI
│   ├── scripts/             # Collection, validation, split, evaluation tools
│   ├── tests/               # pytest tests and isolated API workflows
│   ├── requirements.txt     # Runtime dependencies
│   └── requirements-dev.txt # Runtime plus pytest
├── frontend/
│   ├── src/                 # React pages, API client, components, styles
│   ├── package.json         # Runtime and development dependencies/scripts
│   └── vite.config.ts       # Dev server and API/upload proxy
├── data/
│   ├── ground_truth/        # Synthetic and real-world collection workspaces
│   ├── external_benchmarks/ # ABO catalogue benchmark and provenance
│   └── experiments/         # Reproducible engineering experiment artifacts
├── docs/                    # Architecture, evaluation, audits, collection guides
├── .env.example             # Safe configuration template
└── README.md
```

Large or private runtime artifacts are not application source. `.gitignore` excludes local databases, logs, environment files, uploads, caches, source backup, and reproducible embedding/index binaries while retaining small manifests, reports, metrics, and dataset documentation. Review all data and licence terms before publishing any dataset images. Existing application paths remain unchanged to preserve imports and runtime behavior.

## Dependency roles

`backend/requirements.txt` contains packages imported by the runtime, including API/ORM, image, ML, and authentication dependencies. `backend/requirements-dev.txt` includes that runtime file and pins pytest for tests. The frontend package manifest separates React/router runtime packages from TypeScript, Vite, and build tooling. This documentation does not install or upgrade dependencies.
