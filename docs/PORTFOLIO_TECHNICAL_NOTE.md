# Portfolio Technical Note

## Problem

Plain RAG demos often look correct while silently inventing source references. For music-theory PDFs, that risk is higher because answers may depend on page numbers, captions, score images, Roman numerals, chord symbols, and ABC notation extracted from images.

The project goal is to make each answer traceable to retrieved evidence.

## Approach

The pipeline builds structured metadata for multiple block types:

- text blocks
- score blocks
- figure blocks
- table blocks

Retrieval combines direct label lookup and BM25 with lightweight reranking. The reranker is intentionally inspectable because most failure analysis depends on seeing why one evidence block outranked another.

## Evaluation

The project uses small retrieval evaluation sets and reports Recall@k and MRR. The best semantic dev/regression run reached:

- Recall@1: 0.7667
- Recall@5: 1.0000
- Recall@10: 1.0000
- MRR: 0.8622

These metrics are reported as dev/regression metrics because query expansion and reranking were updated after inspecting failures.

## Reliability Features

- answer citations are checked against retrieved page metadata
- image references are checked against retrieved image paths
- ABC content is only exposed when requested
- ABC provenance and review flags are surfaced to avoid treating weak OMR output as reliable transcription
- duplicate score blocks are reduced during context assembly

## Next Steps

- create a held-out semantic test set
- compare lexical retrieval against vector and hybrid-vector baselines
- add lightweight integration tests with synthetic public-domain fixtures
- package preprocessing outputs in a reproducible sample format without copyrighted source material
