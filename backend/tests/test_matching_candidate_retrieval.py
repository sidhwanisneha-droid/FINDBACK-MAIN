import json
from datetime import datetime

import numpy as np
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database.base import Base
from app.models.user import User
from app.models.item import Item
from app.models.match import Match
from app.models.notification import Notification
from app.models.contact import ContactRequest
from app.models.claim import Claim, RecoveryCase, RecoveryAction, EvaluationPair
from app.ai.image_extractor import MobileNetFeatureExtractor
from app.services.matching_service import MatchingService
from app.config import settings
from app.ai.text_matcher import combine_item_text, compute_text_similarity


MODEL = MobileNetFeatureExtractor.EMBEDDING_MODEL_ID


@pytest.fixture
def db_session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()
    engine.dispose()


class FakeExtractor:
    embedding_model_id = MODEL

    def extract_from_path(self, _path):
        vector = np.zeros(576, dtype="float32")
        vector[0] = 1.0
        return vector


def add_user(db, email):
    user = User(full_name=email, email=email, password_hash="unused")
    db.add(user)
    db.flush()
    return user


def add_item(db, user, kind, title, description, embedding=None, model=MODEL):
    item = Item(user_id=user.id, type=kind, title=title, description=description,
                image_path="unused.png", campus_location="Library",
                date_time=datetime(2026, 1, 1), status="SEARCHING",
                embedding=json.dumps(embedding) if embedding is not None else None,
                embedding_model=model if embedding is not None else None)
    db.add(item)
    db.flush()
    return item


@pytest.fixture
def matching(monkeypatch):
    monkeypatch.setattr(settings, "MATCH_THRESHOLD", 0.5, raising=False)
    monkeypatch.setattr(settings, "IMAGE_CANDIDATE_LIMIT", 100, raising=False)
    monkeypatch.setattr(settings, "TEXT_CANDIDATE_LIMIT", 100, raising=False)
    service = MatchingService.__new__(MatchingService)
    service.extractor = FakeExtractor()
    from app.ai.faiss_index import FaissSearchManager
    service.faiss_manager = FaissSearchManager(576)
    return service


def test_text_union_candidate_outside_image_top_100_keeps_exact_image_score(db_session, matching):
    owner = add_user(db_session, "lost@example.invalid")
    candidate_owner = add_user(db_session, "found@example.invalid")
    lost = add_item(db_session, owner, "LOST", "Red wallet", "red wallet with silver clasp serial 381", None)
    # 100 candidates outrank target visually, while the target is an exact text match.
    for index in range(100):
        vector = np.zeros(576, dtype="float32")
        vector[0] = 0.9
        vector[1] = np.sqrt(1 - 0.9**2)
        add_item(db_session, candidate_owner, "FOUND", f"Visual distractor {index}",
                 f"unrelated object number {index}", vector.tolist())
    target = np.zeros(576, dtype="float32")
    target[0] = 0.5
    target[1] = np.sqrt(1 - 0.5**2)
    target_item = add_item(db_session, candidate_owner, "FOUND", "Wallet", lost.description, target.tolist())
    db_session.commit()

    matches = matching.process_new_item(lost, db_session)
    result = next(match for match in matches if match.found_item_id == target_item.id)
    assert result.image_similarity == pytest.approx(0.5, abs=1e-4)
    expected_text = compute_text_similarity(
        combine_item_text(lost.title, lost.description),
        combine_item_text(target_item.title, target_item.description),
    )
    assert result.text_similarity == pytest.approx(expected_text, abs=1e-4)
    # Existing image/text weights and context contributions remain unchanged.
    assert result.similarity_score == pytest.approx(0.45 + 0.30 * expected_text, abs=1e-3)


def test_candidate_in_both_image_and_text_retrieval_is_scored_once(db_session, matching):
    owner = add_user(db_session, "both-lost@example.invalid")
    found_owner = add_user(db_session, "both-found@example.invalid")
    lost = add_item(db_session, owner, "LOST", "Blue bottle", "blue bottle with initials ABC")
    vector = np.zeros(576, dtype="float32"); vector[0] = 1
    found = add_item(db_session, found_owner, "FOUND", "Blue bottle", lost.description, vector.tolist())
    db_session.commit()
    results = matching.process_new_item(lost, db_session)
    assert [m.found_item_id for m in results].count(found.id) == 1
    assert results[0].image_similarity == pytest.approx(1.0)


def test_image_only_candidate_is_kept(db_session, matching, monkeypatch):
    monkeypatch.setattr(settings, "TEXT_CANDIDATE_LIMIT", 0, raising=False)
    owner = add_user(db_session, "image-lost@example.invalid")
    found_owner = add_user(db_session, "image-found@example.invalid")
    lost = add_item(db_session, owner, "LOST", "Unrelated query", "silver compass with engraving")
    vector = np.zeros(576, dtype="float32"); vector[0] = 1
    found = add_item(db_session, found_owner, "FOUND", "Object", "unrelated text", vector.tolist())
    db_session.commit()
    results = matching.process_new_item(lost, db_session)
    assert any(m.found_item_id == found.id and m.image_similarity == pytest.approx(1.0) for m in results)


def test_text_only_retrieval_still_gets_valid_image_component(db_session, matching, monkeypatch):
    monkeypatch.setattr(settings, "IMAGE_CANDIDATE_LIMIT", 0, raising=False)
    owner = add_user(db_session, "text-lost@example.invalid")
    found_owner = add_user(db_session, "text-found@example.invalid")
    lost = add_item(db_session, owner, "LOST", "Black backpack", "black backpack with a yellow patch")
    vector = np.zeros(576, dtype="float32"); vector[0] = 0.25; vector[1] = np.sqrt(1 - 0.25**2)
    found = add_item(db_session, found_owner, "FOUND", "Bag", lost.description, vector.tolist())
    db_session.commit()
    results = matching.process_new_item(lost, db_session)
    result = next(m for m in results if m.found_item_id == found.id)
    assert result.image_similarity == pytest.approx(0.25, abs=1e-4)
    # Base weighted score .475 plus matching location/date context .10.
    assert result.similarity_score == pytest.approx(0.275 + 0.30 * result.text_similarity, abs=1e-3)


@pytest.mark.parametrize("vector,model", [
    (None, None),
    ([0.0] * 576, MODEL),
    ([float("nan")] * 576, MODEL),
    ([1.0] * 575, MODEL),
    ([1.0] * 576, "other-space:v1"),
    ([1.0] * 576, None),  # legacy vector has unknown provenance
])
def test_missing_invalid_or_incompatible_embedding_never_enters_faiss(db_session, matching, vector, model):
    owner = add_user(db_session, f"lost-{len(db_session.new)}-{id(vector)}@example.invalid")
    found_owner = add_user(db_session, f"found-{len(db_session.new)}-{id(vector)}@example.invalid")
    lost = add_item(db_session, owner, "LOST", "Blue scarf", "blue scarf striped")
    query = np.zeros(576, dtype="float32"); query[0] = 1
    seen = {}
    original_search = matching.faiss_manager.search_top_k

    def record(*args, **kwargs):
        seen["ids"] = list(kwargs["item_ids"])
        return original_search(*args, **kwargs)

    matching.faiss_manager.search_top_k = record
    cand = add_item(db_session, found_owner, "FOUND", "Scarf", lost.description, vector, model)
    db_session.commit()
    matching.process_new_item(lost, db_session)
    assert cand.id not in seen.get("ids", [])


def test_equal_scores_have_deterministic_id_order(db_session, matching):
    owner = add_user(db_session, "tie-lost@example.invalid")
    found_owner = add_user(db_session, "tie-found@example.invalid")
    lost = add_item(db_session, owner, "LOST", "Silver ring", "silver ring with a blue stone")
    vector = np.zeros(576, dtype="float32"); vector[0] = 1
    first = add_item(db_session, found_owner, "FOUND", "Silver ring", lost.description, vector.tolist())
    second = add_item(db_session, found_owner, "FOUND", "Silver ring", lost.description, vector.tolist())
    db_session.commit()
    matches = matching.process_new_item(lost, db_session)
    assert [m.found_item_id for m in matches] == sorted([first.id, second.id])


def test_empty_text_does_not_fill_text_candidate_limit_with_zero_scores(db_session, matching):
    owner = add_user(db_session, "empty-lost@example.invalid")
    found_owner = add_user(db_session, "empty-found@example.invalid")
    lost = add_item(db_session, owner, "LOST", "", "")
    found = add_item(db_session, found_owner, "FOUND", "", "")
    db_session.commit()
    assert matching.process_new_item(lost, db_session) == []
    assert db_session.query(Match).count() == 0
