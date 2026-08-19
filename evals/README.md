# RAG Evaluation Sets

## `rag_eval_set_v1_dev.jsonl`

Diagnostic/dev set.

This set contains some exact label queries such as `Figure 11.3.2`. These are not realistic primary user questions. They exist to verify that caption parsing and `label_index.json` work correctly.

Use it for:

- regression checks
- exact Figure/Table lookup validation
- reranker development

Do not use it as the main product-quality score.

## `rag_eval_set_v2_semantic_test.jsonl`

Semantic user-style dev set.

This set avoids direct Figure/Table-number lookup and uses natural music-theory questions, including Korean and mixed Korean/English queries.

Use it for:

- realistic RAG retrieval quality
- Korean query normalization checks
- deciding whether vector search is needed later

Important: after the `s009` cadence query was inspected and used to tune Korean query expansion, this set is no longer a clean held-out test set. Treat it as semantic dev/regression data. When adding more questions, keep the new questions in a separate v3 test file and report test quality only on the newly added held-out portion.

Current baseline:

```text
BM25 semantic v2:
Recall@1  0.6333
Recall@5  0.8667
Recall@10 0.9333

Hybrid semantic v2:
Recall@1  0.7333
Recall@5  0.9667
Recall@10 0.9667

Hybrid semantic v2 final:
Recall@1  0.7667
Recall@5  1.0000
Recall@10 1.0000
MRR        0.8622
```
