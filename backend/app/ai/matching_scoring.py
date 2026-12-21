"""Shared production hybrid score and contextual compatibility helpers."""
import numpy as np

from app.config import settings


def score_candidate(image_similarity: float, text_similarity: float, location_similarity: float = 0.0,
                    date_similarity: float = 0.0, category_compatibility: float = 0.0) -> tuple[float, float]:
    """Return context component and final score; unavailable signals contribute zero."""
    image_similarity = float(np.clip(image_similarity, 0.0, 1.0))
    text_similarity = float(np.clip(text_similarity, 0.0, 1.0))
    location_similarity = float(np.clip(location_similarity, 0.0, 1.0))
    date_similarity = float(np.clip(date_similarity, 0.0, 1.0))
    category_compatibility = float(np.clip(category_compatibility, 0.0, 1.0))
    context = float(settings.CONTEXT_WEIGHT) * (location_similarity + date_similarity) / 2.0
    context += float(settings.CATEGORY_WEIGHT) * category_compatibility
    total_weight = max(float(settings.IMAGE_WEIGHT) + float(settings.TEXT_WEIGHT), 1e-12)
    score = (float(settings.IMAGE_WEIGHT) * image_similarity + float(settings.TEXT_WEIGHT) * text_similarity) / total_weight
    return context, float(np.clip(score + context, 0.0, 1.0))


def category_compatibility(left: str | None, right: str | None) -> float:
    """Unknown/missing categories contribute no compatibility signal."""
    return float(bool(left and right) and left.strip().casefold() == right.strip().casefold())


def context_components(query: dict, candidate: dict) -> tuple[float, float, float]:
    """Context signals shared by live Items and offline report dictionaries."""
    def get(record, key, default=None):
        return record.get(key, default) if isinstance(record, dict) else getattr(record, key, default)

    query_location = get(query, "campus_location") or (get(query, "location_metadata", {}) or {}).get("campus_location")
    candidate_location = get(candidate, "campus_location") or (get(candidate, "location_metadata", {}) or {}).get("campus_location")
    # Keep production's exact location normalization: case-fold, without trimming.
    location = float(bool(query_location and candidate_location) and
                      str(query_location).casefold() == str(candidate_location).casefold())
    date_relevance = 0.0
    try:
        from datetime import datetime
        left_value = get(query, "date_time", get(query, "report_datetime"))
        right_value = get(candidate, "date_time", get(candidate, "report_datetime"))
        left = (left_value if isinstance(left_value, datetime)
                else datetime.fromisoformat(str(left_value).replace("Z", "+00:00")))
        right = (right_value if isinstance(right_value, datetime)
                 else datetime.fromisoformat(str(right_value).replace("Z", "+00:00")))
        delta = abs((left - right).total_seconds()) / 86400.0
        date_relevance = max(0.0, 1.0 - delta / 30.0)
    except (KeyError, TypeError, ValueError):
        pass
    category = category_compatibility(get(query, "category"), get(candidate, "category"))
    return location, date_relevance, category
