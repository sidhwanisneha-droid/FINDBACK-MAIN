"""Shared image/text top-list retrieval and candidate-union logic.

Production and offline production-pipeline evaluation call this function so limits,
zero-score filtering, tie ordering, FAISS invocation, and union semantics stay aligned.
"""
from __future__ import annotations

from time import perf_counter
from typing import Any, Mapping, Sequence

import numpy as np


def _stable_identifier_key(identifier: Any):
    # Database item IDs are ints; offline opaque report IDs are strings.
    if isinstance(identifier, (int, np.integer)):
        return (0, int(identifier))
    return (1, str(identifier))


def retrieve_candidate_union(
    query_vector: np.ndarray | None,
    candidate_ids: Sequence[Any],
    candidate_vectors: Mapping[Any, np.ndarray],
    text_scores: Mapping[Any, float],
    faiss_manager,
    image_limit: int = 100,
    text_limit: int = 100,
) -> dict[str, Any]:
    """Run the production FAISS and text retrieval steps and return their union.

    Candidate vectors are expected to have been provenance-validated and L2-normalized.
    FAISS produces image IDs and cosine scores. Text ties use stable report/item IDs.
    Exact image rescoring is intentionally left to the shared component scorer, because
    a text-union member may be outside FAISS's top image limit.
    """
    image_ids = [identifier for identifier in candidate_ids if identifier in candidate_vectors]
    if image_ids and query_vector is not None and image_limit > 0:
        matrix = np.vstack([candidate_vectors[identifier] for identifier in image_ids]).astype("float32")
        started = perf_counter()
        image_results = faiss_manager.search_top_k(
            query_vector=query_vector,
            corpus_vectors=matrix,
            item_ids=image_ids,
            top_k=min(len(image_ids), max(0, int(image_limit))),
        )
        image_ms = (perf_counter() - started) * 1000.0
    else:
        image_results = []
        image_ms = 0.0

    started = perf_counter()
    text_ranked = sorted(
        (identifier for identifier in candidate_ids
         if float(text_scores.get(identifier, 0.0)) > 0.0),
        key=lambda identifier: (-float(text_scores[identifier]), _stable_identifier_key(identifier)),
    )[:max(0, int(text_limit))]
    text_ms = (perf_counter() - started) * 1000.0
    image_score_map = {identifier: float(score) for identifier, score in image_results}
    union_ids = sorted(set(image_score_map) | set(text_ranked), key=_stable_identifier_key)
    return {
        "image_candidates": list(image_score_map),
        "image_scores": image_score_map,
        "text_candidates": list(text_ranked),
        "candidate_ids": union_ids,
        "image_retrieval_ms": image_ms,
        "text_selection_ms": text_ms,
    }
