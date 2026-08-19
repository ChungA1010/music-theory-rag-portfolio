# ABC 파이프라인 토큰 사용 정리

이 문서는 현재 PDF 전처리 파이프라인에서 사용하는 special token과 각 토큰의 용도를 정리한다.

현재 목표 포맷:

```text
PDF page
-> text / table / figure / score 분해
-> score는 OMR
-> MusicXML
-> ABC notation
-> 최종 학습용 serialized text
```

악보의 최종 표현:

```text
<SCORE_BLOCK>
<SCORE_IMAGE>
...
</SCORE_IMAGE>
<SCORE_ANNOTATIONS>
...
</SCORE_ANNOTATIONS>
<SCORE>
...
</SCORE>
<SCORE_SOURCE>
...
</SCORE_SOURCE>
<CAPTION>
...
</CAPTION>
</SCORE_BLOCK>
```

## Tokenizer Special Tokens

아래 토큰들은 현재 `preprocess.py`의 `SPECIAL_TOKENS`에 등록되어 있고, 실행 후 다음 파일에 저장된다.

```text
02paper_preprocessed.abc/special_tokens.json
```

| Token pair | 용도 | 내부 내용 | 비고 |
| --- | --- | --- | --- |
| `<DOC>` `</DOC>` | 전체 문서 wrapper | 모든 page | 최상위 단위 |
| `<PAGE>` `</PAGE>` | PDF 한 페이지 | 해당 page의 요소들 | 실제 출력은 `<PAGE id="...">` 형태 |
| `<TITLE>` `</TITLE>` | 제목 | title text | 등록은 되어 있지만 현재 serializer에서는 적극적으로 사용하지 않음 |
| `<TEXT>` `</TEXT>` | 일반 본문 | PDF body text | reading order를 유지해야 함 |
| `<FIGURE_BLOCK>` `</FIGURE_BLOCK>` | 일반 figure 묶음 | `<FIGURE>` + `<CAPTION>` | 악보가 아닌 이미지/diagram용 |
| `<FIGURE>` `</FIGURE>` | figure 이미지 | crop 이미지 경로 | 예: `diagrams/page_0109_diagram_caption_000.png` |
| `<CAPTION>` `</CAPTION>` | 원본 PDF caption | caption text 또는 빈 값 | caption은 생성하지 않음 |
| `<TABLE>` `</TABLE>` | table | Markdown table | table은 현재 Markdown 문자열로 저장 |
| `<FORMULA>` `</FORMULA>` | 수식 | formula text/markup | 미래 확장용으로 등록됨 |
| `<SCORE_BLOCK>` `</SCORE_BLOCK>` | 악보 묶음 | score image, annotation, ABC, source, review, caption | 악보의 기본 단위 |
| `<SCORE_IMAGE>` `</SCORE_IMAGE>` | 악보 crop 이미지 | 최종 score 이미지 경로 | VLM 학습에서 image tensor로 바꿀 수 있음 |
| `<SCORE>` `</SCORE>` | ABC notation | ABC text | OMR/ABC 실패 시 비어 있을 수 있음 |
| `<SCORE_SOURCE>` `</SCORE_SOURCE>` | ABC 생성 출처 | source/status string | 변환 방식 기록 |
| `<SCORE_REVIEW>` `</SCORE_REVIEW>` | 검토 필요 표시 | review reason/status | 불확실한 score에만 출력 |
| `<EMBEDDED_TEXT>` `</EMBEDDED_TEXT>` | crop 내부 텍스트 | embedded visual text | 이전 방식 호환용. 현재는 주로 `<SCORE_ANNOTATIONS>` 사용 |
| `<SCORE_ANNOTATIONS>` `</SCORE_ANNOTATIONS>` | 악보 관련 annotation 묶음 | 여러 `<ANNOTATION>` | chord label, roman numeral, dynamics 등 |
| `<ANNOTATION>` `</ANNOTATION>` | annotation 하나 | annotation text | `type`, `bbox` attribute를 가짐 |

## Attribute

attribute는 tokenizer special token이 아니다. 일반 텍스트로 tag에 붙는 값이다.

| Attribute | 사용 위치 | 의미 |
| --- | --- | --- |
| `id` | `<PAGE id="...">` | PDF page number |
| `type` | `<ANNOTATION type="...">` | annotation 종류 |
| `bbox` | `<ANNOTATION bbox="x0,y0,x1,y1">` | score annotation context 기준 상대 bbox |

`bbox`는 `0-1000` 범위로 정규화된다.

## Score Annotation Type

`<ANNOTATION>`의 `type` attribute에 들어가는 값들이다.

| Type | 용도 | 예시 |
| --- | --- | --- |
| `harmony_chords` | staff 위 chord symbol | `Cm Bb Ab Bb`, `CΔ7 CΔ9 CΔ13(#11)` |
| `harmony` | roman numeral / harmonic analysis | `c: i VII VI VII`, `G: viio V7` |
| `intervals` | interval label / 숫자 분석 | `3 5 3 4 5 6`, `+5` |
| `dynamics` | dynamic marking | `p`, `ff`, `mp` |
| `expression` | expression / performance text | `cresc.`, `poco cresc.` |
| `part_label` | instrument / voice label | `Oboe`, `Violin I`, `Bass` |
| `species` | species counterpoint label | `Species type: 2nd 4th 1st` |
| `motive` | motive label | `mot. 1`, `(same)` |
| `analysis` | 일반 분석 텍스트 | `same melodic pattern in D major`, `large leap`, `sync.` |
| `embedded_text` | 분류되지 않은 crop 주변 텍스트 | fallback category |

## 블록별 규칙

### DOC / PAGE

`<DOC>`는 전체 파일을 감싼다.

`<PAGE id="...">`는 PDF 한 페이지를 감싼다.

```text
<DOC>
<PAGE id="109">
...
</PAGE>
</DOC>
```

페이지 안의 요소들은 원본 PDF의 reading order를 최대한 유지해야 한다.

### TEXT

`<TEXT>`는 일반 본문용이다.

```text
<TEXT>
The i-VII-VI-VII progression can also be rotated to become VI-VII-i-VII.
</TEXT>
```

중요 규칙:

- 그림이나 악보를 설명하는 앞뒤 문장이 PDF 본문이면 `<TEXT>`에 둔다.
- 그 문장을 임의로 `<CAPTION>`에 복사하지 않는다.

### FIGURE_BLOCK

`<FIGURE_BLOCK>`은 악보가 아닌 일반 그림/diagram에 사용한다.

```text
<FIGURE_BLOCK>
<FIGURE>
02paper_preprocessed.abc/diagrams/page_0109_diagram_caption_000.png
</FIGURE>
<CAPTION>
Figure 9.8.3 The i-VII-VI-VII progression rotating to VI-VII-i-VII
</CAPTION>
</FIGURE_BLOCK>
```

caption 규칙:

- PDF에 실제 caption이 있으면 원문 caption을 넣는다.
- PDF에 caption이 없으면 비워둔다.
- AI가 생성한 설명을 `<CAPTION>`에 넣지 않는다.

### SCORE_BLOCK

`<SCORE_BLOCK>`은 악보용이다.

짧은 staff 예제, chord diagram, 큰 score excerpt 모두 악보라면 `<SCORE_BLOCK>`으로 간다.

```text
<SCORE_BLOCK>
<SCORE_IMAGE>
02paper_preprocessed.abc/scores/page_0109_score_001.png
</SCORE_IMAGE>
<SCORE_ANNOTATIONS>
<ANNOTATION type="harmony_chords" bbox="177,0,907,325">
Cm Bb Ab Bb
</ANNOTATION>
<ANNOTATION type="harmony" bbox="139,748,911,919">
c: i VII VI VII
</ANNOTATION>
</SCORE_ANNOTATIONS>
<SCORE>
X:1
T:page_0109_score_001
M:4/4
L:1/8
K:Eb
C C C C C C C C | _B, _B, _B, _B, _B, _B, _B, _B, |
</SCORE>
<SCORE_SOURCE>
omr_musicxml_to_abc
</SCORE_SOURCE>
<CAPTION>
Figure 9.8.2 Adele Adkins and Paul Epworth, "Rolling In The Deep" (chords and bass line only) (2010)
</CAPTION>
</SCORE_BLOCK>
```

규칙:

- `<SCORE_IMAGE>`에는 최종 학습용 score crop 경로를 넣는다.
- `<SCORE>`에는 ABC notation을 넣는다.
- `<SCORE_SOURCE>`에는 ABC 생성 방식을 기록한다.
- `<SCORE_ANNOTATIONS>`에는 악보와 시각적으로 연결된 텍스트를 넣는다.
- `<CAPTION>`에는 원본 PDF caption만 넣는다.

### SCORE_ANNOTATIONS

악보 이미지에 붙어 있는 텍스트 정보는 `<SCORE_ANNOTATIONS>`에 넣는다.

예:

```text
<SCORE_ANNOTATIONS>
<ANNOTATION type="harmony_chords" bbox="88,44,884,1000">
C6 Cm6 C(add9) Cm(add9) C6/9 Cm6/9
</ANNOTATION>
</SCORE_ANNOTATIONS>
```

이 정보는 두 가지 목적을 가진다.

1. text-only 학습에서는 악보 주변의 분석 텍스트를 모델이 함께 볼 수 있다.
2. VLM 학습에서는 bbox를 이용해 score image와 annotation 위치를 연결할 수 있다.

VLM 변환 시에는 다음처럼 image path를 image token 또는 image tensor로 바꿀 수 있다.

```text
<SCORE_IMAGE>
<IMAGE_TOKEN>
</SCORE_IMAGE>
```

### ABC Voice 선언

실제 PDF에 악기명이나 파트명이 명시되어 있지 않으면 ABC voice 선언에는 `name="none"`을 넣는다.

```abc
V:1 name="none"
V:2 name="none"
```

실제 PDF에 악기명이나 파트명이 명시되어 있으면 해당 이름을 voice declaration에도 반영한다.

```abc
V:1 name="Violin I"
V:2 name="Violin II"
V:3 name="Viola"
V:4 name="Cello"
```

단, 다음처럼 clef에서 추정한 임의 파트명은 넣지 않는다.

```abc
V:1 clef=treble name="Treble"
V:2 clef=bass name="Bass"
```

clef 정보는 원본 `<SCORE_IMAGE>`에 시각적으로 남아 있으므로 ABC에 중복 기록하지 않는다. 실제 `Oboe`, `Violin I` 같은 파트명이 PDF에 보이면 `<SCORE_ANNOTATIONS>`의 `type="part_label"`로도 보존하고, 가능한 경우 ABC `V:` 선언의 `name`에도 반영한다.

### TABLE

table은 Markdown 문자열로 `<TABLE>` 안에 저장한다.

```text
<TABLE>
| Column A | Column B |
| --- | --- |
| ... | ... |
</TABLE>
```

### FORMULA

`<FORMULA>`는 수식용으로 예약된 token이다.

현재 검증 샘플에서는 주요 출력으로 많이 쓰이지 않는다.

## SCORE_SOURCE 값

현재 `<SCORE_SOURCE>`에는 아래 값들이 나올 수 있다.

| 값 | 의미 |
| --- | --- |
| `omr_musicxml_to_abc` | OMR이 만든 MusicXML을 정상적으로 ABC로 변환 |
| `omr_musicxml_xml_fallback_to_abc` | MusicXML 일반 변환이 불안정해서 XML-level fallback으로 ABC 생성 |
| `source_caption_explicit_middle_c` | source caption 등을 이용해 명확한 middle C 예제를 fallback 생성 |
| empty string | ABC 생성에 실패했거나 source가 확정되지 않음 |

정리하면 현재 source 상태는 4가지로 보면 된다.

```text
1. omr_musicxml_to_abc
2. omr_musicxml_xml_fallback_to_abc
3. source_caption_explicit_middle_c
4. empty string
```

단, `unresolved_abc_conversion_failed`, `unresolved_omr_failed`, `omr_unverified_exercise_score` 같은 값은 `<SCORE_SOURCE>`가 아니라 `<SCORE_REVIEW>` 또는 `abc_status` 쪽 상태값이다.

## SCORE_REVIEW 값

대표적인 값:

| 값 | 의미 |
| --- | --- |
| `omr_unverified_exercise_score` | worksheet/exercise score라 OMR 결과를 수동 검토해야 함 |
| `needs_review` | 일반적인 review 필요 표시 |

## RAG 메타데이터 값

아래 값들은 tokenizer special token이 아니라 `02paper_preprocessed.abc/rag/score_block_meta.jsonl`에 들어가는 라우팅용 메타데이터다.

| 필드 | 의미 |
| --- | --- |
| `pedagogical_focus` | 해당 악보 블록의 교육적 초점 |
| `focus_confidence` | 자동 판정 신뢰도: `high`, `medium`, `low` |
| `is_staff_image` | 실제 오선 기반 score 이미지인지 여부: `true`, `false`, `null` |
| `rhythm_is_pedagogically_relevant` | 리듬이 교육적으로 중요한 정보인지 여부 |
| `rhythm_relevance_evidence` | 리듬 관련성 판정 근거 |
| `transcription_pair_ok` | 이미지 -> ABC 전사 학습쌍으로 쓸 수 있는지 |
| `concept_pair_ok` | 이미지/ABC/annotation/context를 개념 검색이나 설명 학습에 쓸 수 있는지 |
| `dup_group_id` | 같은 ABC를 공유하는 score block 묶음 |
| `topic_domain` | chapter에서 결정적으로 유도한 음악이론 주제 축 |

현재 `pedagogical_focus` 값:

| 값 | 의미 |
| --- | --- |
| `pitch_rhythm` | 실제 악곡 발췌처럼 음고와 리듬 전사가 핵심 |
| `clef_register` | clef, register, middle C, ledger line 위치가 핵심 |
| `key_signature` | 조표 자체가 핵심 |
| `rhythm_only` | 리듬/음가가 핵심이고 음고는 부차적 |
| `rest_notation` | 쉼표 표기가 핵심 |
| `interval` | 음정, 음정 전위, interval 분석이 핵심 |
| `harmony_only` | 화음 스택, 코드 라벨, 로마숫자 등 화성 개념이 핵심 |
| `unknown` | 현재 규칙으로 확정하지 못한 블록 |

현재 `topic_domain` 값:

| 값 | chapter 범위 | 의미 |
| --- | --- | --- |
| `voice_leading` | 26-29장 | 성부진행 |
| `counterpoint` | 30장 | 대위법 |
| `jazz_harmony` | 31장 | 재즈 화성 |
| `set_theory` | 33-34장 | 집합이론 / 12음기법 |
| `null` | 그 외 | 별도 도메인 미지정 |

중요한 구분:

```text
pedagogical_focus = 악보가 어떤 표현/학습 축으로 쓰이는가
topic_domain      = 음악이론에서 어느 주제 영역인가
```

따라서 실제 악곡 발췌가 대위법 장에 나오면 다음처럼 두 축이 동시에 붙는다.

```json
{
  "pedagogical_focus": "pitch_rhythm",
  "topic_domain": "counterpoint"
}
```

`pitch_only`는 정식 `pedagogical_focus`로 추가하지 않는다. 대신 리듬이 교육적으로 거의 무의미한 블록은 `rhythm_is_pedagogically_relevant=false` 플래그로 표시한다.

`02paper_preprocessed.abc/rag/pitch_only_candidates.jsonl`과 `.csv`는 이 플래그를 검증하기 위한 후보 큐다. 후보 선정에는 `topic_domain`을 직접 근거로 쓰지 않고, 다음 조건을 사용한다.

```text
note_token_count >= 3
unique_pitch_count >= 4
unique_note_duration_count <= 1
pitch material 관련 caption/context 존재
species/counterpoint/rhythm/sus./sync. 등 리듬 관련 문맥 없음
```

## 현재 출력 파일

현재 실행 결과에서 주요 파일은 다음 위치에 있다.

```text
02paper_preprocessed.abc/special_tokens.json
02paper_preprocessed.abc/02paper_full_preprocessed.md
02paper_preprocessed.abc/dataset.json
02paper_preprocessed.abc/dataset.jsonl
02paper_preprocessed.abc/validation_sample.md
02paper_preprocessed.abc/validation_summary.json
02paper_preprocessed.abc/rag/score_block_meta.jsonl
02paper_preprocessed.abc/rag/rag_stats.json
02paper_preprocessed.abc/rag/pitch_only_candidates.csv
```

이미지와 중간 산출물:

```text
02paper_preprocessed.abc/pages/
02paper_preprocessed.abc/scores/
02paper_preprocessed.abc/diagrams/
02paper_preprocessed.abc/omr_inputs/
02paper_preprocessed.abc/abc/
02paper_preprocessed.abc/metadata/
02paper_preprocessed.abc/debug/
```

## 데이터 무결성 규칙

1. `<PAGE>` 안에서는 PDF reading order를 최대한 유지한다.
2. `<CAPTION>`에는 원본 PDF caption만 넣는다.
3. caption을 임의 생성하지 않는다.
4. 본문 설명문을 caption으로 복사하지 않는다.
5. 일반 그림은 `<FIGURE_BLOCK>`으로 저장한다.
6. 악보는 `<SCORE_BLOCK>`으로 저장한다.
7. 악보 image, ABC notation, source, annotation, caption은 같은 `<SCORE_BLOCK>` 안에 둔다.
8. 악보에 시각적으로 붙은 텍스트는 `<SCORE_ANNOTATIONS>`에 둔다.
9. `bbox`, `type`, `id`는 special token이 아니라 attribute로 취급한다.
10. 나중에 AI 생성 설명을 추가해야 한다면 `<GENERATED_DESCRIPTION>` 같은 별도 token을 써야 하며, `<CAPTION>`에 섞으면 안 된다.
