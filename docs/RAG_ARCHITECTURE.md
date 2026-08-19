# RAG 구축 방향

## v1 목표

v1의 목표는 멋진 생성이 아니라 **근거를 지어내지 않는 음악이론 교재 RAG**다.

우선 `02paper`만 대상으로 삼고, 여러 문서 통합은 나중에 한다. 다만 멀티 문서 충돌을 막기 위해 지금부터 모든 RAG 메타데이터에 `doc_id`와 `global_block_id`를 둔다.

예시:

```json
{
  "doc_id": "02paper",
  "block_id": "page_0142_score_000",
  "global_block_id": "02paper/page_0142_score_000"
}
```

기존 `block_id`는 유지한다. 현재 평가셋과 검색 코드를 깨지 않으면서, 나중에 `01paper`, `03paper`, `04paper`를 합칠 때는 `global_block_id`를 기준으로 사용한다.

## 검색 구조

v1은 vector를 넣지 않는다.

현재 데이터는 고유명사, Figure/Table 번호, Roman numeral, lead-sheet chord symbol, 작품번호가 많아서 BM25가 강하다. 따라서 기본 검색은 다음 구조로 둔다.

```text
query
→ label lookup
→ BM25
→ hybrid rerank
→ context assembler
→ grounded answer draft
→ citation validation
```

vector search는 test set 확장 후에 실제 lift가 확인될 때 추가한다. 특히 `"화성이 갑자기 어두워지는 예시"`처럼 교재 원문과 어휘가 잘 겹치지 않는 의미 질의에서만 vector가 필요한지 확인한다.

## Context Assembler 우선

답변 생성 전에 `rag_context.py`를 먼저 둔다.

이 단계는 LLM을 호출하지 않고, 검색된 block을 답변 생성에 넣을 수 있는 구조화 근거로 조립한다. 이렇게 하면 나중에 답변이 틀렸을 때 검색 문제인지 생성 문제인지 분리해서 볼 수 있다.

조립 대상:

```text
score block  → caption / score_image / annotations / score_meta / before·after text / ABC optional
text block   → 본문 / section 계층
figure block → figure image / caption / before·after text
table block  → table 원문 / caption / before·after text
```

조립 시 중복을 줄인다.

```text
같은 dup_group_id를 가진 score block
→ 첫 번째 block만 대표 context로 유지
→ 나머지는 duplicate_locations에 기록

retrieved text block과 score/figure의 before·after text가 같은 경우
→ neighbor text를 반복하지 않고 omitted_reason을 남김
```

이렇게 하면 top-5 검색을 쓰더라도 같은 악보나 같은 주변 문장이 context 안에 반복해서 들어가는 것을 줄일 수 있다.

## 답변 출력 원칙

답변 생성 단계의 기본 형식은 **설명 먼저, 근거 뒤**로 한다.

이유:

- 설명과 근거가 어긋나면 바로 드러난다.
- v1의 핵심은 생성 품질보다 검증 가능성이다.
- 근거 block만 먼저 나열하면 생성 오류가 묻힐 수 있다.

권장 출력:

```text
답변 요약

근거
- 인쇄 페이지 129 (PDF 142)
- block_id: 02paper/page_0142_score_000
- score_image: ...
- caption: ...
```

## Page 표기

답변에서는 인쇄 페이지를 먼저 쓰고 PDF 페이지를 괄호로 병기한다.

```text
인쇄 페이지 129 (PDF 142)
```

이유:

- 사용자는 보통 책의 인쇄 페이지를 기준으로 찾는다.
- 이미지 파일명과 내부 경로는 PDF 페이지를 기준으로 한다.

## ABC 노출 정책

ABC는 기본적으로 과노출하지 않는다.

기본 정책:

```text
ABC 요청 없음  → ABC 생략
ABC 요청 있음  → ABC 포함
```

ABC를 보여줄 때는 반드시 provenance와 review flag를 같이 보여준다.

주의:

- `provenance = synthesized_from_caption`이면 이미지 OMR 결과가 아니다.
- `review_flag = abc_missing_or_failed` 또는 `unresolved_omr_failed` 성격이면 ABC 근거로 쓰면 안 된다.
- `z8 | z8` 같은 ABC는 교육적으로 의미가 있을 수 있지만, 악보 전사 품질로 오해하면 안 된다.

## 답변 검증 규칙

답변 생성 후 자동 검증을 붙인다.

검증 규칙:

```text
답변의 page 번호 ∈ retrieved contexts의 pdf_page/printed_page
답변의 image path ∈ retrieved contexts의 score_image/figure_image
ABC 내용을 설명했다면 payload.abc_included = true
ABC 내용을 설명했다면 provenance != synthesized_from_caption
ABC 내용을 설명했다면 review_flag가 OMR 실패 계열이 아님
```

검증 실패 시 답변을 그대로 통과시키지 않고 flag를 남긴다.

## 현재 구현 파일

- `rag_search.py`: label lookup + BM25 + hybrid rerank
- `rag_context.py`: 검색 결과를 구조화 context로 조립, dup/context 중복 제거
- `rag_answer.py`: LLM 없이 grounded answer draft 생성, page/image/label/ABC 검증 경고 포함
- `build_rag_metadata.py`: RAG metadata 생성, `doc_id/global_block_id` 포함
- `evals/rag_eval_set_v1_dev.jsonl`: 25문항 dev 평가셋
- `evals/rag_eval_set_v2_semantic_test.jsonl`: 30문항 semantic test 평가셋
- `02paper_preprocessed.abc/rag/eval_hybrid_rerank_v5.json`: 현재 dev 평가 결과
- `02paper_preprocessed.abc/rag/eval_hybrid_semantic_v2_final.json`: 현재 semantic test 평가 결과
