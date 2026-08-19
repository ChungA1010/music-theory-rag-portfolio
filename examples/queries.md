# Example Queries

Use these after generating local RAG metadata from your own licensed PDF inputs.

## Label Lookup

```bash
python3 rag_search.py --query "Figure 11.3.2" --mode hybrid --top-k 5
```

## Semantic Retrieval

```bash
python3 rag_search.py --query "German augmented sixth chord progressing to V in minor" --mode hybrid --top-k 5
```

## Korean Query

```bash
python3 rag_answer.py --query "cadence의 네 가지 기본 유형 V-I, IV-I, V-vi, V는 무엇인가?" --top-k 5 --format md
```

## ABC Requested Explicitly

```bash
python3 rag_context.py --query "Figure 11.3.2의 ABC notation 보여줘" --format json --top-k 1
```
