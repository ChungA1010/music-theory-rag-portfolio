# RAG Baseline Report

## Scope

This report summarizes the first retrieval baseline for `02paper_preprocessed.abc/rag`.

The baseline uses three retrieval paths:

- deterministic label lookup from `label_index.json`
- BM25 lexical retrieval over `rag_chunks.jsonl`
- hybrid retrieval using label lookup + BM25 + small inspectable reranking boosts

## Evaluation Set

Diagnostic/dev file: `evals/rag_eval_set_v1_dev.jsonl`

- 25 draft questions
- gold answers are `block_id` values
- includes exact Figure/Table lookup, symbolic music-theory queries, work/caption queries, topic-domain queries, and score-specific queries

This set is now treated as `eval_set_v1_dev`.

Reason:

- the v5 reranking rules were adjusted after inspecting this same 25-question set
- therefore v5 performance on this set is a regression/dev score, not an independent test score
- the next 25+ questions should be created as a held-out `eval_set_v2_test`

Semantic dev file: `evals/rag_eval_set_v2_semantic_test.jsonl`

- 30 natural questions
- no direct Figure/Table-number lookup questions
- includes Korean and mixed Korean/English music-theory questions
- closer to the actual expected user behavior: asking about melody, harmony, cadence, counterpoint, jazz harmony, and set theory concepts
- after `s009` was inspected and used to tune Korean query expansion, this file should be treated as semantic dev/regression data rather than a clean held-out test set

## Baseline Results

| mode | Recall@1 | Recall@5 | Recall@10 | MRR |
|---|---:|---:|---:|---:|
| label only | 0.24 | 0.24 | 0.24 | 0.24 |
| BM25 | 0.60 | 0.92 | 0.96 | 0.7191 |
| hybrid baseline | 0.80 | 0.96 | 1.00 | 0.8578 |
| hybrid rerank v5 | 1.00 | 1.00 | 1.00 | 1.00 |

Semantic test results:

| mode | Recall@1 | Recall@5 | Recall@10 | MRR |
|---|---:|---:|---:|---:|
| BM25 semantic v2 | 0.6333 | 0.8667 | 0.9333 | 0.7446 |
| hybrid semantic v2 | 0.7333 | 0.9667 | 0.9667 | 0.8306 |
| hybrid semantic v2 final | 0.7667 | 1.0000 | 1.0000 | 0.8622 |

Important interpretation:

- `label only` is a coverage metric, not a quality failure. The 6 label-like queries all return the correct block at rank 1 in hybrid mode.
- BM25 is already strong because the corpus is rich in composer names, work titles, figure labels, Roman numerals, and chord symbols.
- The hybrid baseline had perfect Recall@10, so the remaining issue was ranking, not missing retrieval.
- The v5 score is a dev-set score. It confirms that the reranker did not regress on known cases; it should not be reported as final retrieval accuracy.
- The semantic v2 score is more representative of real use than the Figure-heavy v1 set, but it is now a dev/regression score because `s009` influenced the query-expansion rules. The final hybrid run reaches full top-5/top-10 recall on this 30-question set, so the current remaining work is mostly answer assembly and top-1 ranking, not missing retrieval.
- The last semantic miss was `s009`, a Korean/mixed cadence-definition query. It was fixed by Korean query expansion for "four basic types" of cadences, not by exact-duplicate removal.

## Reranking Changes

File: `rag_search.py`

Added small boosts for:

- caption/token overlap
- exact label overlap
- search-stage duplicate score deduplication using `dup_group_id`
- score-intent queries where the user appears to ask for a score/example
- clef-register queries routed toward `pedagogical_focus=clef_register`
- counterpoint/species queries routed toward `topic_domain=counterpoint`
- named-work caption overlap when combined with Roman-numeral progression terms
- Korean music-theory query expansion, including cadence-type questions, motive/fragment, melodic minor, counterpoint, jazz harmony, and set-theory terms

The reranker intentionally avoids a broad `harmony_only` boost because that pushed concept/text answers below less relevant score blocks.

## Known Caveat

The v5 result is on a small 25-question dev set, so it should be treated as a working baseline, not final production accuracy. The next RAG iteration should add a held-out test set before making stronger claims.

Recommended eval expansion:

- keep the existing 25 questions as `dev`
- keep `evals/rag_eval_set_v2_semantic_test.jsonl` as semantic dev/regression data
- add new semantic questions into a separate v3 held-out test file instead of adding more Figure-number lookup questions
- ensure at least 10 questions per important query type where possible
- include PHA/music-symbol variants such as `viiº7`, `viio7`, `¯VII`, `bVII`, `˜vi`, `#vi`, `iiø7`, `Ger+6`, `Fr+6`, and `It+6`
- include Korean-only queries because the source text is English but the user is likely to ask in Korean

## Answer Generation Guardrails

When the retrieval baseline is connected to answer generation, add automatic validation for citations:

- any page number in the answer should match one of the retrieved blocks' `pdf_page` or `printed_page`
- any image path in the answer should exist in the retrieved payload, such as `score_image` or `figure_image`
- generated answers should prefer stating both page forms when useful: printed page for the reader, PDF page for file/image lookup
- if the answer references ABC content, the supporting block must include an `abc` payload
- score answers should pass `pedagogical_focus_hint` into generation so the model does not misread key-signature, rhythm-only, rest-notation, interval, or clef-register examples as ordinary pitch/rhythm transcriptions
- validation warnings can be accumulated with `rag_answer.py --warning-log ...` for later failure analysis

These checks are separate from retrieval quality. They catch cases where retrieval is correct but the generated answer invents a page, image path, or musical detail.

## Useful Commands

```bash
python3 rag_search.py --query "Figure 11.3.2" --mode hybrid --top-k 5
python3 rag_search.py --query "German augmented sixth chord progressing to V in minor" --mode hybrid --top-k 5
python3 rag_search.py --eval evals/rag_eval_set_v1_dev.jsonl --mode bm25 --output 02paper_preprocessed.abc/rag/eval_bm25_baseline.json
python3 rag_search.py --eval evals/rag_eval_set_v1_dev.jsonl --mode hybrid --output 02paper_preprocessed.abc/rag/eval_hybrid_rerank_v5.json
python3 rag_search.py --eval evals/rag_eval_set_v2_semantic_test.jsonl --mode hybrid --output 02paper_preprocessed.abc/rag/eval_hybrid_semantic_v2_final.json
```
