# FindBack text matching baseline

## Scoring path

Production matching and admin labelled-pair evaluation call the same helpers in
`backend/app/ai/text_matcher.py`. Both first combine an item's title and description
with `combine_item_text`, then compare those strings with the fixed scorer. The
production batch method and pairwise evaluation helper share the exact vectorization
and cosine implementation, so a given query/candidate pair has the same text score
regardless of other candidates in the request.

## Preprocessing

- Missing and blank input becomes an empty string and scores zero.
- Text is Unicode NFKC normalized and case-folded.
- Repeated whitespace is collapsed; punctuation separates tokens.
- Internal hyphens remain, preserving identifiers such as `WH-1000XM4` and `X-2000`.
- Single-character tokens, digits, brands, colors, materials, and model-like tokens are
  retained. No stop-word list or automatic spelling correction removes potentially
  identifying details.
- Title and description are both used. Repeated terms receive sublinear term-frequency
  weighting rather than being discarded.
- Character n-grams (3–5 characters within word boundaries) provide limited tolerance
  for small spelling variations without an external correction model.

## Fixed hashed TF-IDF configuration

Version: `findback-hash-tfidf-v1`.

The scorer uses separate fixed-size (2^18 feature) hashing channels for word unigrams
and bigrams, and character 3–5-grams. The channel contribution weights are 0.85 word
and 0.15 character. Each channel uses sublinear TF (`1 + log(count)`) and L2
normalization; the weighted concatenated representation is L2-normalized again.
Cosine similarity is clamped to `[0, 1]` and checked for non-finite results.

The hashed feature space is fixed and accepts unseen terms without vocabulary fitting.
Its frozen IDF is the constant 1.0 for every feature. FindBack currently has no
versioned, representative document corpus from which to derive stable IDF statistics;
fitting IDF against each request's candidate set made scores vary with unrelated
reports. Constant IDF deliberately removes that corpus dependency. This remains a
TF-IDF representation (sublinear TF multiplied by a fixed IDF vector), but it does
not down-weight globally common words. The scorer version and configuration are
available through `text_scorer_configuration()` and are included by the offline
evaluation utility. New match and labelled-pair snapshots store the scorer version;
historical rows with no version remain untouched and are excluded from current-version
labelled test metrics.

Hash collisions are possible, though reduced by the feature-space size. This
implementation does not load or persist a fitted sklearn vocabulary artifact, has no
startup training step, and does not refit silently when new items arrive. A future
version may estimate IDF from a sufficiently large genuine corpus; that would require
an explicitly versioned snapshot, a validation comparison, and scorer-version tagging
for evaluation records. Existing stored match scores are historical snapshots and are
not recalculated.

## Examples and limits

`JBL Tune 510BT black headphones, cracked left ear cup` and `Black JBL 510BT
headphones with damage on the left ear piece` share brand/model, color, object, and
damage terms and character fragments. A description about a stainless bottle shares
few features and should score lower. Small typos can retain character overlap. A
semantic synonym with no shared lexical or character evidence (for example, “rucksack”
versus “backpack”) may still score low; TF-IDF does not understand meaning.

## Offline evaluation workflow

Create a JSONL file from genuine human-labelled pairs; do not infer labels from model
scores. Each record has `query_id`, `candidate_id`, `query_title`,
`query_description`, `candidate_title`, `candidate_description`, binary `label`, and
`split` (`validation` or `test`). Set `complete_candidate_set: true` only when every
known candidate for that query is present. Classification metrics are reported only
when the selected split includes both labels. Precision@K, Recall@K, and MRR are
reported only when every query group is marked complete; ranking over an incomplete
pair sample would not represent the actual candidate ranking.

Run from `backend/`:

```powershell
python scripts/evaluate_text_matching.py --dataset data/labeled_text_pairs.jsonl --split test --k 5
```

No dataset is bundled and no performance result is claimed. When the file or
sufficient labels are absent, the tool reports metrics as unavailable. Keep validation
and test pairs separate and do not tune a threshold on the final test split.

## Why retain this baseline

The implementation is deterministic, CPU-friendly, accepts unseen vocabulary, and
keeps production/evaluation score parity without training or downloading a model.
Its neutral IDF and lexical nature are known limitations, not evidence that it
outperforms a learned semantic model. A later experiment should compare this frozen
baseline with a lightweight sentence embedding model using the same genuinely labelled,
query-grouped validation/test pairs and report retrieval metrics without leakage.
