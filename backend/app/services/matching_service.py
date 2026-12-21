import json
import numpy as np
from sqlalchemy.orm import Session
from app.config import settings
from app.models.item import Item
from app.models.match import Match
from app.models.notification import Notification
from app.ai.image_extractor import get_image_extractor
from app.ai.text_matcher import compute_text_scores, combine_item_text, TEXT_SCORER_VERSION
from app.ai.faiss_index import FaissSearchManager
from app.ai.matching_scoring import score_candidate, context_components, category_compatibility
from app.ai.candidate_retrieval import retrieve_candidate_union


def normalize_compatible_embedding(raw_embedding, expected_model: str | None, actual_model: str | None, dimension: int):
    """Validate provenance and return a unit vector, or None when unusable."""
    if not expected_model or actual_model != expected_model or raw_embedding is None:
        return None
    try:
        vector = np.asarray(raw_embedding, dtype="float32").reshape(-1)
        norm = float(np.linalg.norm(vector))
        if vector.size != dimension or not np.isfinite(vector).all() or not np.isfinite(norm) or norm <= 1e-12:
            return None
        return vector / norm
    except (TypeError, ValueError):
        return None


def exact_cosine_similarity(query_vector: np.ndarray | None, candidate_vector: np.ndarray | None) -> float:
    """FAISS IndexFlatIP's cosine score for validated unit vectors, clamped identically."""
    if query_vector is None or candidate_vector is None or query_vector.shape != candidate_vector.shape:
        return 0.0
    return max(0.0, min(1.0, float(np.dot(query_vector, candidate_vector))))

class MatchingService:
    def __init__(self):
        self.extractor = get_image_extractor()
        self.faiss_manager = FaissSearchManager(dimension=576)

    def process_new_item(self, item: Item, db: Session) -> list:
        """
        Orchestrates:
        1. Extract visual embedding with MobileNetV3-Small
        2. Store embedding in database
        3. Query active opposing items (LOST searches FOUND, FOUND searches LOST)
        4. FAISS similarity search + Text similarity calculation
        5. Create real Match records if threshold is reached
        6. Dispatch notifications
        Returns list of newly created Match records.
        """
        # 1. Generate & cache embedding
        embedding_model = None
        try:
            embedding = self.extractor.extract_from_path(item.image_path)
            embedding_model = getattr(self.extractor, "embedding_model_id", None)
            embedding = normalize_compatible_embedding(
                embedding, embedding_model, embedding_model, self.faiss_manager.dim
            )
            if embedding is None:
                raise ValueError("Invalid or unversioned image embedding")
            item.embedding = json.dumps(embedding.tolist())
            item.embedding_model = embedding_model
        except (FileNotFoundError, OSError, ValueError, RuntimeError):
            embedding = None
            item.embedding = None
            item.embedding_model = None
        db.add(item)
        db.commit()
        db.refresh(item)

        # 2. Find candidate opposite items
        opposing_type = "FOUND" if item.type == "LOST" else "LOST"
        candidates = db.query(Item).filter(
            Item.type == opposing_type,
            Item.status != "RESOLVED",
            Item.user_id != item.user_id,
            # Text-only reports remain eligible; image retrieval must not gate text matching.
        ).all()

        if not candidates:
            return []

        # Score every candidate in a shared TF-IDF space. Image retrieval is independent.
        query_text = combine_item_text(item.title, item.description)
        candidate_texts = [combine_item_text(c.title, c.description) for c in candidates]
        text_scores = compute_text_scores(query_text, candidate_texts)
        # 3. Prepare valid image candidates
        candidate_vectors = {}
        active_model = getattr(self.extractor, "embedding_model_id", None)
        for cand in candidates:
            try:
                raw = json.loads(cand.embedding) if cand.embedding else None
            except (ValueError, TypeError):
                raw = None
            vec = normalize_compatible_embedding(
                raw, active_model, getattr(cand, "embedding_model", None), self.faiss_manager.dim
            )
            if vec is not None:
                candidate_vectors[cand.id] = vec

        # Shared with offline evaluation: production retrieval limits and union semantics.
        text_limit = max(0, int(getattr(settings, "TEXT_CANDIDATE_LIMIT", 100)))
        text_score_map = {candidate.id: float(text_scores[index]) for index, candidate in enumerate(candidates)}
        retrieval = retrieve_candidate_union(
            query_vector=embedding,
            candidate_ids=[candidate.id for candidate in candidates],
            candidate_vectors=candidate_vectors,
            text_scores=text_score_map,
            faiss_manager=self.faiss_manager,
            image_limit=max(0, int(getattr(settings, "IMAGE_CANDIDATE_LIMIT", 100))),
            text_limit=text_limit,
        )
        candidate_ids = retrieval["candidate_ids"]
        index_by_id = {candidate.id: i for i, candidate in enumerate(candidates)}

        new_matches = []
        ranked_candidates = []
        candidate_by_id = {candidate.id: candidate for candidate in candidates}
        for cand_id in candidate_ids:
            cand_item = candidate_by_id[cand_id]
            # Compute exact image similarity for every union candidate; FAISS top-k
            # controls retrieval only and must not erase scores for text-retrieved IDs.
            img_sim = exact_cosine_similarity(embedding, candidate_vectors.get(cand_id))
            txt_sim = text_scores[index_by_id[cand_id]]

            # Shared with the offline production-pipeline evaluator.
            location_relevance, date_relevance, cat_score = context_components(item, cand_item)
            context_score, combined_score = score_candidate(img_sim, txt_sim, location_relevance, date_relevance, cat_score)
            ranked_candidates.append((combined_score, cand_id, cand_item, img_sim, txt_sim, location_relevance, date_relevance, cat_score, context_score))

        # Deterministic score-descending ordering, then stable item ID tie-break.
        ranked_candidates.sort(key=lambda row: (-row[0], row[1]))
        new_matches = []
        for combined_score, cand_id, cand_item, img_sim, txt_sim, location_relevance, date_relevance, category_score, context_score in ranked_candidates:

            # Check threshold
            if combined_score >= settings.MATCH_THRESHOLD:
                lost_id = item.id if item.type == "LOST" else cand_item.id
                found_id = cand_item.id if item.type == "LOST" else item.id

                # Check if match already exists
                existing = db.query(Match).filter(
                    Match.lost_item_id == lost_id,
                    Match.found_item_id == found_id
                ).first()

                if not existing:
                    match_record = Match(
                        lost_item_id=lost_id,
                        found_item_id=found_id,
                        image_similarity=round(img_sim, 4),
                        text_similarity=round(txt_sim, 4),
                        text_scorer_version=TEXT_SCORER_VERSION,
                        location_relevance=round(location_relevance, 4),
                        date_relevance=round(date_relevance, 4),
                        category_compatibility=round(category_score, 4),
                        context_score=round(context_score, 4),
                        similarity_score=round(combined_score, 4),
                        threshold=float(settings.MATCH_THRESHOLD),
                        decision="MATCH",
                        status="PENDING"
                    )
                    db.add(match_record)
                    db.flush()  # populate match_record.id

                    # Update status on items to POSSIBLE_MATCH
                    if item.status == "SEARCHING":
                        item.status = "POSSIBLE_MATCH"
                    if cand_item.status == "SEARCHING":
                        cand_item.status = "POSSIBLE_MATCH"

                    # Create notifications for both users
                    pct = round(combined_score * 100, 1)
                    notif_owner = Notification(
                        user_id=item.user_id,
                        title="Possible Match Found",
                        message=f"Possible match ({pct}%) found for '{item.title}'.",
                        link=f"/matches/{match_record.id}"
                    )
                    notif_cand = Notification(
                        user_id=cand_item.user_id,
                        title="Possible Match Found",
                        message=f"Possible match ({pct}%) identified between '{cand_item.title}' and '{item.title}'.",
                        link=f"/matches/{match_record.id}"
                    )
                    db.add_all([notif_owner, notif_cand])
                    new_matches.append(match_record)

        db.commit()
        return new_matches
