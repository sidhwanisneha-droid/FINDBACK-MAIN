import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.database.base import Base
from app.database.session import get_db
from app.models.user import User
from app.models.item import Item
from app.models.claim import Claim, RecoveryAction
import app.models.match
import app.models.contact
import app.models.notification
from app.routes.claims import router, _answer_hash, _answer_matches
from app.utils.security import get_current_user

@pytest.fixture
def setup():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    reporter = User(full_name="Reporter", email="reporter@test.invalid", password_hash="x")
    claimant = User(full_name="Claimant", email="claimant@test.invalid", password_hash="x")
    stranger = User(full_name="Stranger", email="stranger@test.invalid", password_hash="x")
    db.add_all([reporter, claimant, stranger]); db.commit()
    item = Item(user_id=reporter.id, type="FOUND", title="Found phone", description="phone", image_path="/uploads/x.jpg", campus_location="Library", verification_question="What sticker?", verification_answer_hash=_answer_hash("blue star"))
    db.add(item); db.commit(); db.refresh(item)
    app = FastAPI(); app.include_router(router)
    current = {"user": claimant}
    def get_session():
        yield db
    app.dependency_overrides[get_db] = get_session
    app.dependency_overrides[get_current_user] = lambda: current["user"]
    client = TestClient(app)
    yield client, db, reporter, claimant, stranger, item, current
    client.close(); db.close(); Base.metadata.drop_all(engine); engine.dispose()

def test_claim_answer_is_hashed_and_not_returned(setup):
    client, db, reporter, claimant, stranger, item, current = setup
    response = client.post("/api/claims", json={"item_id": item.id, "answer": "blue star"})
    assert response.status_code == 201
    assert "verification_answer_hash" not in response.json()
    claim = db.query(Claim).one()
    assert claim.verification_answer_hash != "blue star"
    assert claim.verification_passed == 1

def test_duplicate_active_claim_rejected(setup):
    client, _, _, _, _, item, _ = setup
    payload = {"item_id": item.id, "answer": "blue star"}
    assert client.post("/api/claims", json=payload).status_code == 201
    assert client.post("/api/claims", json=payload).status_code == 409

def test_only_reporter_can_approve_and_verification_required(setup):
    client, _, reporter, claimant, stranger, item, current = setup
    claim_id = client.post("/api/claims", json={"item_id": item.id, "answer": "blue star"}).json()["id"]
    current["user"] = stranger
    assert client.put(f"/api/claims/{claim_id}", json={"decision": "APPROVED"}).status_code == 403
    current["user"] = reporter
    assert client.put(f"/api/claims/{claim_id}", json={"decision": "APPROVED"}).status_code == 200

def test_wrong_answer_cannot_be_approved(setup):
    client, _, reporter, _, _, item, current = setup
    claim_id = client.post("/api/claims", json={"item_id": item.id, "answer": "wrong"}).json()["id"]
    current["user"] = reporter
    assert client.put(f"/api/claims/{claim_id}", json={"decision": "APPROVED"}).status_code == 409

def test_legacy_verification_hash_remains_accepted(monkeypatch):
    import hashlib, hmac
    from app.config import settings
    legacy_key = "legacy-verification-migration-key-for-test"
    monkeypatch.setattr(settings, "LEGACY_VERIFICATION_SECRET", legacy_key)
    legacy = hmac.new(legacy_key.encode(), b"blue star", hashlib.sha256).hexdigest()
    assert _answer_matches(legacy, " Blue   Star ")
    monkeypatch.setattr(settings, "LEGACY_VERIFICATION_SECRET", "")
    assert not _answer_matches(legacy, "blue star")

def test_rejection_requires_and_persists_note(setup):
    client, _, reporter, _, _, item, current = setup
    claim_id = client.post("/api/claims", json={"item_id": item.id, "answer": "wrong"}).json()["id"]
    current["user"] = reporter
    assert client.put(f"/api/claims/{claim_id}", json={"decision": "REJECTED"}).status_code == 422
    result = client.put(f"/api/claims/{claim_id}", json={"decision": "REJECTED", "reviewer_note": "Answer did not match"})
    assert result.status_code == 200 and result.json()["reviewer_note"] == "Answer did not match"

def test_unauthorized_recovery_transition_rejected(setup):
    client, db, reporter, claimant, stranger, item, current = setup
    claim_id = client.post("/api/claims", json={"item_id": item.id, "answer": "blue star"}).json()["id"]
    current["user"] = reporter
    approved = client.put(f"/api/claims/{claim_id}", json={"decision": "APPROVED"}).json()
    case_id = approved["recovery"]["id"]
    current["user"] = stranger
    assert client.put(f"/api/recovery/{case_id}", json={"action": "CLOSE"}).status_code == 403
    current["user"] = reporter
    assert client.put(f"/api/recovery/{case_id}", json={"action": "SCHEDULE", "scheduled_at": "2030-01-01T12:00:00"}).status_code == 200
    current["user"] = claimant
    assert client.put(f"/api/recovery/{case_id}", json={"action": "CONFIRM_HANDOVER"}).status_code == 200
    assert db.query(RecoveryAction).filter_by(recovery_id=case_id).count() == 3
