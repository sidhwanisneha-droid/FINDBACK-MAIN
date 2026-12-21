"""Deterministic, corpus-independent TF-IDF features for report matching.

No vocabulary or IDF is fitted on each incoming query/candidate set. Feature hashing
provides a fixed vocabulary; its frozen IDF vector is all ones because FindBack has no
versioned, representative report corpus from which to estimate document frequencies.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Sequence

import numpy as np
from scipy.sparse import hstack
from sklearn.feature_extraction.text import HashingVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.preprocessing import normalize


TEXT_SCORER_VERSION = "findback-hash-tfidf-v1"
WORD_FEATURES = 2**18
CHAR_FEATURES = 2**18
WORD_CHANNEL_WEIGHT = 0.85
CHAR_CHANNEL_WEIGHT = 0.15
WORD_NGRAM_RANGE = (1, 2)
CHAR_NGRAM_RANGE = (3, 5)
SUBLINEAR_TF = True
FROZEN_IDF_VALUE = 1.0

_WORD_VECTOR = HashingVectorizer(
    n_features=WORD_FEATURES,
    alternate_sign=False,
    norm=None,
    lowercase=False,
    strip_accents=None,
    token_pattern=r"(?u)\b[\w]+(?:[-][\w]+)*\b",
    ngram_range=WORD_NGRAM_RANGE,
    binary=False,
)
_CHAR_VECTOR = HashingVectorizer(
    analyzer="char_wb",
    n_features=CHAR_FEATURES,
    alternate_sign=False,
    norm=None,
    lowercase=False,
    ngram_range=CHAR_NGRAM_RANGE,
    binary=False,
)


def normalize_text(value: str | None) -> str:
    """Normalize casing, unicode, punctuation boundaries, and whitespace only.

    Alphanumeric tokens, single-character identifiers, digits, and internal hyphens
    are preserved so brands and model/serial numbers remain useful matching evidence.
    """
    if value is None:
        return ""
    value = unicodedata.normalize("NFKC", str(value)).casefold()
    # Keep hyphens only inside tokens (e.g. WH-1000XM4); other punctuation separates.
    value = re.sub(r"(?<!\w)-|-(?!\w)", " ", value)
    value = re.sub(r"[^\w-]+", " ", value, flags=re.UNICODE)
    return " ".join(value.split())


def combine_item_text(title: str | None, description: str | None) -> str:
    """Use title and description consistently; either may be missing or blank."""
    return " ".join(part for part in (normalize_text(title), normalize_text(description)) if part)


def _hashed_tfidf(texts: Sequence[str]):
    """Create fixed hashed TF-IDF vectors with a frozen neutral IDF vector.

    Word unigrams/bigrams carry most of the signal. Character n-grams provide modest
    typo/variant tolerance. Both channels use sublinear TF, frozen IDF=1, and L2 norm.
    """
    normalized = [normalize_text(value) for value in texts]
    word = _WORD_VECTOR.transform(normalized).tocsr()
    char = _CHAR_VECTOR.transform(normalized).tocsr()
    if SUBLINEAR_TF:
        word.data = 1.0 + np.log(word.data)
        char.data = 1.0 + np.log(char.data)
    # Explicitly apply this scorer version's frozen IDF value to every hashed feature.
    word.data *= FROZEN_IDF_VALUE
    char.data *= FROZEN_IDF_VALUE
    word = normalize(word, norm="l2", copy=False)
    char = normalize(char, norm="l2", copy=False)
    combined = hstack((word * np.sqrt(WORD_CHANNEL_WEIGHT),
                       char * np.sqrt(CHAR_CHANNEL_WEIGHT)), format="csr")
    return normalize(combined, norm="l2", copy=False)


def compute_text_scores(query: str | None, candidates: Sequence[str | None]) -> list[float]:
    """Score query against candidates using one fixed, candidate-independent space."""
    candidates = list(candidates)
    if not candidates:
        return []
    normalized_query = normalize_text(query)
    if not normalized_query:
        return [0.0] * len(candidates)
    matrix = _hashed_tfidf([normalized_query, *candidates])
    values = cosine_similarity(matrix[0:1], matrix[1:]).ravel()
    values = np.nan_to_num(values, nan=0.0, posinf=0.0, neginf=0.0)
    return [float(np.clip(value, 0.0, 1.0)) for value in values]


def compute_text_similarity(text1: str | None, text2: str | None) -> float:
    """Pairwise compatibility helper backed by exactly the production scorer."""
    scores = compute_text_scores(text1, [text2])
    return scores[0] if scores else 0.0


def text_scorer_configuration() -> dict:
    """Return stable scorer metadata for diagnostics and evaluation artifacts."""
    return {
        "version": TEXT_SCORER_VERSION,
        "method": "Hashing TF-IDF cosine similarity",
        "word_features": WORD_FEATURES,
        "word_ngrams": list(WORD_NGRAM_RANGE),
        "word_token_pattern": r"(?u)\b[\w]+(?:[-][\w]+)*\b",
        "character_features": CHAR_FEATURES,
        "character_ngrams": list(CHAR_NGRAM_RANGE),
        "word_channel_weight": WORD_CHANNEL_WEIGHT,
        "character_channel_weight": CHAR_CHANNEL_WEIGHT,
        "sublinear_tf": SUBLINEAR_TF,
        "idf_policy": f"frozen constant IDF={FROZEN_IDF_VALUE:g}; no corpus fitting",
        "normalization": "L2 per channel and combined vector",
    }
