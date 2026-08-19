# Music Theory PDF Preprocessing and Grounded RAG

An experimental retrieval-augmented generation pipeline for music-theory textbooks and score-heavy PDF documents.

The project focuses on a practical reliability problem: a music-theory assistant should not invent page numbers, figure references, score images, or ABC notation. The pipeline therefore separates document preprocessing, retrieval, context assembly, answer drafting, and citation validation.

## At a Glance

**What I did:** Built a grounded RAG pipeline for score-heavy music-theory PDFs, covering preprocessing, structured metadata, BM25 retrieval, reranking, context assembly, and citation validation.

**Result:** Achieved Recall@5/10 = 1.0000 and MRR = 0.8622 on the semantic dev/regression set while documenting the limits of non-held-out evaluation.

## Why This Project

Music-theory PDFs are harder than plain text documents because the useful evidence is split across prose, figure labels, tables, score images, captions, Roman numerals, chord symbols, and sometimes extracted ABC notation.

This repository explores a grounded RAG design for that setting:

```text
PDF
-> text / figure / table / score extraction
-> structured block metadata
-> label lookup + BM25 retrieval
-> inspectable hybrid reranking
-> context assembly
-> grounded answer draft
-> citation and provenance validation
```

## What Is Included

- `preprocess.py`: text/PDF preprocessing and score-block extraction helpers
- `preprocess_image_pdf.py`: image-based PDF preprocessing prototype
- `build_rag_metadata.py`: converts processed document blocks into RAG metadata
- `rag_search.py`: label lookup, BM25 retrieval, hybrid reranking, and evaluation
- `rag_context.py`: assembles retrieved blocks into structured evidence
- `rag_answer.py`: drafts grounded answers and reports validation warnings
- `evaluate_rag_metadata.py`: metadata review and diagnostics
- `docs/`: architecture notes, baseline report, ABC pipeline notes
- `evals/`: small dev/regression retrieval evaluation sets

## What Is Not Included

This public version intentionally excludes:

- original copyrighted PDF textbooks
- rendered page images and score crops
- large generated preprocessing outputs
- local virtual environments, caches, and private environment files

To run the full pipeline, place your own licensed PDF inputs in the working directory and generate the derived artifacts locally.

## Retrieval Baseline

The main retrieval baseline combines:

- deterministic label lookup for direct Figure/Table references
- BM25 lexical retrieval over structured chunks
- small, inspectable reranking boosts for captions, labels, score intent, topic hints, duplicate groups, and Korean music-theory query expansion

Representative semantic dev/regression result:

| setting | Recall@1 | Recall@5 | Recall@10 | MRR |
|---|---:|---:|---:|---:|
| hybrid semantic v2 final | 0.7667 | 1.0000 | 1.0000 | 0.8622 |

Important caveat: these are dev/regression metrics, not a clean held-out benchmark. The reranking rules were tuned after inspecting failures, so the next step is a separate held-out semantic test set.

## Quick Start

Create an environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Build RAG metadata from a generated processed dataset:

```bash
python3 build_rag_metadata.py \
  --dataset 02paper_preprocessed.abc/dataset.json \
  --output-dir 02paper_preprocessed.abc/rag \
  --doc-id 02paper
```

Evaluate retrieval:

```bash
python3 rag_search.py \
  --eval evals/rag_eval_set_v2_semantic_test.jsonl \
  --mode hybrid \
  --output 02paper_preprocessed.abc/rag/eval_hybrid_semantic_v2_final.json
```

Assemble context without generation:

```bash
python3 rag_context.py \
  --query "German augmented sixth chord progressing to V in minor" \
  --format md \
  --top-k 5 \
  --abc-policy never
```

Draft a grounded answer:

```bash
python3 rag_answer.py \
  --query "cadence의 네 가지 기본 유형 V-I, IV-I, V-vi, V는 무엇인가?" \
  --top-k 5 \
  --format md
```

## Design Notes

- The pipeline defaults to no vector search. The corpus contains many exact music-theory anchors such as figure labels, composer names, work titles, Roman numerals, and chord symbols, so lexical retrieval is a strong baseline.
- Context assembly is kept separate from answer drafting so retrieval failures and generation failures can be debugged independently.
- ABC notation is hidden by default and only shown when the query explicitly asks for it.
- Generated answers are checked against retrieved page numbers, image paths, labels, and ABC provenance.

## Portfolio Summary

This project is a good example of building a reliable LLM-adjacent system around data quality and evaluation:

- created a document preprocessing pipeline for score-heavy PDFs
- designed structured RAG metadata with page, caption, score, and provenance fields
- implemented hybrid retrieval and reranking without treating the retriever as a black box
- evaluated with Recall@k and MRR
- added guardrails to reduce unsupported citations and hallucinated evidence

## Status

Research/prototype code. The current focus is retrieval and grounded evidence assembly, not a production UI.
