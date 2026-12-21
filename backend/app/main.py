from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from app.config import settings
from app.database.session import init_db
from app.routes import auth, items, matches, contact, notifications, users, claims, admin

app = FastAPI(
    title="FindBack API",
    description="Campus Lost & Found with MobileNetV3-Small & FAISS Vector Matching",
    version="1.0.0"
)

# CORS setup
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static file serving for uploads
uploads_path = settings.UPLOAD_DIR
uploads_path.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(uploads_path)), name="uploads")

# Include API Routers
app.include_router(auth.router)
app.include_router(items.router)
app.include_router(matches.router)
app.include_router(contact.router)
app.include_router(notifications.router)
app.include_router(users.router)
app.include_router(claims.router)
app.include_router(admin.router)

@app.on_event("startup")
def on_startup():
    print("[FindBack] Starting up... Initializing database tables.")
    try:
        init_db()
        print("[FindBack] Database initialization complete.")
    except Exception as exc:
        # Do not serve a healthy API when startup migrations/connectivity failed.
        print(f"[FindBack] Database initialization failed ({type(exc).__name__}). Check DATABASE_URL and database availability.")
        raise RuntimeError("FindBack database initialization failed; startup aborted.") from exc

@app.get("/api/health")
def health_check():
    return {
        "status": "healthy",
        "app": "FindBack",
        "tagline": "From Lost to Found."
    }
