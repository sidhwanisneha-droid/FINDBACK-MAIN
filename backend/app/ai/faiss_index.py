import faiss
import numpy as np
from typing import List, Tuple

class FaissSearchManager:
    """
    FAISS CPU index using IndexFlatIP for exact cosine similarity on normalized vectors.
    """
    def __init__(self, dimension: int = 576):
        self.dim = dimension

    def search_top_k(
        self,
        query_vector: np.ndarray,
        corpus_vectors: np.ndarray,
        item_ids: List[int],
        top_k: int = 5
    ) -> List[Tuple[int, float]]:
        """
        Takes a query vector and a matrix of corpus vectors, searches for top-k nearest neighbors.
        Returns list of (item_id, similarity_score).
        """
        if corpus_vectors.shape[0] == 0 or len(item_ids) == 0:
            return []

        # Build CPU IndexFlatIP
        index = faiss.IndexFlatIP(self.dim)
        index.add(corpus_vectors.astype("float32"))

        k = min(top_k, corpus_vectors.shape[0])
        q = np.ascontiguousarray(query_vector.reshape(1, -1), dtype="float32")
        scores, indices = index.search(q, k)

        results = []
        for score, idx in zip(scores[0], indices[0]):
            if idx != -1 and idx < len(item_ids):
                # Clamp score to [0.0, 1.0]
                similarity = max(0.0, min(1.0, float(score)))
                results.append((item_ids[idx], similarity))
        return results
