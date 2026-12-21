from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.config import settings

_engine = None
_SessionLocal = None

def get_engine():
    global _engine
    if _engine is None:
        db_url = settings.DATABASE_URL
        _engine = create_engine(
            db_url,
            pool_recycle=3600,
            pool_pre_ping=True,
            echo=False
        )
    return _engine

def get_session_factory():
    global _SessionLocal
    if _SessionLocal is None:
        engine = get_engine()
        _SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return _SessionLocal

def get_db():
    session_factory = get_session_factory()
    db = session_factory()
    try:
        yield db
    finally:
        db.close()

def init_db():
    from app.database.base import Base
    import app.models.user
    import app.models.item
    import app.models.match
    import app.models.contact
    import app.models.notification
    import app.models.claim

    engine = get_engine()
    Base.metadata.create_all(bind=engine)
    # Additive upgrades for existing installations; preserves all existing rows.
    from sqlalchemy import inspect, text
    upgrades = {
        "users": {"is_admin": "BOOLEAN NOT NULL DEFAULT 0"},
        "claims": {"reviewer_note": "TEXT"},
        "items": {
            "category": "VARCHAR(80)",
            "verification_question": "VARCHAR(500)",
            "verification_answer_hash": "VARCHAR(256)",
            # Legacy vectors remain unknown and are excluded from image comparisons.
            "embedding_model": "VARCHAR(160)",
        },
        "matches": {
            "text_scorer_version": "VARCHAR(80)",
            "location_relevance": "FLOAT NOT NULL DEFAULT 0",
            "date_relevance": "FLOAT NOT NULL DEFAULT 0",
            "category_compatibility": "FLOAT NOT NULL DEFAULT 0",
            "context_score": "FLOAT NOT NULL DEFAULT 0",
            "threshold": "FLOAT NOT NULL DEFAULT 0.70",
            "decision": "VARCHAR(20) NOT NULL DEFAULT 'MATCH'",
        },
        "evaluation_pairs": {"text_scorer_version": "VARCHAR(80)"},
    }
    inspector = inspect(engine)
    with engine.begin() as connection:
        for table, columns in upgrades.items():
            present = {column["name"] for column in inspector.get_columns(table)}
            for name, definition in columns.items():
                if name not in present:
                    connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {definition}"))
