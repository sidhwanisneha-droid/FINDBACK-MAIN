# FindBack ML and Matching Pipeline

## Image representation

`backend/app/ai/image_extractor.py` uses torchvision MobileNetV3-Small with `IMAGENET1K_V1` weights. Images are converted to RGB, resized to 224×224 using the configured torchvision transform, converted to tensors, and normalized with ImageNet mean/std. The pooled feature dimension is 576. Vectors are checked and L2-normalized. FAISS inner product therefore ranks cosine similarity for compatible unit vectors. Embedding provenance is recorded and compatibility checks reject mismatched model IDs/dimensions.

## Text representation

`backend/app/ai/text_matcher.py` defines `findback-hash-tfidf-v1` with fixed word and character `HashingVectorizer` channels. The hashing space is shared across query and candidates; it is not fitted per request. Fixed IDF is effectively 1, so this is deterministic lexical hashing rather than corpus-trained TF-IDF or semantic embedding. Missing/empty text scores zero.

## Retrieval and ranking

Production matching scores text candidates across the opposing report pool, gets bounded image and text candidate lists (currently top 100 each by default), forms their deduplicated union, and scores/ranks union members. It does not restrict text scoring to the image top five. Invalid/unavailable image vectors do not become perfect similarities. Candidate retrieval and score behavior are centralized in `candidate_retrieval.py`, `matching_scoring.py`, and `matching_service.py`.

Let `I`, `T`, `L`, `D`, and `C` denote image similarity, text similarity, location relevance, date relevance, and category compatibility, each in [0,1]. Current defaults are `IMAGE_WEIGHT=.70`, `TEXT_WEIGHT=.30`, `CONTEXT_WEIGHT=.10`, `CATEGORY_WEIGHT=.05`, and `MATCH_THRESHOLD=.70`.

```text
base = (IMAGE_WEIGHT × I + TEXT_WEIGHT × T) / max(IMAGE_WEIGHT + TEXT_WEIGHT, epsilon)
context = CONTEXT_WEIGHT × (L + D) / 2 + CATEGORY_WEIGHT × C
final = clamp(base + context, 0, 1)
decision = MATCH if final >= MATCH_THRESHOLD
```

Location relevance is exact, non-empty campus-location agreement after case folding. Date relevance decreases linearly from 1 on the same date to 0 at 30 days. Category compatibility is exact after trim and case folding. Missing or invalid signals are zero; they are not implicitly perfect and do not hard-reject otherwise plausible candidates. Scores are explanations of this configured formula, not calibrated probabilities.

Only candidates that pass the production threshold are persisted as match records, so historical match records do not include rejected candidates. Match explanation endpoints expose stored components to authorized participants.

## Limitations

The image model is a generic pretrained classifier backbone used as a feature extractor, not trained on campus belongings. The lexical matcher cannot infer semantic equivalence. Context rules are simple. Exact FAISS `IndexFlatIP` is rebuilt in the current production search manager, which may become expensive with a larger report pool. Do not infer real-world retrieval quality from implementation presence or synthetic fixtures.
