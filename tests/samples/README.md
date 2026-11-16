# Sample postings (synthetic)

These six postings and their labels were written to exercise the Phase 1
extractor before Kate's real labelled set exists. They are **not** the corpus
the roadmap's quality gates are defined on, and their scores must be reported as
smoke numbers, not as evidence of real-world quality.

Run them with:

```
python -m eval.run_eval --postings tests/samples/postings --labels tests/samples/labels
```

Real postings go in `tests/postings/` with hand-written labels in
`tests/labels/`; the default `python -m eval.run_eval` reads those.
