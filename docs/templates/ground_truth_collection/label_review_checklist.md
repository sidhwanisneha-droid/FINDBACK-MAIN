# Pair label review checklist

Use this checklist during independent review. It is not a substitute for the exact
JSONL fields in `pair.template.json` or the validator.

- [ ] The lost query and found candidate report IDs both exist and have the correct
  roles.
- [ ] The physical object identity was verified independently of text/image scores.
- [ ] Same verified object: label `1`, type `positive`.
- [ ] Different verified objects: label `0`, type `hard_negative` or
  `ordinary_negative`.
- [ ] Similar appearance or wording was not used as proof of a positive identity.
- [ ] Ambiguous/disputed pairs were excluded pending adjudication.
- [ ] `complete_candidate_set` is true only after every found candidate in the source
  pool is labeled for that lost query.
- [ ] `production_eligible` reflects the active/opposing-role/different-reporter
  filters, using a separate restricted review process and no account IDs in the data.
- [ ] Label type, method, pseudonymous reviewer reference, and ISO-8601 review time
  are recorded.
- [ ] Report text and referenced images passed privacy review.
- [ ] A second reviewer or adjudicator resolved any disagreement.
