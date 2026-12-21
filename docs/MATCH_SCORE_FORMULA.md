# FindBack match score

The service computes a score for each candidate in the union of image-retrieved and text-ranked candidate sets. Each component is clamped to `[0, 1]`.

Let `I` be image cosine similarity, `T` be TF-IDF cosine similarity, `L` be exact campus-location agreement, `D` be date relevance, and `C` be exact category agreement. Missing or unknown signals are zero.

```text
base = (IMAGE_WEIGHT * I + TEXT_WEIGHT * T) / max(IMAGE_WEIGHT + TEXT_WEIGHT, epsilon)
context = CONTEXT_WEIGHT * (L + D) / 2 + CATEGORY_WEIGHT * C
final = clamp(base + context, 0, 1)
decision = MATCH when final >= MATCH_THRESHOLD
```

Date relevance decays linearly from 1 on the same date to 0 at 30 days. Location is 1 only for matching nonempty campus-location values. Category is 1 only for matching nonempty categories after trimming and case folding. Category mismatch and missing category both contribute zero; neither is a hard rejection.

New match rows persist component values, the configured threshold, and `MATCH`. The service persists only candidates that pass the threshold, so the UI cannot show rejected-candidate scores from historical records.
