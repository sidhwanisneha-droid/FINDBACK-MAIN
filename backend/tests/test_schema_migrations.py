import shutil
import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text, inspect
from app.database import session as database_session

def test_additive_upgrade_preserves_existing_rows(monkeypatch, tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'legacy.sqlite3'}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, email VARCHAR(255) NOT NULL)"))
        conn.execute(text("INSERT INTO users (id,email) VALUES (7,'preserve@example.invalid')"))
        conn.execute(text("CREATE TABLE items (id INTEGER PRIMARY KEY, user_id INTEGER, type VARCHAR(10))"))
        conn.execute(text("INSERT INTO items (id,user_id,type) VALUES (11,7,'LOST')"))
        conn.execute(text("CREATE TABLE matches (id INTEGER PRIMARY KEY)"))
        conn.execute(text("INSERT INTO matches (id) VALUES (13)"))
    monkeypatch.setattr(database_session, "get_engine", lambda: engine)
    database_session.init_db()
    inspector = inspect(engine)
    assert "is_admin" in {c["name"] for c in inspector.get_columns("users")}
    assert {"category", "verification_question", "verification_answer_hash", "embedding_model"} <= {c["name"] for c in inspector.get_columns("items")}
    assert {"location_relevance", "date_relevance", "category_compatibility", "context_score", "threshold", "decision", "text_scorer_version"} <= {c["name"] for c in inspector.get_columns("matches")}
    assert "text_scorer_version" in {c["name"] for c in inspector.get_columns("evaluation_pairs")}
    with engine.connect() as conn:
        assert conn.execute(text("SELECT id FROM users")).scalar_one() == 7
        assert conn.execute(text("SELECT id FROM items")).scalar_one() == 11
        assert conn.execute(text("SELECT id FROM matches")).scalar_one() == 13
    engine.dispose()


def test_demo_database_copy_migration_preserves_existing_records(monkeypatch, tmp_path):
    """Run the additive initializer on a copy, never on the user's live DB."""
    source = Path(__file__).resolve().parents[1] / "findback_demo.sqlite3"
    if not source.exists():
        pytest.skip("Existing demo SQLite database is not present")
    copied = tmp_path / "findback_demo_copy.sqlite3"
    shutil.copy2(source, copied)

    def counts(path):
        # This is the temporary copy, never the source database.
        connection = sqlite3.connect(str(path))
        try:
            tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            return {name: connection.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
                    for name in ("users", "items", "matches", "claims", "recovery_cases",
                                 "recovery_actions", "evaluation_pairs", "contact_requests", "notifications")
                    if name in tables}
        finally:
            connection.close()

    before = counts(copied)
    engine = create_engine(f"sqlite:///{copied.as_posix()}")
    monkeypatch.setattr(database_session, "get_engine", lambda: engine)
    database_session.init_db()
    assert counts(copied) == before
    inspector = inspect(engine)
    assert "embedding_model" in {column["name"] for column in inspector.get_columns("items")}
    assert "text_scorer_version" in {column["name"] for column in inspector.get_columns("matches")}
    engine.dispose()
